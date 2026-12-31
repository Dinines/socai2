"""Run only with an explicit batch-local, isolated Postgres 16 profile."""

import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from app.models.tenant import Tenant
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.response_advice_generation import AdvicePolicy, AdviceProjection
from app.socai2.response_advice_tasks import (
    AdviceWorker,
    ResponseAdviceService,
    enqueue_advice,
)
from app.socai2.runtime_policy import active_policy
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import response_advice_service
from investigation_http.main import app
from response_advice_pg_sources import seed
from sqlalchemy import URL, insert, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_socai2_response_advice import choice, context

ROOT = Path(__file__).resolve().parents[3]
PROFILE = os.getenv("SOCAI2_ADVICE_TEST_PROFILE")
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PROFILE, reason="isolated advice profile required")]


@pytest_asyncio.fixture
async def database():
    path = Path(PROFILE).resolve()
    assert path.is_relative_to(ROOT / ".local" / "validation")
    params = json.loads(path.read_text())
    def engine(role):
        if params.get("isolated_container"):
            # Same temporary loopback instance as the Case flow tests. Use
            # the actual reader/writer roles without persisting login changes.
            assert params["host"] in {"127.0.0.1", "::1"}
            assert (path.parent / "container").read_text().strip() == params["isolated_container"]
            url = URL.create("postgresql+asyncpg", **{k: params[k] for k in
                ("username", "host", "database", "password", "port")})
            return create_async_engine(url, hide_parameters=True,
                connect_args={"server_settings": {"role": params[role]}})
        assert params["host"].startswith("/private/tmp/socai-advice.")
        return create_async_engine(
            URL.create("postgresql+asyncpg", username=params[role], host=params["host"], database=params["database"]),
            hide_parameters=True,
        )

    engines = [engine(role) for role in ("owner", "writer", "reader")]
    tenant = uuid4()
    owner, writer, reader = [async_sessionmaker(engine, expire_on_commit=False) for engine in engines]
    try:
        async with owner.begin() as db:
            await db.execute(insert(Tenant.__table__).values(id=tenant, name="lyc", slug=str(tenant)))
        yield tenant, owner, writer, reader
    finally:
        for engine in engines:
            await engine.dispose()


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
async def test_source(database, kind):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, kind)
    service = ResponseAdviceService(reader)
    before = await service.read(tenant, kind, source.subject_id)
    assert before.review_hint and before.advice is None and before.task_id is None
    assert before.state == "not_generated" and before.source == source
    async with ResponseAdviceService(writer).transaction(tenant) as store:
        task = await enqueue_advice(store, source)
        assert task == await enqueue_advice(store, source)
    current = await service.read(tenant, kind, source.subject_id)
    assert current.review_hint is None
    assert current.state == "queued" and current.task_id == task


class Gateway:
    def __init__(self):
        model = active_policy().model
        self.provider = model.protocol
        self.model = model.alias
        self.schema_profile = model.schema_profile
        self.calls = []
        self.mode = "complete"
        self.on_request = None

    async def configure(self, service, tenant):
        return True

    async def measure(self, wire, stage):
        output = wire["max_tokens"]
        return {
            "body_sha256": digest(wire),
            "wire_bytes": len(encoded(wire)),
            "context_tokens": active_policy().model.context_for(stage),
            "output_tokens": output,
            "reserved_total_tokens": output + 100,
            "context_fits": True,
        }

    async def complete(self, wire, timeout):
        self.calls.append(wire)
        if self.on_request is not None:
            await self.on_request()
        if self.mode == "unknown":
            raise TimeoutError
        content = json.dumps({"items": [choice()]})
        if self.mode == "invalid":
            content = '{"items":[]}'
        return {
            "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 18, "total_tokens": 30},
        }


async def project(store, resolved):
    source = resolved.source
    ctx = context(source.subject_type).model_dump()
    ctx["source"], ctx["verdict"] = source, resolved.verdict
    ctx["targets"]["T"]["ref"] = str(source.subject_id)
    ctx["members"] = []
    ctx["targets"]["T"]["member_refs"] = []
    return AdviceProjection(
        context=ctx,
        assessment="assessment",
        targets={"T": "review target"},
        evidence={"E1": "observation", "E2": "label", "E3": "unrelated"},
        knowledge={"K": "guidance"},
        playbooks={"P": "procedure"},
        limitations=("scope",),
        incomplete_scope=source.subject_type == "incident",
    )


