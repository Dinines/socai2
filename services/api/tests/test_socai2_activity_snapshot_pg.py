"""Opt-in on the dedicated isolated database only. No dispatcher or model."""

import json
import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from app.models import socai2 as models
from app.models.tenant import Tenant
from app.socai2 import baseline_context, runtime_policy
from app.socai2.baseline_contracts import Start
from app.socai2.baseline_store import BaselineStore, StoreError, digest
from app.socai2.investigation_activity import FUSION_MATERIAL, compare_activity
from app.socai2.investigation_activity_store import (
    capture_activity,
    expand_activity_member,
    read_activity,
    save_activity,
)
from app.socai2.stage_results import artifact
from sqlalchemy import URL, insert, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_activity_snapshot import POLICY, observation

_PROFILE = os.environ.get("SOCAI2_ACTIVITY_SNAPSHOT_PG")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not _PROFILE, reason="isolated PostgreSQL required"),
]


async def _tenant_store(db, tenant):
    await db.execute(text("SELECT set_config('app.current_tenant_id', :tenant, true)"), {"tenant": str(tenant)})
    return BaselineStore(db, tenant)


async def _add(store, model, **values):
    identity = uuid4()
    await store.db.execute(
        insert(model.__table__).values(tenant_id=store.tenant_id, id=identity, **values)
    )
    return identity


async def _point(store, alert_id, **values):
    a = models.Alerts.__table__
    await store.db.execute(
        update(a).where(*store.where(a, a.c.id == alert_id)).values(**values)
    )


async def _material(store, alert_id, source, revision):
    material = await _add(
        store,
        models.AlertMaterials,
        alert_id=alert_id,
        revision=revision,
        detection=source["detection"],
        ocsf_json=source["ocsf_json"],
        material_state="complete",
        source_scope={},
        retention={},
        sha256=digest([source["ocsf_json"], source.get("raw_json")]),
        **{k: source[k] for k in ("raw_json", "source_version") if k in source},
    )
    await _point(store, alert_id, latest_material_id=material)
    return material


async def _member(store, incident_id, source, case_id=None, *, with_material=True):
    alert = await _add(
        store,
        models.Alerts,
        source_namespace=source["source_namespace"],
        source_identity_key=uuid4().hex,
        title=source["ocsf_json"]["dst_endpoint"]["ip"],
        event_time=source["event_time"],
        event_time_source=source["event_time_source"],
    )
    material = await _material(store, alert, source, 1) if with_material else None
    await _add(
        store,
        models.IncidentAlerts,
        incident_id=incident_id,
        alert_id=alert,
        membership_source="fusion",
        correlation_basis={},
        basis_version=POLICY.version,
        source_operation_id=uuid4(),
    )
    if case_id:
        await _add(
            store,
            models.CaseAlerts,
            case_id=case_id,
            alert_id=alert,
            membership_source="incident_link",
            source_operation_id=uuid4(),
        )
    return alert, material


async def _assess(store, alert_id, material_id, now, *, human=False):
    run_id = None
    if not human:
        input_id = uuid4()
        body = {"material_id": str(material_id)}
        run_id = await _add(
            store,
            models.Runs,
            alert_id=alert_id,
            kind="alert_basic",
            trigger="ingested",
            state="completed",
            started_at=now,
            ended_at=now,
            title="alert_basic",
            purpose="triage",
            input_artifact_id=input_id,
            executor_version=POLICY.version,
            operation_key=uuid4().hex,
            request_hash=digest(body),
        )
        await artifact(
            store,
            {"id": run_id, "kind": "alert_basic", "alert_id": alert_id},
            input_id,
            "input_snapshot",
            body,
            now,
            [],
        )
    assessment = await _add(
        store,
        models.AlertAssessments,
        alert_id=alert_id,
        input_material_id=material_id,
        kind="human_feedback" if human else "triage",
        source_run_id=run_id,
        verdict="needs_review",
        producer="human" if human else "model",
        actor={},
        assessed_at=now,
        operation_key=uuid4().hex,
    )
    field = "latest_feedback_id" if human else "latest_triage_id"
    await _point(store, alert_id, **{field: assessment})


