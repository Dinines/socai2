"""Immutable attack-chain snapshots. C5 and publication use their caller's transaction."""

import logging
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .baseline_context import reference
from .baseline_semantics import material_event
from .baseline_store import RES, F, R, StoreError, digest
from .case_attack_attck import attach_mappings, frozen_explanations
from .case_attack_chain import (
    DRAFT,
    VERSION,
    ChainSnapshot,
    ChainVersion,
    ChainView,
    reconstruct,
)
from .case_reader import CaseReader
from .response_advice_sources import resolve_source

log = logging.getLogger(__name__)


async def _save(store, run, identity, value, schema, sources, *, step=None, user=None):
    await store.save_input_artifact(
        run["case_id"],
        run["id"],
        identity,
        value if isinstance(value, dict) else value.model_dump(mode="json"),
        kind="attack_chain",
        schema=schema,
        captured_at=await store.now(),
        refs=[reference("artifact", fid, "execution_receipt") for fid in sources],
        actor_id=user or run["requested_by"],
        step_id=step,
    )


def _checked(row):
    if (
        not row
        or row["material_state"] != "complete"
        or row["blob_ref"] is not None
        or digest(row["content_json"]) != row["sha256"]
    ):
        raise StoreError("chain_source_unavailable", 409)
    return row["content_json"]


async def optional(store, operation, *args):
    # Failures in the optional derivative cannot invalidate a settled graph or result.
    try:
        async with store.db.begin_nested():
            return await operation(store, *args)
    except (StoreError, ValueError, KeyError, TypeError, SQLAlchemyError) as exc:
        log.warning("case chain %s failed (%s)", operation.__name__, type(exc).__name__)


async def draft(store, run, step, context_id, context, bases, summary_id, summary):
    materials = {}
    for basis in bases:
        data = _checked(basis)
        if (
            basis["case_id"] != run["case_id"]
            or basis["run_id"] != run["id"]
            or data["run_id"] != str(run["id"])
        ):
            raise StoreError("chain_basis_mismatch")
        if data["type"] != "materials":
            continue
        for aid, member in data["members"].items():
            mid = member.get("material_id")
            if not mid or member.get("material_state") != "complete":
                continue
            frozen = context.alerts[aid].material
            if not frozen or frozen["id"] != mid:
                raise StoreError("chain_member_mismatch")
            if not any(f["name"] == "action" for f in member["fields"]):
                continue
            source = await store.read_material(run["case_id"], run["id"], UUID(mid))
            if (
                str(source["alert_id"]) != aid
                or source["revision"] != frozen["revision"]
                or digest(material_event(source)[0]) != member["source_sha256"]
            ):
                raise StoreError("chain_material_mismatch")
            materials[mid] = source
    process = reconstruct(context, context_id, bases, materials)
    explanations = await frozen_explanations(store, context)
    attach_mappings(process, context, explanations)
    value = ChainSnapshot(
        context_id=context_id,
        graph_id=summary["graph_artifact_id"],
        graph_state=summary["state"],
        graph_snapshot_id=summary_id,
        evidence_key=summary["evidence_set_key"],
        process=process,
    )
    await _save(
        store,
        run,
        uuid4(),
        value,
        DRAFT,
        [context_id, summary_id, *[b["id"] for b in bases]],
        step=step,
    )


def _rows(store, case_id, run_id, schema):
    return select(F).where(
        *store.where(
            F,
            F.c.case_id == case_id,
            F.c.run_id == run_id,
            F.c.kind == "attack_chain",
            F.c.schema_version == schema,
        )
    )


