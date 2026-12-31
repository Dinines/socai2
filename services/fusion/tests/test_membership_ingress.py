"""Opt-in PostgreSQL 16 transactions. No live Kafka, Redis, model or lake calls."""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from app.core.config import settings
from app.models.alert import FusedAlert, FusionDecision, RawAlert
from app.services import socai2_analysis_tasks
from app.services.alert_sink import PersistOutcome
from app.services.attack_chain_grouper import AttackChainGrouper
from app.services.delivery_recovery import DeliveryHold, make_snapshot, restore_snapshot
from app.services.entity_risk import EntityRiskEngine
from app.services.fusion_engine import FusionEngine
from app.services.lake_alert_receiver import LakeAlertReceiver, ReceivePolicy
from app.services.lake_alert_selection import SelectionPolicy
from app.services.socai2_sink import Socai2AlertSink
from app.workers.consumer import FusionWorker

from .test_attack_chain_grouper import _FakeRedis as ChainRedis
from .test_entity_risk import _FakeRedis as RiskRedis
from .test_lake_alert_selection import document, row
from .test_membership_preview import alert, policy
from .test_process_delivery import client_for

ROOT = Path(__file__).resolve().parents[3]
LOCAL = ROOT / "deploy/local-investigation"


def incoming(tenant, group=None, **kwargs):
    raw = alert(tenant, {"metadata": {"correlation_uid": group or str(uuid4())}},
                at=datetime.now(UTC) - timedelta(seconds=1), **kwargs)
    raw.id = raw.deterministic_id()
    return raw


def prepared(raw, incident=None):
    return FusedAlert(id=raw.id, tenant_id=raw.tenant_id, alert=raw, incident_id=incident or uuid4(),
                      fusion_decision=FusionDecision.CORRELATED, narrative="obsolete")


def test_policy_selection(monkeypatch):
    monkeypatch.delenv("SOCAI2_MEMBERSHIP_CONFIG_FILE", raising=False)
    with pytest.raises(KeyError):
        Socai2AlertSink("", analysis_policy={})
    monkeypatch.setenv("SOCAI2_MEMBERSHIP_CONFIG_FILE", str(LOCAL / "membership.example.json"))
    assert Socai2AlertSink("", analysis_policy={}).membership_policy.sources == ()


@pytest_asyncio.fixture
async def site(monkeypatch):
    # An explicit disposable DB and SET ROLE avoid accidental owner-only passes.
    path = os.getenv("SOCAI2_MEMBERSHIP_TEST_PROFILE")
    if not path:
        pytest.skip("explicit disposable membership DB required")
    profile = json.loads(Path(path).read_text())
    db = json.loads((Path(path).parent / profile["postgres"]).read_text())
    connect = {key: db[key] for key in ("host", "port", "password", "database")}
    connect["user"] = db["username"]
    tenant = uuid4()
    monkeypatch.setenv("SOCAI2_SUBJECT_RISK_CONFIG_FILE", str(LOCAL / "subject-risk.json"))
    monkeypatch.setenv("SOCAI2_ANALYSIS_TASKS_CONFIG_FILE", str(LOCAL / "analysis-tasks.json"))
    sink = Socai2AlertSink("", membership_policy=policy(incoming(tenant), "metadata.correlation_uid", max_members=3))

    async def writer(conn):
        await conn.fetchval("SELECT set_config('role',$1,false)", profile["writer"])

    async with asyncpg.create_pool(**connect, min_size=1, max_size=5, setup=writer) as pool:
        sink._pool = pool
        conn = await asyncpg.connect(**connect)
        try:
            await conn.execute("""INSERT INTO public.tenants
                (id,name,slug,plan,is_active,settings,limits,created_at,updated_at)
                VALUES ($1,$2,$2,$2,true,'{}','{}',now(),now())""", tenant, str(tenant))
            await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,false)", str(tenant))
            yield tenant, sink, conn
        finally:
            await conn.close()


async def state(conn, tenant):
    return {table: await conn.fetchval(f"SELECT count(*) FROM socai2.{table} WHERE tenant_id=$1", tenant)
            for table in ("alerts", "alert_materials", "artifacts", "incidents", "incident_alerts",
                          "analysis_tasks", "analysis_subject_state", "membership_decisions", "membership_history",
                          "membership_changes", "membership_conflicts", "lake_alert_receipts")}


async def receipt(sink, raw):
    saved = await sink.lookup_delivery(raw)
    assert saved.exists
    return restore_snapshot(saved.snapshot, raw, max_bytes=sink.snapshot_max_bytes)


