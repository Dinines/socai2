"""Human-selected joint reviews. Only joint tables receive writes."""

import json
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .baseline_store import StoreError, digest
from .case_service import CaseService
from .joint_candidates import JointService as CandidateService
from .joint_candidates import basis, current_candidate
from .joint_contracts import JointHistory, JointReceipt, JointView


async def freeze(store, anchor_id, members):
    await store.db.execute(
        text("""
        SELECT id FROM socai2.incidents WHERE tenant_id=:t AND id=ANY(CAST(:ids AS uuid[]))
        ORDER BY id FOR UPDATE
    """),
        {"t": store.tenant_id, "ids": [m.incident_id for m in members]},
    )
    subjects = {m.incident_id: await basis(store, m.incident_id) for m in members}
    policy = subjects[anchor_id].policy
    if not policy:
        raise StoreError("joint_changed")
    if policy.get("max_members") and len(members) > policy["max_members"]:
        raise StoreError("invalid_input", 422)
    pairs = []
    for member in members:
        item = subjects[member.incident_id]
        if not item.available or member.version != item.version:
            raise StoreError("joint_changed")
        if item.incident_id == anchor_id:
            if member.scope_token is not None:
                raise StoreError("invalid_input", 422)
            continue
        peer = await current_candidate(store, anchor_id, item.incident_id)
        if not peer or peer.scope_token != member.scope_token:
            raise StoreError("joint_changed")
        pairs.append(peer.model_dump(mode="json"))

    paths = sorted({path for pair in pairs for path in pair["paths"]})
    observations, refs, sources, aliases = {}, {}, {}, {}
    for index, item in enumerate(subjects.values(), 1):
        alias = f"I{index}"
        aliases[alias] = str(item.incident_id)
        sources[item.incident_id] = []
        for m in item.members:
            prefix = (
                f"incidents/{item.incident_id}/alerts/{m.id}/materials/{m.material}/"
            )
            links = [p for p in paths if p.startswith(prefix)]
            sources[item.incident_id].append(
                {
                    "alert": m.id,
                    "material": m.material,
                    "triage": m.triage,
                    "feedback": m.feedback,
                    "link": m.link,
                    "basis_version": m.basis_version,
                    "paths": links,
                }
            )
            if not links:
                continue
            ref = f"R{len(refs) + 1}"
            refs[ref] = links
            observations[ref] = dict(
                incident=alias,
                time=m.event_time.isoformat(),
                **{
                    k: v
                    for k, v in {
                        "device_uid": m.uid,
                        "device_name": m.name,
                        "destination": m.destination,
                    }.items()
                    if isinstance(v, str) and v.strip()
                },
            )
    facts = [fact for p in pairs for fact in p["support"]]
    exclusions = sorted({e for p in pairs for e in p["exclusions"]})
    gaps = sorted(
        {g for p in pairs for g in p["gaps"]}
        | {"尚需人工核实各事件是否属于同一连续活动"}
    )
    snapshot = {
        "members": [m.model_dump(mode="json") for m in members],
        "policy": policy,
        "pairs": pairs,
        "facts": facts,
        "exclusions": exclusions,
        "gaps": gaps,
        "paths": paths,
        "aliases": aliases,
        "refs": refs,
        "observations": observations,
    }
    return snapshot, sources


async def changes(store, row):
    changed = set(row.changed_ids)
    for member in sorted(
        row.snapshot["members"], key=lambda m: UUID(m["incident_id"]) != row.anchor_id
    ):
        iid = UUID(member["incident_id"])
        try:
            current = await basis(store, iid)
            if (
                current.version != member["version"]
                or not current.available
                or current.policy != row.snapshot["policy"]
            ):
                changed.add(iid)
            elif iid != row.anchor_id and row.anchor_id not in changed:
                peer = await current_candidate(store, row.anchor_id, iid)
                if not peer or peer.scope_token != member["scope_token"]:
                    changed.add(iid)
        except StoreError as exc:
            if exc.status != 404:
                raise
            changed.add(iid)
    return sorted(changed)