async def _verify_graph(store, run, snapshot):
    async def artifact(identity, kind):
        return _checked(
            await store.one(
                select(F).where(
                    *store.where(
                        F,
                        F.c.id == identity,
                        F.c.case_id == run["case_id"],
                        F.c.run_id == run["id"],
                        F.c.kind == kind,
                    )
                )
            )
        )

    if snapshot.graph_snapshot_id is None:
        if snapshot.graph_id is not None or snapshot.graph_state not in {
            "absent",
            "stale",
        }:
            raise StoreError("chain_graph_mismatch")
        return
    summary = await artifact(snapshot.graph_snapshot_id, "source_snapshot")
    expected = str(snapshot.graph_id) if snapshot.graph_id else None
    if (
        summary["run_id"] != str(run["id"])
        or summary["graph_artifact_id"] != expected
        or summary["state"] != snapshot.graph_state
        or summary["evidence_set_key"] != snapshot.evidence_key
        or digest(summary["input_artifact_ids"]) != snapshot.evidence_key
        or summary["input_artifact_ids"][0] != str(snapshot.context_id)
    ):
        raise StoreError("chain_graph_mismatch")
    if snapshot.graph_id:
        await artifact(snapshot.graph_id, "alert_graph")


def selected_draft(bases, rows, graph_id):
    from .baseline_graph_projection import selected_snapshot

    state, source = selected_snapshot(bases)
    if state in {"not_built", "stale"}:
        return state, None
    expected_id = str(graph_id) if graph_id else None
    if source["graph_artifact_id"] != expected_id:
        raise StoreError("chain_graph_mismatch")
    summary_id = next(r["id"] for r in bases if r["content_json"] is source)
    matches = []
    for row in rows:
        draft = _checked(row)
        if (
            draft.get("graph_id") == expected_id
            and draft.get("graph_snapshot_id") == str(summary_id)
            and draft.get("evidence_key") == source["evidence_set_key"]
        ):
            matches.append(row)
    if len(matches) != 1:
        raise StoreError("chain_draft_mismatch")
    return state, matches[0]


async def publish(store, run, result_id, graph_id, bases=None):
    if run["scope_kind"] != "whole_case":
        return
    case_id, run_id = run["case_id"], run["id"]
    rows = (await store.db.execute(_rows(store, case_id, run_id, DRAFT))).mappings()
    if bases is None:
        from .baseline_evidence import SCHEMA as c4
        from .baseline_graph_projection import SCHEMA as c5

        bases = (
            (
                await store.db.execute(
                    select(F)
                    .where(
                        *store.where(
                            F,
                            F.c.case_id == case_id,
                            F.c.run_id == run_id,
                            F.c.kind == "source_snapshot",
                            F.c.schema_version.in_([c4, c5]),
                        )
                    )
                    .order_by(F.c.id)
                )
            )
            .mappings()
            .all()
        )
        for row in bases:
            _checked(row)
    graph_state, chosen = selected_draft(bases, rows, graph_id)
    if chosen:
        snapshot = ChainSnapshot.model_validate(_checked(chosen))
        await _verify_graph(store, run, snapshot)
        sources = [chosen["id"]]
        from .case_attack_assessment import attach

        await attach(store,run,chosen,snapshot,sources)
    elif graph_id is None:
        context_id, context = await store.read_context_record(case_id, run_id)
        snapshot = ChainSnapshot(
            context_id=context_id,
            graph_id=None,
            graph_state="stale" if graph_state == "stale" else "absent",
            graph_snapshot_id=None,
            evidence_key=digest([str(context_id)]),
            process=reconstruct(context, context_id, [], {}),
        )
        attach_mappings(snapshot.process, context, {})
        sources = [context_id]
    else:
        raise StoreError("chain_draft_mismatch")
    # Adoption happens after publication. Only the current binding is eligible,
    # never the most recent by timestamp or an unrelated historical result.
    if snapshot.process.activities:
        from .case_attack_carry import carry

        prior = await optional(store, read, case_id)
        if (
            prior
            and prior.chain
            and prior.state == "current"
            and prior.chain.run_id != run_id
        ):
            carry(prior.chain, snapshot.process)
    original_id = uuid4()
    version = ChainVersion(
        **snapshot.model_dump(),
        case_id=case_id,
        run_id=run_id,
        scope_revision=run["scope_revision"],
        result_id=result_id,
        revision=1,
        version_id=original_id,
        original_id=original_id,
    )
    await _save(store, run, version.version_id, version, VERSION, sources)
    return version