async def _subjects(store, source):
    tenant = store.tenant_id
    await store.db.execute(
        insert(Tenant.__table__).values(id=tenant, name=tenant.hex, slug=tenant.hex)
    )
    title = source["ocsf_json"]["src_endpoint"]["ip"]
    incident = await _add(
        store,
        models.Incidents,
        source_namespace=source["source_namespace"],
        source_incident_id=uuid4().hex,
        title=title,
    )
    case = await _add(store, models.Cases, title=title, scope_revision=1)
    return incident, case


async def test_full_incident_and_allocated_case_versions_on_isolated_postgresql(engine):
    tenant, source = uuid4(), observation()
    async with engine.begin() as db:
        store = await _tenant_store(db, tenant)
        now = await store.now()
        incident, case = await _subjects(store, source)
        assert (await capture_activity(store, "case", case, POLICY))["members"] == {}
        assert await read_activity(store, "incident", incident) is None
        alert, material = await _member(store, incident, source, case)
        outside, _ = await _member(store, incident, source)
        first = await capture_activity(store, "incident", incident, POLICY)
        scoped = await capture_activity(store, "case", case, POLICY)
        assert set(first["members"]) == {str(alert), str(outside)}
        assert set(scoped["members"]) == {str(alert)}
        assert first["members"][str(alert)]["feedback"] is None
        first_id = await save_activity(store, first, now=now)
        case_id = await save_activity(store, scoped, now=now)
        assert await save_activity(store, first, now=now) == first_id

    async with engine.begin() as db:
        store = await _tenant_store(db, tenant)
        saved = await read_activity(store, "incident", incident)
        assert saved["artifact_id"] == str(first_id) and saved["sequence"] == 1
        assert {k: saved[k] for k in first} == first
        assert await read_activity(store, "case", case, first_id) is None
        assert (
            await read_activity(
                BaselineStore(db, uuid4()), "incident", incident, first_id
            )
            is None
        )
        await _assess(store, alert, material, now)
        triaged = await capture_activity(store, "incident", incident, POLICY)
        assert "triage_changed" in compare_activity(saved, triaged)["reasons"]
        triaged_id = await save_activity(store, triaged, now=now)
        await _assess(store, alert, material, now)
        assert (
            await save_activity(
                store,
                await capture_activity(store, "incident", incident, POLICY),
                now=now,
            )
            == triaged_id
        )
        await _assess(store, alert, material, now, human=True)
        feedback = await capture_activity(store, "incident", incident, POLICY)
        assert "feedback_changed" in compare_activity(triaged, feedback)["reasons"]
        feedback_id = await save_activity(store, feedback, now=now)
        assert scoped == await capture_activity(store, "case", case, POLICY)
        assert await save_activity(store, scoped, now=now) == case_id
        await _member(store, incident, source)
        accumulated = await capture_activity(store, "incident", incident, POLICY)
        assert compare_activity(feedback, accumulated)["kind"] == "accumulated"
        added_id = await save_activity(store, accumulated, now=now)
        corrected = observation(source)
        corrected["ocsf_json"]["status_id"] = 0
        replacement = await _material(store, alert, corrected, 2)
        updated = await capture_activity(store, "incident", incident, POLICY)
        assert updated["members"][str(alert)]["triage"] is None
        assert compare_activity(accumulated, updated)["changed"] == [str(alert)]
        updated_id = await save_activity(store, updated, now=now)
        revised_case = await capture_activity(store, "case", case, POLICY)
        assert compare_activity(scoped, revised_case)["kind"] == "material"
        revised_id = await save_activity(store, revised_case, now=now)

    async with engine.connect() as db:
        store = await _tenant_store(db, tenant)
        latest = await read_activity(store, "incident", incident)
        assert latest["artifact_id"] == str(updated_id) and latest[
            "previous_artifact_id"
        ] == str(added_id)
        assert latest["statistics"]["alert_count"] == 3
        assert latest["delta"]["changed"] == [str(alert)]
        assert (await read_activity(store, "incident", incident, added_id))[
            "previous_artifact_id"
        ] == str(feedback_id)
        assert (await read_activity(store, "case", case))["artifact_id"] == str(
            revised_id
        )
        for kind, subject, before, after in (
            ("incident", incident, first_id, updated_id),
            ("case", case, case_id, revised_id),
        ):
            original = await expand_activity_member(store, kind, subject, before, alert)
            changed = await expand_activity_member(store, kind, subject, after, alert)
            assert (
                original["material_id"] == str(material) and original["revision"] == 1
            )
            assert (
                changed["material_id"] == str(replacement) and changed["revision"] == 2
            )
            assert original["fields"][POLICY.result_path]["value"] is False
            assert type(changed["fields"][POLICY.result_path]["value"]) is int
        with pytest.raises(StoreError, match="activity_material_not_found"):
            await expand_activity_member(store, "case", case, case_id, outside)
        f = models.Artifacts.__table__
        refs = (
            await store.one(
                select(f.c.source_refs).where(*store.where(f, f.c.id == case_id))
            )
        )["source_refs"]
        assert {(ref["id"], ref["source_path"], ref["role"]) for ref in refs} == {
            (str(material), path, leaf["role"])
            for path, leaf in scoped["members"][str(alert)]["fields"].items()
        }