async def view(store, row):
    changed = await changes(store, row)
    return JointView(
        run_id=row.run_id,
        anchor_id=row.anchor_id,
        created_at=row.created_at,
        status=row.status,
        reason=row.reason,
        findings=row.findings,
        stale=bool(changed),
        changed_ids=changed,
        **{
            k: row.snapshot[k]
            for k in ("members", "facts", "exclusions", "gaps", "paths")
        },
    )


class JointService(CandidateService):
    async def submit(self, tenant_id, incident_id, request, *, actor):
        members = sorted(request.members, key=lambda m: m.incident_id)
        ids = {m.incident_id for m in members}
        if incident_id not in ids or len(ids) != len(members):
            raise StoreError("invalid_input", 422)
        intent = digest(
            [
                str(actor.user_id),
                str(incident_id),
                [m.model_dump(mode="json") for m in members],
            ]
        )
        params = {"t": tenant_id, "k": request.operation_key}
        try:
            async with self.transaction(tenant_id) as store:
                await CaseService(self.sessions).actor(store, actor)
                await store.db.execute(
                    text(
                        "SELECT pg_advisory_xact_lock(hashtext(:tenant),hashtext(:k))"
                    ),
                    {"tenant": str(tenant_id), "k": request.operation_key},
                )
                old = (
                    await store.db.execute(
                        text("""
                    SELECT run_id,intent FROM socai2.joint_runs WHERE tenant_id=:t AND operation_key=:k
                """),
                        params,
                    )
                ).one_or_none()
                if old:
                    if old.intent != intent:
                        raise StoreError("operation_conflict")
                    return JointReceipt(run_id=old.run_id)
                snapshot, sources = await freeze(store, incident_id, members)
                rid = uuid4()
                await store.db.execute(
                    text("""
                    INSERT INTO socai2.joint_runs(tenant_id,run_id,anchor_id,operation_key,intent,actor_id,snapshot)
                    VALUES(:t,:r,:a,:k,:intent,:actor,CAST(:snapshot AS jsonb))
                """),
                    dict(
                        params,
                        r=rid,
                        a=incident_id,
                        intent=intent,
                        actor=actor.user_id,
                        snapshot=json.dumps(snapshot),
                    ),
                )
                await store.db.execute(
                    text("""
                    INSERT INTO socai2.joint_members(tenant_id,run_id,incident_id,version,scope_token,sources)
                    VALUES(:t,:r,:i,:v,:token,CAST(:sources AS jsonb))
                """),
                    [
                        {
                            "t": tenant_id,
                            "r": rid,
                            "i": m.incident_id,
                            "v": m.version,
                            "token": m.scope_token,
                            "sources": json.dumps(sources[m.incident_id], default=str),
                        }
                        for m in members
                    ],
                )
                return JointReceipt(run_id=rid)
        except SQLAlchemyError as exc:
            raise StoreError("service_unavailable", 503) from exc

    async def history(self, tenant_id, incident_id):
        async with self.transaction(tenant_id, readonly=True) as store:
            await basis(store, incident_id)
            rows = (
                await store.db.execute(
                    text("""
                SELECT r.* FROM socai2.joint_runs r JOIN socai2.joint_members m USING(tenant_id,run_id)
                WHERE r.tenant_id=:t AND m.incident_id=:i ORDER BY r.created_at DESC,r.run_id
            """),
                    {"t": tenant_id, "i": incident_id},
                )
            ).all()
            return JointHistory(items=[await view(store, row) for row in rows])

    async def detail(self, tenant_id, run_id):
        async with self.transaction(tenant_id, readonly=True) as store:
            row = (
                await store.db.execute(
                    text("""
                SELECT * FROM socai2.joint_runs WHERE tenant_id=:t AND run_id=:r
            """),
                    {"t": tenant_id, "r": run_id},
                )
            ).one_or_none()
            if not row:
                raise StoreError("run_not_found", 404)
            return await view(store, row)
