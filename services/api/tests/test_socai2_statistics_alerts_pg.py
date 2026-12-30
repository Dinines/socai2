"""R6 alert metrics against the isolated native tables and platform source view."""

import json
from datetime import timedelta
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as flow
import test_socai2_activity_snapshot_pg as snapshot
from app.models import socai2 as m
from app.socai2.statistics_alerts import load
from app.socai2.statistics_contracts import StatisticsQuery
from sqlalchemy import insert, text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg
from test_socai2_activity_snapshot_pg import _add, _assess, _material
from test_socai2_incident_accumulation_pg import add
from test_socai2_incident_initial_wait_pg import member

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required"),
]


async def test_platform_delivery_ack_and_window(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        await member(f)
        event = uuid4()
        generated = await f.repo.now() - timedelta(seconds=30)
        raw = {
            "created_at": generated.isoformat(),
            "source_event_ids": [str(event)],
            "raw_event": {"detection_sources": [{"ingest_id": str(uuid4())}]},
        }

        class PlatformMaterial:
            @staticmethod
            def values(**fields):
                fields.update(
                    raw_json=raw,
                    raw_text=json.dumps(raw),
                    received_at=generated + timedelta(seconds=1),
                )
                return insert(m.AlertMaterials).values(**fields)

        def platform_insert(model):
            return PlatformMaterial if model is m.AlertMaterials else insert(model)

        monkeypatch.setattr(flow, "insert", platform_insert)
        aid, _ = await add(f)
        async with f.tasks.transaction(f.tenant) as store:
            mid = f.members[aid]
            await _add(
                store,
                m.AlertSourceRefs,
                alert_id=aid,
                material_id=mid,
                source_namespace="lyc",
                source_event_id=str(event),
                relation_kind="source_event",
                observed_at=generated - timedelta(seconds=9),
            )
            params = {"t": f.tenant, "a": aid}
            await store.db.execute(
                text("""
                INSERT INTO socai2.ingress_versions
                SELECT tenant_id,alert_id,artifact_id,'lyc','lyc',gen_random_uuid(),gen_random_uuid(),1,repeat('a',64)
                FROM socai2.membership_decisions WHERE tenant_id=:t AND alert_id=:a
            """),
                params,
            )
            await store.db.execute(
                text("""
                INSERT INTO socai2.platform_detection_deliveries
                SELECT tenant_id,gen_random_uuid(),receipt_id FROM socai2.ingress_versions,generate_series(1,2)
                WHERE tenant_id=:t AND alert_id=:a
            """),
                params,
            )
            for status, delay in (("new", 3), ("in_progress", 8)):
                activity = await _add(
                    store,
                    m.Activities,
                    operation_id=uuid4(),
                    detail={},
                    actor=f.actor.snapshot(),
                    action="alerts_management_updated",
                    subject_alert_id=aid,
                    occurred_at=generated + timedelta(seconds=delay),
                    summary="lyc",
                )
                await _add(
                    store,
                    m.ActivityTargets,
                    alert_id=aid,
                    activity_id=activity,
                    result_state="succeeded",
                    before_value={"handling_status": "new"},
                    after_value={"handling_status": status},
                )
        async with f.tasks.transaction(f.tenant, readonly=True) as store:
            cutoff = await store.now()
            facts = await load(store, StatisticsQuery(time_from=f.event_time), cutoff)
            assert len(facts) == 2
            platform, direct = sorted(facts, key=lambda x: x.key != str(aid))
            assert platform.dimensions["origin"] == "platform_detection"
            assert direct.dimensions["origin"] == "other"
            assert platform.dimensions["detector"] == "lyc" + f.iid.hex[:8]
            assert platform.values["risk_known_rate"] == 0
            assert platform.values["mttd_seconds"] == 9
            assert platform.values["mtta_seconds"] == 8
            assert platform.values["arrival_seconds"] == 1
            assert (
                direct.values["mttd_seconds"] is direct.values["mtta_seconds"] is None
            )
            assert not await load(store, StatisticsQuery(time_to=f.event_time), cutoff)
            assert not await load(
                store, StatisticsQuery(source_namespace=uuid4().hex), cutoff
            )


async def test_feedback_compares_only_prior_model_on_same_material(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        await member(f)
        aid, mid = next(iter(f.members.items()))
        async with f.tasks.transaction(f.tenant) as store:
            at = await store.now()

            async def assessment(store, model, **values):
                if model is m.AlertAssessments:
                    values["verdict"] = "true_positive"
                return await _add(store, model, **values)

            monkeypatch.setattr(snapshot, "_add", assessment)
            await _assess(store, aid, mid, at)
            second = await _material(store, aid, {"detection": {}, "ocsf_json": {}}, 2)
            for n, material in enumerate([mid, second], 1):
                await _add(
                    store,
                    m.AlertAssessments,
                    alert_id=aid,
                    input_material_id=material,
                    kind="human_feedback",
                    producer="lyc",
                    actor=f.actor.snapshot(),
                    verdict="false_positive" if n == 1 else "benign",
                    assessed_at=at + timedelta(microseconds=n),
                    operation_key=uuid4().hex,
                )
        async with f.tasks.transaction(f.tenant, readonly=True) as store:
            (before,) = await load(store, StatisticsQuery(), at)
            assert before.values["feedback_alerts"] == 0
            (first,) = await load(
                store, StatisticsQuery(), at + timedelta(microseconds=1)
            )
            assert first.values["triage_seconds"] == 0
            assert first.values["overturn_rate"] == 1
            assert "false_positive_share" not in before.values
            assert first.values["false_positive_share"] == 1
            (latest,) = await load(store, StatisticsQuery(), await store.now())
            assert latest.values["feedback_alerts"] == 1
            assert latest.values["false_positive_share"] == 0
            assert "overturn_rate" not in latest.values