@pytest.mark.asyncio
async def test_first_assignment_concurrency_and_capacity(site):
    tenant, sink, conn = site
    group = str(uuid4())
    first, second, third, fourth = (incoming(tenant, group) for _ in range(4))
    results = await asyncio.gather(*(sink.persist(prepared(raw)) for raw in (first, second, first)))
    assert sum(item.persisted for item in results) == 2 and all(item.durable for item in results)
    target = (await receipt(sink, first)).incident_id
    assert (await receipt(sink, second)).incident_id == target
    assert all(item.persisted for item in await asyncio.gather(*(sink.persist(prepared(raw, target))
                                                                 for raw in (third, fourth))))
    counts = await state(conn, tenant)
    assert counts["alerts"] == counts["alert_materials"] == counts["incident_alerts"] == 4
    assert counts["incidents"] == 2 and counts["analysis_tasks"] == 6
    rows = await conn.fetch("""SELECT d.*,h.membership_id,l.id,c.change_kind
        FROM socai2.membership_decisions d JOIN socai2.membership_history h USING(tenant_id,incident_id,alert_id,member_version)
        JOIN socai2.membership_changes c USING(tenant_id,incident_id,alert_id,member_version)
        JOIN socai2.incident_alerts l USING(tenant_id,incident_id,alert_id)
        WHERE d.tenant_id=$1 ORDER BY d.member_version""", tenant)
    assert [r["member_version"] for r in rows] == [1, 1, 2, 3]
    assert all(r["membership_id"] == r["id"] and r["change_kind"] == "added" for r in rows)
    assert all((r["member_version"] == 1) == (r["incident_task_id"] is not None) for r in rows)
    assert any("at_capacity" in candidate["reasons"] for r in rows
               for candidate in json.loads(r["report"])["candidates"])


@pytest.mark.asyncio
@pytest.mark.parametrize("same_group", [True, False])
async def test_continuous_admission_on_one_connection(site, same_group):
    tenant, sink, conn = site
    group = str(uuid4()) if same_group else None
    alerts = [incoming(tenant, group) for _ in range(7)]
    sink.membership_policy = policy(alerts[0], "metadata.correlation_uid", max_members=len(alerts))
    async with sink._pool.acquire() as ingress:
        backend = await ingress.fetchval("SELECT pg_backend_pid()")
        assert not await ingress.fetchval(
            "SELECT has_table_privilege(current_user, 'socai2.analysis_attempts', 'SELECT')")
    for raw in alerts:
        assert (await sink.persist(prepared(raw))).persisted
    async with sink._pool.acquire() as ingress:
        assert await ingress.fetchval("SELECT pg_backend_pid()") == backend
    counts = await state(conn, tenant)
    assert counts["alerts"] == counts["incident_alerts"] == len(alerts)
    assert counts["incidents"] == (1 if same_group else len(alerts))
    assert counts["analysis_subject_state"] == counts["analysis_tasks"] == len(alerts) + counts["incidents"]
    assert (await sink.persist(prepared(alerts[0]))).outcome is PersistOutcome.DUPLICATE
    assert await state(conn, tenant) == counts


@pytest.mark.asyncio
async def test_unrelated_lock_replay_and_conflict(site):
    tenant, sink, conn = site
    raw = incoming(tenant)
    candidate = prepared(raw)
    assert (await sink.persist(candidate, delivery_snapshot=make_snapshot(candidate))).persisted
    original = await receipt(sink, raw)
    upstream = await conn.fetchval("""SELECT report->>'input_snapshot_sha256' FROM socai2.membership_decisions
        WHERE tenant_id=$1 AND alert_id=$2""", tenant, raw.id)
    assert upstream == make_snapshot(candidate)["sha256"] != make_snapshot(original)["sha256"]
    assert original.incident_id != candidate.incident_id and original.narrative != candidate.narrative
    async with conn.transaction():
        await conn.execute("SELECT id FROM socai2.incidents WHERE tenant_id=$1 FOR UPDATE", tenant)
        other = incoming(tenant)
        result = await asyncio.wait_for(sink.persist(prepared(other, original.incident_id)), 3)
        assert result.persisted
    doc = await conn.fetchval("SELECT report FROM socai2.membership_decisions WHERE tenant_id=$1 AND alert_id=$2",
                              tenant, other.id)
    assert not json.loads(doc)["candidates"]
    # A pre-commit cache hit is not a durable receipt, even in a batch.
    stale = prepared(incoming(tenant))
    stale.fusion_decision = FusionDecision.DUPLICATE
    stale.duplicate_of, stale.incident_id = raw.id, None
    assert (await sink.persist_many([stale]))[0].persisted
    actual = await receipt(sink, stale.alert)
    assert actual.duplicate_of is None and actual.fusion_decision == FusionDecision.NEW_INCIDENT
    sink.membership_policy = policy(raw, rule_version=str(uuid4()), sources=[])
    before = await state(conn, tenant)
    changes = {"field_metadata": {"retry_count": 1}, "created_at": datetime.now(UTC)}
    retry = raw.model_copy(update=changes)
    assert (await sink.persist(prepared(retry))).outcome is PersistOutcome.DUPLICATE
    assert before == await state(conn, tenant)
    conflict = raw.model_copy(update={"field_metadata": {"source_version": str(uuid4())}})
    batch = await sink.persist_many([prepared(conflict), prepared(conflict)])
    assert all(item.outcome is PersistOutcome.DUPLICATE for item in batch)
    assert await state(conn, tenant) == {**before, "membership_conflicts": 1}
    assert await receipt(sink, raw) == original


