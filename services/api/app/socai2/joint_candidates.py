"""Program-only cross-incident comparisons, independent of risk consumption."""

import asyncio
import json
import logging
from dataclasses import dataclass
from ipaddress import ip_address
from uuid import UUID

from pydantic import BaseModel, ConfigDict, PositiveInt
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .baseline_service import BaselineService
from .baseline_store import StoreError, digest
from .joint_contracts import JointCandidate, JointCandidatePage


class JointPolicy(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    window_seconds: PositiveInt
    max_members: PositiveInt | None = None


@dataclass
class Basis:
    incident_id: UUID
    version: str
    members: list
    available: bool
    policy: dict | None


async def basis(store, incident_id):
    params = {"t": store.tenant_id, "i": incident_id}
    row = (
        await store.db.execute(
            text("""
        SELECT i.latest_diagnosis_id,i.severity_override,
               i.risk_metadata->>'manual_severity_revision' manual_revision,
               w.policy,w.processed=w.generation ready
        FROM socai2.incidents i LEFT JOIN socai2.joint_work w
          ON (w.tenant_id,w.incident_id)=(i.tenant_id,i.id)
        WHERE i.tenant_id=:t AND i.id=:i
    """),
            params,
        )
    ).one_or_none()
    if not row:
        raise StoreError("subject_not_found", 404)
    members = (
        await store.db.execute(
            text("""
        SELECT m.id link,m.basis_version,a.id,a.event_time,a.latest_material_id material,
               a.latest_triage_id triage,a.latest_feedback_id feedback,a.source_namespace,
               mat.ocsf_json#>'{device,uid}' uid,mat.ocsf_json#>'{device,name}' name,
               mat.ocsf_json#>'{dst_endpoint,ip}' destination,
               mat.ocsf_json#>'{metadata,uid}' activity,
               ARRAY(SELECT r.source_event_id FROM socai2.alert_source_refs r
                 WHERE (r.tenant_id,r.alert_id,r.material_id,r.source_namespace)=
                       (a.tenant_id,a.id,a.latest_material_id,a.source_namespace)
                   AND r.relation_kind='source_event' ORDER BY r.source_event_id) originals
        FROM socai2.incident_alerts m
        JOIN socai2.alerts a ON (a.tenant_id,a.id)=(m.tenant_id,m.alert_id)
        LEFT JOIN socai2.alert_materials mat ON (mat.tenant_id,mat.alert_id,mat.id)=
            (a.tenant_id,a.id,a.latest_material_id)
        WHERE m.tenant_id=:t AND m.incident_id=:i ORDER BY m.alert_id
    """),
            params,
        )
    ).all()
    version = digest(
        json.dumps(
            [store.tenant_id, incident_id, row[:3], [tuple(m) for m in members]],
            default=str,
            sort_keys=True,
        )
    )
    return Basis(incident_id, version, members, bool(row.ready), row.policy)


def clean(value):
    return value.strip() if isinstance(value, str) else ""


def address(value):
    try:
        return ip_address(clean(value))
    except ValueError:
        return None


def compare_pair(left, right, policy):
    strong, weak, excluded = [], [], []
    for a in left.members:
        for b in right.members:
            if a.event_time is None or b.event_time is None:
                continue
            dt = (b.event_time - a.event_time).total_seconds()
            if abs(dt) > policy.window_seconds:
                continue
            same_source = (
                bool(clean(a.source_namespace))
                and a.source_namespace == b.source_namespace
            )
            device = same_source and clean(a.uid) and clean(a.uid) == clean(b.uid)
            name = (
                clean(a.name) and clean(a.name).casefold() == clean(b.name).casefold()
            )
            x, y = address(a.destination), address(b.destination)
            same_activity = clean(a.activity) and clean(a.activity) == clean(b.activity)
            duplicate = same_source and (
                set(a.originals).intersection(b.originals) or same_activity
            )
            if duplicate:
                fields = [
                    "ocsf_json/metadata/uid"
                    if same_activity
                    else "alert_source_refs/source_event_id"
                ]
            elif device:
                fields = ["ocsf_json/device/uid"]
                if x and y:
                    fields.append("ocsf_json/dst_endpoint/ip")
            elif name:
                fields = ["ocsf_json/device/name"]
            elif x and x == y:
                fields = ["ocsf_json/dst_endpoint/ip"]
            else:
                continue
            paths = [
                f"incidents/{side.incident_id}/alerts/{m.id}/materials/{m.material}/{path}"
                for side, m in ((left, a), (right, b))
                for path in fields
            ]
            if duplicate:
                excluded.append(("同一来源的原始观察重复，不能证明连续活动", paths))
            elif device and dt and x and y and x != y:
                first = left.incident_id if dt > 0 else right.incident_id
                strong.append(
                    (
                        f"来源和设备 UID 一致，事件 {first} 在先，相隔 {abs(dt):g} 秒，目标地址不同",
                        paths,
                    )
                )
            else:
                reason = (
                    "设备一致但缺少先后或不同目标"
                    if device
                    else ("设备同名" if name else "共享目标地址")
                )
                weak.append((reason, paths))
    if not (strong or weak or excluded):
        return None
    status = "candidate" if strong else "weak" if weak else "excluded"
    return {
        "status": status,
        "support": sorted({r for r, _ in strong + weak}),
        "exclusions": sorted(
            {r for r, _ in excluded} | ({"弱线索不足以确认连续活动"} if weak else set())
        ),
        "gaps": [] if strong else ["缺少独立且有先后次序的同设备活动"],
        "paths": sorted({p for _, paths in strong + weak + excluded for p in paths}),
    }


async def save_pair(store, left, right, policy):
    params = {"t": store.tenant_id, "l": left.incident_id, "r": right.incident_id}
    current = (
        await store.db.execute(
            text("""
        SELECT * FROM socai2.joint_candidates
        WHERE tenant_id=:t AND left_id=:l AND right_id=:r AND is_current
    """),
            params,
        )
    ).one_or_none()
    evidence = compare_pair(left, right, policy)
    if not evidence:
        if not current:
            return
        evidence = {
            "status": "excluded",
            "support": [],
            "exclusions": ["当前成员在时间窗内已无共同依据"],
            "gaps": [],
            "paths": [],
        }
    status = evidence.pop("status")
    if current:
        if (
            current.left_version,
            current.right_version,
            current.status,
            current.evidence,
            current.policy,
        ) == (left.version, right.version, status, evidence, policy.model_dump()):
            return
        await store.db.execute(
            text("""
            UPDATE socai2.joint_candidates SET is_current=false
            WHERE tenant_id=:t AND left_id=:l AND right_id=:r AND is_current
        """),
            params,
        )
    await store.db.execute(
        text("""
        INSERT INTO socai2.joint_candidates
        (tenant_id,left_id,right_id,revision,is_current,status,left_version,right_version,policy,evidence)
        VALUES(:t,:l,:r,:rev,true,:status,:lv,:rv,CAST(:policy AS jsonb),CAST(:e AS jsonb))
    """),
        dict(
            params,
            rev=current.revision + 1 if current else 1,
            status=status,
            lv=left.version,
            rv=right.version,
            policy=policy.model_dump_json(),
            e=json.dumps(evidence),
        ),
    )


async def related_ids(store, incident_id, window):
    return (
        (
            await store.db.execute(
                text("""
        SELECT DISTINCT b.incident_id FROM socai2.incident_alerts a
        JOIN socai2.alerts x ON (x.tenant_id,x.id)=(a.tenant_id,a.alert_id)
        JOIN socai2.alerts y ON y.tenant_id=x.tenant_id
          AND y.event_time BETWEEN x.event_time-make_interval(secs=>:window)
                               AND x.event_time+make_interval(secs=>:window)
        JOIN socai2.incident_alerts b ON (b.tenant_id,b.alert_id)=(y.tenant_id,y.id)
        WHERE a.tenant_id=:t AND a.incident_id=:i AND b.incident_id<>:i
        UNION SELECT CASE WHEN left_id=:i THEN right_id ELSE left_id END
        FROM socai2.joint_candidates WHERE tenant_id=:t AND is_current AND :i IN (left_id,right_id)
    """),
                {"t": store.tenant_id, "i": incident_id, "window": window},
            )
        )
        .scalars()
        .all()
    )


async def run_one(sessions, tenant_id, policy):
    async with BaselineService(sessions).transaction(tenant_id) as store:
        params = {"t": tenant_id, "p": policy.model_dump_json()}
        work = (
            await store.db.execute(
                text("""
            SELECT i.id,w.generation FROM socai2.incidents i LEFT JOIN socai2.joint_work w
            ON (w.tenant_id,w.incident_id)=(i.tenant_id,i.id)
            WHERE i.tenant_id=:t AND (w.processed<>w.generation OR w.policy IS DISTINCT FROM CAST(:p AS jsonb))
            ORDER BY w.refreshed_at NULLS FIRST,i.id LIMIT 1
        """),
                params,
            )
        ).one_or_none()
        if not work:
            return False
        neighbors = await related_ids(store, work.id, policy.window_seconds)
        await store.db.execute(
            text("""
            SELECT id FROM socai2.incidents WHERE tenant_id=:t AND id=ANY(CAST(:ids AS uuid[]))
            ORDER BY id FOR UPDATE
        """),
            {"t": tenant_id, "ids": [work.id, *neighbors]},
        )
        params.update(i=work.id)
        if work.generation is None:
            await store.db.execute(
                text("""
                INSERT INTO socai2.joint_work(tenant_id,incident_id) VALUES(:t,:i) ON CONFLICT DO NOTHING
            """),
                params,
            )
        anchor = await basis(store, work.id)
        for incident_id in neighbors:
            other = await basis(store, incident_id)
            await save_pair(
                store, *sorted([anchor, other], key=lambda b: b.incident_id), policy
            )
        await store.db.execute(
            text("""
            UPDATE socai2.joint_work SET processed=generation,policy=CAST(:p AS jsonb),refreshed_at=clock_timestamp()
            WHERE tenant_id=:t AND incident_id=:i AND generation=:gen
        """),
            dict(params, gen=work.generation or 1),
        )
        return True


async def consume(sessions, tenant_id, policy, interval, stop):
    while not stop.is_set():
        try:
            if await run_one(sessions, tenant_id, policy):
                continue
        except (SQLAlchemyError, StoreError):
            logging.getLogger(__name__).warning("joint_refresh_pending")
        try:
            await asyncio.wait_for(stop.wait(), interval)
        except TimeoutError:
            pass


def candidate(row, anchor, peer):
    left, right = sorted([anchor, peer], key=lambda b: b.incident_id)
    if not (
        left.available
        and right.available
        and left.policy == right.policy == row.policy
        and left.version == row.left_version
        and right.version == row.right_version
    ):
        return None
    token = digest(
        [
            str(row.tenant_id),
            str(row.left_id),
            str(row.right_id),
            row.revision,
            row.left_version,
            row.right_version,
            row.policy,
            row.evidence,
        ]
    )
    return JointCandidate(
        incident_id=peer.incident_id,
        version=peer.version,
        revision=row.revision,
        status=row.status,
        scope_token=token if row.status == "candidate" else None,
        **row.evidence,
    )


async def current_candidate(store, anchor_id, peer_id):
    left, right = sorted([anchor_id, peer_id])
    row = (
        await store.db.execute(
            text("""
        SELECT * FROM socai2.joint_candidates
        WHERE tenant_id=:t AND left_id=:l AND right_id=:r AND is_current
    """),
            {"t": store.tenant_id, "l": left, "r": right},
        )
    ).one_or_none()
    if not row or row.status != "candidate":
        return None
    return candidate(row, await basis(store, anchor_id), await basis(store, peer_id))


class JointService(BaselineService):
    async def candidates(self, tenant_id, incident_id, limit=20, cursor=None):
        try:
            async with self.transaction(tenant_id, readonly=True) as store:
                return await self._page(store, incident_id, limit, cursor)
        except SQLAlchemyError as exc:
            raise StoreError("service_unavailable", 503) from exc

    async def _page(self, store, incident_id, limit, cursor):
        anchor = await basis(store, incident_id)
        rows = (
            await store.db.execute(
                text("""
            SELECT * FROM socai2.joint_candidates
            WHERE tenant_id=:t AND :i IN (left_id,right_id) AND is_current
            ORDER BY CASE status WHEN 'candidate' THEN 0 WHEN 'weak' THEN 1 ELSE 2 END,left_id,right_id
        """),
                {"t": store.tenant_id, "i": incident_id},
            )
        ).all()
        items = []
        available = anchor.available
        for row in rows:
            peer = await basis(
                store, row.right_id if row.left_id == incident_id else row.left_id
            )
            item = candidate(row, anchor, peer)
            if item is None:
                available = False
            else:
                items.append(item)
        scope = digest(
            [
                anchor.version,
                available,
                [item.model_dump(mode="json") for item in items],
            ]
        )
        start = 0
        if cursor:
            start = next(
                (i for i in range(1, len(items)) if digest([scope, i]) == cursor), None
            )
            if start is None:
                raise StoreError("invalid_cursor", 409)
        end = start + limit
        return JointCandidatePage(
            incident_id=incident_id,
            version=anchor.version,
            available=available,
            items=items[start:end],
            next_cursor=digest([scope, end]) if end < len(items) else None,
        )