def worker(writer, gateway, projector=project):
    policy = AdvicePolicy.load(ROOT / "deploy/local-investigation/response-advice.example.toml")
    return AdviceWorker(
        writer,
        policy.model_copy(update={"enabled": True}),
        {kind: projector for kind in ("alert", "incident", "case")},
        gateway_factory=lambda: gateway,
    )


async def register(sessions, tenant, source):
    async with ResponseAdviceService(sessions).transaction(tenant) as store:
        return await enqueue_advice(store, source)


async def http_read(monkeypatch, sessions, tenant, source, params):
    user = BusinessContext(tenant_id=tenant, user_id=uuid4(), email="advice-reader")
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(
        app.dependency_overrides, response_advice_service, lambda: ResponseAdviceService(sessions)
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(
            f"/api/v1/socai2/{source.subject_type}s/{source.subject_id}/response-advice", params=params
        )


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
async def test_pg_through_http(database, kind, monkeypatch):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, kind)
    gateway = Gateway()
    consumer = worker(writer, gateway)
    service = ResponseAdviceService(reader)
    with pytest.raises(RuntimeError):
        async with consumer.transaction(tenant) as store:
            await enqueue_advice(store, source)
            raise RuntimeError
    assert (await service.read(tenant, kind, source.subject_id)).state == "not_generated"
    task = await register(writer, tenant, source)

    async def observe_running():
        view = await service.read(tenant, kind, source.subject_id)
        assert view.review_hint is None
        assert view.state == "running" and view.advice is None
        assert await consumer.run_one(tenant) is None

    gateway.on_request = observe_running
    claims = await asyncio.gather(consumer.run_one(tenant), consumer.run_one(tenant))
    assert set(claims) == {task, None}
    current = await service.read(tenant, kind, source.subject_id)
    assert current.state == "completed", current.error_code
    assert current.advice.status == ("partial" if kind == "incident" else "complete")
    assert task == await register(writer, tenant, source)
    assert await consumer.run_one(tenant) is None
    assert len(gateway.calls) == 1
    wire = gateway.calls[0]
    assert str(source.subject_id) not in str(wire)
    assert "unrelated" not in str(wire)
    assert len(wire["messages"]) == 2
    assert wire["response_format"]["json_schema"]["name"] == "response_advice"
    params = (
        {"assessment_id": source.assessment_id}
        if kind == "case"
        else {"run_id": source.run_id, "result_id": source.result_id}
    )
    for query, state in (({}, "current"), (params, "historical")):
        response = await http_read(monkeypatch, reader, tenant, source, query)
        assert response.status_code == 200
        data = response.json()
        assert data["review_hint"] is None
        assert data["source_state"] == state and data["advice"] == current.advice.model_dump(mode="json")
        assert not {"request", "receipt"} & data.keys()
    wrong = {**params, ("assessment_id" if kind == "case" else "run_id"): uuid4()}
    assert (await http_read(monkeypatch, reader, tenant, source, wrong)).status_code == 404
    assert (await http_read(monkeypatch, reader, uuid4(), source, {})).status_code == 404
    assert len(gateway.calls) == 1
    async with consumer.transaction(tenant) as store:
        snapshot = (
            (
                await store.db.execute(
                    text("""
            SELECT request, receipt FROM socai2.response_advice_attempts
             WHERE tenant_id=:tenant AND task_id=:id AND attempt=1
        """),
                    {"tenant": tenant, "id": task},
                )
            )
            .mappings()
            .one()
        )
        assert snapshot["request"]["request"]["wire"] == wire
        assert snapshot["receipt"]["model"]["execution"] == "returned"
        assert snapshot["receipt"]["current_at_finish"]