def report_reference(version):
    """Always points to the original immutable activity, evidence and uncertainty set."""
    if version.revision != 1 or version.version_id != version.original_id:
        raise ValueError("chain report requires the original version")
    activities = version.process.activities
    signals = sum(item.kind == "signal" for item in activities)
    timed = [
        (i, item)
        for i, item in enumerate(activities, 1)
        if item.kind != "signal" and item.at is not None and not item.conflicts
    ]
    # Endpoints of the observed interval are not attack stages or a directed path.
    highlights = []
    for index, item in timed if len(timed) <= 1 else [timed[0], timed[-1]]:
        highlights.append(
            {
                "ordinal": index,
                "item_id": item.id,
                "kind": item.kind,
                "at": item.at.isoformat(),
                "evidence_count": len(item.evidence),
                "sources": sorted(
                    {
                        "alert_material" if ref.material_id else "query_row"
                        for ref in item.evidence
                    }
                ),
            }
        )
    return {
        "version_id": str(version.version_id),
        "revision": version.revision,
        "result_id": str(version.result_id),
        "run_id": str(version.run_id),
        "evidence_key": version.evidence_key,
        "observations": len(version.process.activities) - signals,
        "signals": signals,
        "highlights": highlights,
        "undated_or_conflicting": len(activities) - signals - len(timed),
        "relation_counts": {
            kind: sum(link.kind == kind for link in version.process.relations)
            for kind in ("same_session", "parent_process")
        },
        "candidates": len(version.process.relations),
        "gaps": version.process.gaps,
    }


async def read(store, case_id, run_id=None, version_id=None):
    await store.case(case_id, lock=False)
    historical = run_id is not None
    aid = None
    if not historical:
        if version_id is not None:
            raise StoreError("invalid_input", 422)
        current = await resolve_source(store, "case", case_id)
        if current.source is None:
            return ChainView(case_id=case_id, state=current.state)
        aid = current.source.assessment_id
        run_id = current.source.run_id
        if run_id is None:
            return ChainView(case_id=case_id, state="unbound", assessment_id=aid)
    run = await store.one(
        select(R).where(
            *store.where(
                R,
                R.c.case_id == case_id,
                R.c.id == run_id,
                R.c.kind == "baseline",
                R.c.state == "completed",
                R.c.scope_kind == "whole_case",
            )
        )
    )
    if run is None:
        raise StoreError("baseline_not_found", 404)
    result = await store.one(
        select(RES).where(
            *store.where(
                RES,
                RES.c.case_id == case_id,
                RES.c.kind == "baseline",
                RES.c.source_run_id == run_id,
                RES.c.input_artifact_id == run["input_artifact_id"],
            )
        )
    )
    if not result or (not historical and result["id"] != current.source.result_id):
        raise StoreError("chain_result_missing", 404)
    # A partial system delivery has no model judgment to authenticate. Its
    # immutable graph still belongs to this result and can be reviewed.
    no_judgment = (result["validation_state"] == "system_only"
                   and result["conclusion_origin"] == "system" and not result["conclusion"])
    if historical and not no_judgment and not await CaseReader(store).signed_conclusion(run, result):
        return ChainView(case_id=case_id, state="unavailable")
    query = _rows(store, case_id, run_id, VERSION)
    if version_id:
        query = query.where(F.c.id == version_id)
    else:
        from sqlalchemy import Integer, cast

        query = query.order_by(
            cast(F.c.content_json["revision"].astext, Integer).desc()
        ).limit(1)
    row = await store.one(query)
    if not row:
        if version_id:
            raise StoreError("chain_version_not_found", 404)
        return ChainView(case_id=case_id, state="not_generated", assessment_id=aid)
    version = ChainVersion.model_validate(_checked(row))
    if (
        version.version_id != row["id"]
        or version.run_id != run_id
        or version.case_id != case_id
        or version.result_id != result["id"]
        or version.graph_id != result["graph_artifact_id"]
        or version.scope_revision != run["scope_revision"]
    ):
        raise StoreError("chain_version_mismatch")
    await _verify_graph(store, run, version)
    focus = None
    if not historical and version.revision == 1 and len(version.process.relations) > 1:
        from .case_attack_focus import read_focus

        focus = await read_focus(store, version, aid)
    return ChainView(
        focus=focus,
        case_id=case_id,
        state="historical" if historical else "current",
        assessment_id=aid,
        chain=version,
    )