async def test_fusion_clock_revision_moves_fills_and_withdraws_on_both_subjects(engine):
    tenant, source = uuid4(), observation()
    original = source["event_time"]
    later = original + timedelta(seconds=POLICY.window_seconds)
    source["source_version"] = FUSION_MATERIAL
    source["raw_json"] = {"event_time": original.isoformat()}
    # A stale OCSF clock cannot stand in for the versioned RawAlert clock.
    source["ocsf_json"]["time"] = int(original.timestamp() * 1000)
    async with engine.begin() as db:
        store = await _tenant_store(db, tenant)
        now = await store.now()
        incident, case = await _subjects(store, source)
        alert, _ = await _member(store, incident, source, case)
        missing = dict(
            source, event_time=None, event_time_source="unknown", raw_json={}
        )
        filled, _ = await _member(store, incident, missing, case)
        subjects = (("incident", incident), ("case", case))
        receipts = {kind: [] for kind, _ in subjects}
        for revision in (1, 2, 3):
            if revision == 2:
                moved = dict(source, raw_json={"event_time": later.isoformat()})
                await _material(store, alert, moved, revision)
                await _material(store, filled, moved, revision)
            elif revision == 3:
                await _material(
                    store, alert, dict(source, raw_json={"event_time": None}), revision
                )
            for kind, subject in subjects:
                snapshot = await capture_activity(store, kind, subject, POLICY)
                receipts[kind].append(await save_activity(store, snapshot, now=now))
    async with engine.connect() as db:
        store = await _tenant_store(db, tenant)
        for kind, subject in subjects:
            first, moved, withdrawn = [
                await read_activity(store, kind, subject, identity)
                for identity in receipts[kind]
            ]
            old = first["members"][str(alert)]
            new = moved["members"][str(alert)]
            assert old["event_time_path"] == "/raw_json/event_time"
            assert new["window"] == old["window"] + 1
            assert first["unclassified_ids"] == [str(filled)]
            assert moved["delta"]["changed"] == sorted([str(alert), str(filled)])
            (group,) = moved["groups"].values()
            assert group["statistics"]["alert_count"] == 2
            assert group["statistics"]["first_event_time"] == later.isoformat(
                timespec="microseconds"
            )
            assert withdrawn["unclassified_ids"] == [str(alert)]
            assert withdrawn["members"][str(alert)]["event_time_source"] == "unknown"
            assert withdrawn["members"][str(alert)]["event_time"] is None
            assert withdrawn["statistics"]["first_event_time"] == new["event_time"]
            for identity, expected in zip(
                receipts[kind], (original, later, None), strict=True
            ):
                expanded = await expand_activity_member(
                    store, kind, subject, identity, alert
                )
                assert expanded["event_time"] == (
                    expected.isoformat(timespec="microseconds") if expected else None
                )