@pytest.mark.parametrize("kind,basis", [("alert", "分诊"), ("incident", "成员告警"), ("case", "成员事件")])
@pytest.mark.parametrize("mode", ["invalid", "unknown", "unavailable", "mismatch"])
async def test_current_review_hint_through_http(database, monkeypatch, kind, basis, mode):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, kind)
    task = await register(writer, tenant, source)
    gateway = Gateway()
    gateway.mode = mode

    async def prepare(store, resolved):
        if mode == "unavailable":
            raise StoreError("model_not_configured", 503)
        if mode == "mismatch":
            raise StoreError("advice_projection_mismatch", 422)
        return await project(store, resolved)

    await worker(writer, gateway, prepare).run_one(tenant)
    current = (await http_read(monkeypatch, reader, tenant, source, {})).json()
    assert current["state"] == ("unknown" if mode == "unknown" else "failed")
    assert current["advice"] is None and current["error_code"]
    assert current["task_id"] == str(task) and current["attempt"] == 1
    if mode == "mismatch":
        assert current["review_hint"] is None
    else:
        assert basis in current["review_hint"]
        assert current["review_hint"].startswith("先核对") == (mode == "unknown")
    params = (
        {"assessment_id": source.assessment_id}
        if kind == "case"
        else {"run_id": source.run_id, "result_id": source.result_id}
    )
    history = (await http_read(monkeypatch, reader, tenant, source, params)).json()
    assert history == {**current, "source_state": "historical", "review_hint": None}
    assert len(gateway.calls) == int(mode in ("invalid", "unknown"))


async def test_retry_only_known_failure_keeps_original(database):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "incident")
    task = await register(writer, tenant, source)
    gateway = Gateway()
    gateway.mode = "invalid"
    consumer = worker(writer, gateway)
    read = ResponseAdviceService(reader)
    await consumer.run_one(tenant)
    failed = await read.read(tenant, "incident", source.subject_id)
    assert (failed.state, failed.error_code, failed.advice) == ("failed", "invalid_response", None)
    gateway.mode = "complete"
    assert await consumer.run_one(tenant) is None
    await consumer.retry_failed(tenant, task, attempt=1)
    with pytest.raises(StoreError):
        await consumer.retry_failed(tenant, task, attempt=1)
    assert await consumer.run_one(tenant) == task
    view = await read.read(tenant, "incident", source.subject_id)
    assert (view.state, view.attempt) == ("completed", 2)
    assert view.advice.result_id == source.result_id
    async with consumer.transaction(tenant) as store:
        rows = (
            (
                await store.db.execute(
                    text("""
            SELECT state,receipt,advice FROM socai2.response_advice_attempts
             WHERE tenant_id=:tenant AND task_id=:id ORDER BY attempt
        """),
                    {"tenant": tenant, "id": task},
                )
            )
            .mappings()
            .all()
        )
        assert [r["state"] for r in rows] == ["failed", "completed"]
        assert rows[0]["receipt"]["model"]["content"] and rows[0]["advice"] is None
        assert rows[1]["advice"] == view.advice.model_dump(mode="json")


async def test_unknown_never_reissues(database):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "alert")
    task = await register(writer, tenant, source)
    gateway = Gateway()
    gateway.mode = "unknown"
    consumer = worker(writer, gateway)
    await consumer.run_one(tenant)
    view = await ResponseAdviceService(reader).read(tenant, "alert", source.subject_id)
    assert view.state == "unknown" and view.advice is None
    with pytest.raises(StoreError):
        await consumer.retry_failed(tenant, task, attempt=1)
    assert await register(writer, tenant, source) == task
    assert await consumer.run_one(tenant) is None and len(gateway.calls) == 1


@pytest.mark.parametrize("when", ["queued", "in_flight"])
async def test_changed_assessment_never_exposes_old_advice(database, when, monkeypatch):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "case")
    task = await register(writer, tenant, source)
    gateway = Gateway()

    async def change():
        await seed(owner, tenant, "case", source.subject_id)

    if when == "queued":
        await change()
    else:
        gateway.on_request = change
    await worker(writer, gateway).run_one(tenant)
    current = (await http_read(monkeypatch, reader, tenant, source, {})).json()
    assert current["source"]["assessment_id"] != str(source.assessment_id)
    assert current["state"] == "not_generated" and current["advice"] is None
    historical = (
        await http_read(monkeypatch, reader, tenant, source, {"assessment_id": source.assessment_id})
    ).json()
    assert historical["task_id"] == str(task) and historical["source_state"] == "historical"
    if when == "queued":
        assert not gateway.calls
        assert historical["state"] == "skipped" and historical["error_code"] == "source_changed"
    else:
        assert historical["state"] == "completed" and historical["advice"]["assessment_id"] == str(
            source.assessment_id
        )
        assert historical["advice"]["run_id"] is None