@pytest.mark.asyncio
async def test_worker_rolls_back_retries_and_publishes_only_committed_result(site, monkeypatch):
    tenant, sink, conn = site
    chains, risk = AttackChainGrouper(ChainRedis()), EntityRiskEngine(RiskRedis())
    risk.observe = AsyncMock(wraps=risk.observe)
    chains.commit = AsyncMock(wraps=chains.commit)
    engine = FusionEngine(None, None, chain_grouper=chains, entity_risk=risk)
    worker = FusionWorker(engine, sink=sink)
    worker._producer = SimpleNamespace(send_and_wait=AsyncMock())
    group = str(uuid4())
    host = str(uuid4())
    first, second = incoming(tenant, group, hostname=host), incoming(tenant, group, hostname=host)
    before = await state(conn, tenant)
    register = socai2_analysis_tasks.register_initial

    async def fail_after_insert(*args, **kwargs):
        await register(*args, **kwargs)
        if kwargs.get("subject_type") == "incident":
            raise ValueError("simulated_initial_task_failure")

    with monkeypatch.context() as fault:
        fault.setattr(socai2_analysis_tasks, "register_initial", fail_after_insert)
        with pytest.raises(DeliveryHold):
            await worker.process_alert(first)
    assert before == await state(conn, tenant)
    worker._producer.send_and_wait.assert_not_awaited()
    chains.commit.assert_not_awaited()
    risk.observe.assert_not_awaited()
    assert not chains._redis.store
    await worker._process_message(first.model_dump(mode="json"), settings.kafka_topic_alerts_raw)
    frozen = await receipt(sink, first)
    async with client_for(worker, tenant) as client:
        response = await client.post("/process", json=second.model_dump(mode="json"))
        assert response.status_code == 200
        assert response.json()["incident_id"] == str(frozen.incident_id)
    changed = first.model_copy(update={"title": str(uuid4())})
    assert await worker.process_alert(changed) == frozen
    assert await worker.process_alert(first) == frozen
    assert chains.commit.await_count == risk.observe.await_count == 2
    assert (await risk.get(tenant, "host", host)).alert_count == 2
    next_chain = (await receipt(sink, second)).enrichments["attack_chain"]
    assert frozen.enrichments["attack_chain"]["chain_id"] == next_chain["chain_id"]
    assert next_chain["prior_alert_ids"] == [str(first.id)]
    assert (await state(conn, tenant))["membership_conflicts"] == 1
    messages = [call.kwargs["value"] for call in worker._producer.send_and_wait.await_args_list]
    assert len(messages) == 4 and all(m["incident_id"] == str(frozen.incident_id) for m in messages)
    assert [m["fusion_decision"] for m in messages] == ["new_incident", "correlated", "new_incident", "new_incident"]
    assert messages[-1]["alert"] == frozen.alert.model_dump(mode="json")
    unstable = RawAlert(tenant_id=tenant, source="lyc-unstable", title=str(uuid4()))
    with pytest.raises(DeliveryHold):
        await worker.process_alert(unstable)