async def test_frozen_c1_never_takes_a_later_member_material_or_filled_gap(
    engine, monkeypatch
):
    profile = runtime_policy.load_policy(
        Path(__file__).resolve().parents[3]
        / "deploy/local-investigation/investigation-policy-case-v1.toml"
    )
    monkeypatch.setattr(runtime_policy, "active_policy", lambda: profile)
    tenant, source = uuid4(), observation()
    source["source_version"] = FUSION_MATERIAL
    source["raw_json"] = {"event_time": source["event_time"].isoformat()}
    async with engine.begin() as db:
        store = await _tenant_store(db, tenant)
        incident, case = await _subjects(store, source)
        alert, original = await _member(store, incident, source, case)
        gap, _ = await _member(
            store, incident, observation(source), case, with_material=False
        )
        context = await baseline_context.capture(
            db, tenant, case, Start(expected_scope_revision=1, operation_key=uuid4())
        )
        before = await capture_activity(store, "case", case, POLICY)
        assert context.alerts[str(gap)].material is None
        assert before == await capture_activity(
            store, "case", case, POLICY, case_context=context
        )
    async with engine.begin() as db:
        store = await _tenant_store(db, tenant)
        moved = source["event_time"] + timedelta(seconds=POLICY.window_seconds)
        replacement = await _material(
            store, alert, dict(source, raw_json={"event_time": moved.isoformat()}), 2
        )
        await _material(store, gap, source, 1)
        added, _ = await _member(store, incident, source, case)
        c = models.Cases.__table__
        await db.execute(
            update(c).where(*store.where(c, c.c.id == case)).values(scope_revision=2)
        )
    async with engine.begin() as db:
        store = await _tenant_store(db, tenant)
        frozen = await capture_activity(
            store, "case", case, POLICY, case_context=context
        )
        latest = await capture_activity(store, "case", case, POLICY)
        assert frozen == before and frozen["scope_revision"] == 1
        assert latest["scope_revision"] == 2
        assert frozen["members"][str(alert)]["material_id"] == str(original)
        assert latest["members"][str(alert)]["material_id"] == str(replacement)
        assert (
            frozen["members"][str(alert)]["window"] + 1
            == latest["members"][str(alert)]["window"]
        )
        assert (
            frozen["unclassified_ids"] == [str(gap)] and not latest["unclassified_ids"]
        )
        assert compare_activity(frozen, latest)["added"] == [str(added)]
        with pytest.raises(StoreError, match="activity_context_mismatch"):
            await capture_activity(store, "case", uuid4(), POLICY, case_context=context)
        locator = await save_activity(store, frozen, now=await store.now())
    async with engine.connect() as db:
        store = await _tenant_store(db, tenant)
        restored = await read_activity(store, "case", case, locator)
        assert restored["members"] == frozen["members"]
        assert (
            await expand_activity_member(store, "case", case, locator, alert)
            == frozen["members"][str(alert)]
        )


@pytest_asyncio.fixture
async def engine():
    profile = Path(_PROFILE).resolve()
    assert profile.is_relative_to(
        Path(__file__).resolve().parents[3] / ".local" / "validation"
    )
    engine = create_async_engine(
        URL.create("postgresql+asyncpg", **json.loads(profile.read_text())),
        hide_parameters=True,
    )
    try:
        yield engine
    finally:
        await engine.dispose()