async def test_reject_unrelated_source_and_wrong_tenant(database):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "case")
    with pytest.raises(StoreError):
        await register(writer, uuid4(), source)
    with pytest.raises(StoreError):
        await register(
            writer, tenant, source.model_copy(update={"assessment_revision": source.assessment_revision + 1})
        )
    task = await register(writer, tenant, source)
    async with ResponseAdviceService(reader).transaction(uuid4(), readonly=True) as store:
        assert (
            await store.db.execute(
                text("SELECT id FROM socai2.response_advice_tasks WHERE id=:id"), {"id": task}
            )
        ).first() is None


async def test_reader_scope_and_tamper_are_not_empty_results(database, monkeypatch):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "alert")
    task = await register(writer, tenant, source)
    consumer = worker(writer, Gateway())
    await consumer.run_one(tenant)
    async with ResponseAdviceService(reader).transaction(tenant, readonly=True) as store:
        assert (
            await store.db.execute(
                text("""
            SELECT NOT has_column_privilege('socai2.response_advice_attempts','request','select')
               AND NOT has_column_privilege('socai2.response_advice_attempts','receipt','select')
               AND NOT has_table_privilege('socai2.response_advice_tasks','update')
        """)
            )
        ).scalar_one()
    async with consumer.transaction(tenant) as store:
        await store.db.execute(
            text("""
            UPDATE socai2.response_advice_attempts SET sha256=repeat('0',64)
             WHERE tenant_id=:tenant AND task_id=:id
        """),
            {"tenant": tenant, "id": task},
        )
    assert (await http_read(monkeypatch, reader, tenant, source, {})).status_code == 503


async def test_missing_candidates_never_sent(database):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "case")
    await register(writer, tenant, source)
    gateway = Gateway()

    async def empty(store, resolved):
        data = (await project(store, resolved)).model_dump()
        data["context"]["targets"] = {}
        data["targets"] = {}
        return AdviceProjection.model_validate(data)

    await worker(writer, gateway, empty).run_one(tenant)
    view = await ResponseAdviceService(reader).read(tenant, "case", source.subject_id)
    assert view.review_hint and view.advice is None
    assert view.state == "skipped" and view.error_code == "no_eligible_target" and not gateway.calls


async def test_cancellation_after_return_still_saves_once(database, monkeypatch):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "case")
    await register(writer, tenant, source)
    gateway = Gateway()
    consumer = worker(writer, gateway)
    saving = asyncio.Event()
    release = asyncio.Event()
    finish = consumer._finish

    async def pause(*args, **kwargs):
        saving.set()
        await release.wait()
        return await finish(*args, **kwargs)

    monkeypatch.setattr(consumer, "_finish", pause)
    call = asyncio.create_task(consumer.run_one(tenant))
    await asyncio.wait_for(saving.wait(), timeout=5)
    call.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await call
    view = await ResponseAdviceService(reader).read(tenant, "case", source.subject_id)
    assert view.state == "completed" and view.advice is not None
    assert await consumer.run_one(tenant) is None and len(gateway.calls) == 1


async def test_no_source_no_work_and_disabled(database):
    tenant, owner, writer, reader = database
    source = await seed(owner, tenant, "alert")
    async with ResponseAdviceService(owner).transaction(tenant) as store:
        await store.db.execute(
            text("UPDATE socai2.alerts SET latest_triage_id=NULL WHERE tenant_id=:t AND id=:i"),
            {"t": tenant, "i": source.subject_id},
        )
    view = await ResponseAdviceService(reader).read(tenant, "alert", source.subject_id)
    assert view.review_hint is None
    assert view.source_state == "missing" and view.source is None and view.task_id is None
    with pytest.raises(StoreError):
        await register(writer, tenant, source)
    another = await seed(owner, tenant, "alert")
    await register(writer, tenant, another)
    policy = AdvicePolicy.load(ROOT / "deploy/local-investigation/response-advice.example.toml")
    assert await AdviceWorker(writer, policy, {"alert": project}).run_one(tenant) is None
    assert (await ResponseAdviceService(reader).read(tenant, "alert", another.subject_id)).state == "queued"