@pytest.mark.asyncio
async def test_lake_first_receipt_and_cross_batch_conflict(site):
    tenant, sink, conn = site
    selection = SelectionPolicy.load(ROOT / "deploy/aisoc21/lake-alert-selection-4a/selection.example.json")
    selection.body["tenant_id"] = str(tenant)
    receive = ReceivePolicy.load(ROOT / "deploy/aisoc21/lake-alert-receive-4b/receive.example.json")
    receive.body.update(postgres_database=await conn.fetchval("SELECT current_database()"),
                        source="lyc-lake", connector_type="lyc-lake", connector_id=None)
    sink.analysis_policy = receive.body["initial_analysis"]
    sink.material_max_bytes = receive.body["limits"]["material_bytes"]
    sink.snapshot_max_bytes = receive.body["limits"]["snapshot_bytes"]
    receiver = LakeAlertReceiver(selection, receive, sink, FusionEngine(None, None))
    doc = document()
    doc["metadata"]["uid"] = str(uuid4())
    first = row(doc, selection)
    saved = await receiver.receive(first)
    assert saved.state == "created"
    assert (await receiver.receive(row(doc, selection, offset=2))).state == "duplicate"
    before = await state(conn, tenant)
    result = await receiver.receive(row({**doc, "message": str(uuid4())}, selection, offset=3))
    assert (result.state, result.reason) == ("held", "immutable_source_content_conflict")
    assert await state(conn, tenant) == {**before, "membership_conflicts": 1}
    assert (await receiver.lookup_receipt(first)).incident_id == saved.incident_id


@pytest.mark.asyncio
async def test_first_diagnosis_batch_survives_second_member_and_replay(site):
    tenant, sink, conn = site
    sink.analysis_policy = {**sink.analysis_policy, "incident_initial_wait_seconds": 45,
                            "incident_initial_urgent_severities": []}
    group = str(uuid4())
    first, second = incoming(tenant, group), incoming(tenant, group)
    assert (await sink.persist(prepared(first))).persisted
    query = """SELECT w.*,t.submitted_at FROM socai2.incident_initial_waits w
        JOIN socai2.analysis_tasks t ON t.tenant_id=w.tenant_id AND t.id=w.task_id
        WHERE w.tenant_id=$1"""
    original, = await conn.fetch(query, tenant)
    assert original["reason_code"] == "awaiting_triage"
    assert original["deadline_at"] == original["ready_at"] == original["submitted_at"] + timedelta(seconds=45)
    member, = json.loads(original["first_batch"])
    ref = await conn.fetchrow("""SELECT alert_id,material_id,alert_task_id
        FROM socai2.membership_decisions WHERE tenant_id=$1""", tenant)
    assert member == {"alert_id": str(ref["alert_id"]), "material_id": str(ref["material_id"]),
                      "triage_task_id": str(ref["alert_task_id"])}
    sink.analysis_policy = {**sink.analysis_policy, "incident_initial_wait_seconds": 0}
    for raw in (second, first):
        assert (await sink.persist(prepared(raw))).durable
    assert await conn.fetch(query, tenant) == [original]


def test_initial_wait_config_rejects_out_of_range_values():
    for seconds in (False, 3.5, -1, 10, 12):
        with pytest.raises(ValueError):
            socai2_analysis_tasks._wait_options({"incident_initial_wait_seconds": seconds,
                "automatic_window_seconds": 12, "incident_check_interval_seconds": 10})


@pytest.mark.asyncio
async def test_platform_trigger_membership_and_replay(site):
    from .test_membership_preview import platform_policy, platform_rules

    tenant, sink, conn = site
    first, second, other = platform_rules(tenant)
    await conn.execute(
        """INSERT INTO public.connectors
           (id,tenant_id,name,connector_type,category,is_enabled,auth_config,connector_config,
            health_status,events_ingested,events_dropped,error_count,oauth_provisioned,
            oauth_refresh_failures,tags,created_at,updated_at)
           VALUES ($1,$2,$3,$3,$3,true,'{}','{}',$3,0,0,0,false,0,'[]',now(),now())""",
        first.connector_id, tenant, first.connector_type,
    )
    sink.membership_policy = platform_policy(first)
    results = await asyncio.gather(*(sink.persist(prepared(raw)) for raw in (first, second)))
    assert all(result.persisted for result in results)
    assert (await sink.persist(prepared(other))).persisted
    assert (await sink.persist(prepared(first))).outcome is PersistOutcome.DUPLICATE
    target = (await receipt(sink, first)).incident_id
    assert (await receipt(sink, second)).incident_id == target
    assert (await receipt(sink, other)).incident_id != target
    counts = await state(conn, tenant)
    assert counts["alerts"] == counts["incident_alerts"] == counts["membership_decisions"] == 3
    assert counts["incidents"] == 2 and counts["analysis_tasks"] == 5
    rows = await conn.fetch("""SELECT alert_task_id,incident_task_id,report
        FROM socai2.membership_decisions WHERE tenant_id=$1 AND incident_id=$2 ORDER BY member_version""",
        tenant, target)
    assert len({row["alert_task_id"] for row in rows if row["alert_task_id"]}) == 2
    assert rows[0]["incident_task_id"] and rows[1]["incident_task_id"] is None
    assert json.loads(rows[1]["report"])["candidates"][0]["members"][0]["matches"] == ["platform_trigger"]
