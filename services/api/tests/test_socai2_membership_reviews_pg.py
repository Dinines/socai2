"""Isolated PostgreSQL, native relations, real transactions. No dispatch to a model."""

import asyncio
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from app.models import socai2 as m
from app.models.tenant import Tenant, User
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_service import CaseService
from app.socai2.membership_review import MembershipReviewService
from app.socai2.page_reader import PageReadService
from sqlalchemy import insert, select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / "deploy/local-investigation"
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.getenv("SOCAI2_MEMBERSHIP_REVIEWS_PG"),
        reason="requires isolated membership review database",
    ),
]


class ReviewFlow:
    def __init__(self, sessions, tenant, actor):
        self.tenant, self.actor = tenant, actor
        self.service = MembershipReviewService(sessions)
        self.tasks = AnalysisTaskService(sessions, AnalysisTaskPolicy.load())
        self.cases = CaseService(sessions)
        self.pages = PageReadService(sessions)
        self.old, self.target = uuid4(), uuid4()
        self.moving, self.other = uuid4(), uuid4()

    async def add(self, incident, alert, severity):
        mid = uuid4()
        async with self.cases.transaction(self.tenant) as s:
            if not await s.one(
                select(m.Incidents.id).where(m.Incidents.id == incident)
            ):
                await s.db.execute(
                    insert(m.Incidents).values(
                        id=incident,
                        tenant_id=self.tenant,
                        source_namespace="lyc-membership",
                        source_incident_id=str(incident),
                        title="Incident",
                    )
                )
            await s.db.execute(
                insert(m.Alerts).values(
                    id=alert,
                    tenant_id=self.tenant,
                    title="Alert",
                    severity=severity,
                    source_namespace="lyc-membership",
                    source_identity_key=str(alert),
                    connector_type="lyc-review",
                    latest_material_id=mid,
                )
            )
            await s.db.execute(
                insert(m.AlertMaterials).values(
                    id=mid,
                    tenant_id=self.tenant,
                    alert_id=alert,
                    revision=1,
                    raw_json={"source": "lyc-review"},
                    detection={},
                    retention={},
                    source_scope={},
                    material_state="complete",
                )
            )
            await s.db.execute(
                insert(m.IncidentAlerts).values(
                    id=uuid4(),
                    tenant_id=self.tenant,
                    incident_id=incident,
                    alert_id=alert,
                    membership_source="legacy",
                    correlation_basis={},
                    basis_version="legacy",
                    source_operation_id=uuid4(),
                )
            )

    async def create(self, **selection):
        result = await self.cases.create_case(
            self.tenant,
            CaseCreate(title="Investigation", operation_key=uuid4(), **selection),
            actor=self.actor,
        )
        return result.primary_case_id

    async def submit(self):
        result = await self.tasks.submit(
            self.tenant,
            kind="incident_diagnosis",
            subject_id=self.old,
            source="user",
            intent="rerun",
            operation_key=uuid4(),
            submitted_by=self.actor.user_id,
        )
        return result["task_id"]

    async def plan(self, **intent):
        intent = intent or {"target_incident_id": self.target}
        p = await self.service.preview(self.tenant, self.moving, intent)
        return p, dict(
            **intent,
            preview_id=p["preview_id"],
            expected=p["expected"],
            operation_key=str(uuid4()),
            reason="纠正关联",
            basis="核对材料",
        )

    async def review(self, command):
        return await self.service.review(
            self.tenant, self.moving, command, actor=self.actor
        )


@pytest_asyncio.fixture
async def flow(monkeypatch):
    path = Path(os.environ["SOCAI2_MEMBERSHIP_REVIEWS_PG"]).resolve()
    assert path.is_relative_to(ROOT / ".local/validation")
    profile = json.loads(path.read_text())
    role = profile.pop("writer_role", None)
    url = URL.create("postgresql+asyncpg", **profile)
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for key, filename in {
        "MEMBERSHIP": "membership.example.json",
        "ANALYSIS_TASKS": "analysis-tasks.json",
        "CASE_ALLOCATION": "case-allocation.json",
        "SUBJECT_RISK": "subject-risk.json",
    }.items():
        monkeypatch.setenv(f"SOCAI2_{key}_CONFIG_FILE", str(PROFILE / filename))
    monkeypatch.setenv(
        "SOCAI2_INVESTIGATION_POLICY",
        str(PROFILE / "investigation-policy-case-v1.toml"),
    )
    from app.socai2.runtime_policy import active_policy

    active_policy.cache_clear()
    engine = create_async_engine(url, hide_parameters=True)
    writer = (
        create_async_engine(
            url, hide_parameters=True, connect_args={"server_settings": {"role": role}}
        )
        if role
        else engine
    )
    tenant, user = uuid4(), uuid4()
    try:
        async with engine.begin() as db:
            await db.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name="Review", slug=str(tenant)
                )
            )
            await db.execute(
                insert(User.__table__).values(
                    id=user,
                    tenant_id=tenant,
                    email=f"{user}@example.invalid",
                    username=str(user),
                    hashed_password="!disabled",
                    role="analyst",
                    is_active=True,
                )
            )
        f = ReviewFlow(
            async_sessionmaker(engine, expire_on_commit=False),
            tenant,
            Actor(user_id=user, name="Analyst"),
        )
        await f.add(f.old, f.moving, "high")
        await f.add(f.target, f.other, "low")
        f.service = MembershipReviewService(
            async_sessionmaker(writer, expire_on_commit=False)
        )
        if role:
            async with f.service.transaction(tenant, readonly=True) as store:
                assert (
                    await store.db.execute(
                        text(
                            "SELECT current_user=:role AND NOT rolsuper AND NOT rolbypassrls FROM pg_roles WHERE rolname=current_user"
                        ),
                        {"role": role},
                    )
                ).scalar_one()
        yield f
    finally:
        active_policy.cache_clear()
        if writer is not engine:
            await writer.dispose()
        await engine.dispose()


async def test_preview_follow_and_replay(flow):
    f = flow
    old = await f.create(alert_ids=[f.moving])
    active = await f.create(incident_ids=[f.target])
    queued = await f.submit()
    p, cmd = await f.plan()
    assert (await f.plan())[0] == p
    assert p["source"]["after_count"] == 0 and p["target"]["after_risk"] == "high"
    assert [c["case_id"] for c in p["cases"] if c["action"] == "add"] == [str(active)]
    legacy = await f.service.history(f.tenant, f.moving)
    assert len(legacy["items"]) == 1 and legacy["items"][0]["reasons"] == [
        "历史依据未记录"
    ]
    receipt, duplicate = await asyncio.gather(f.review(cmd), f.review(cmd))
    assert duplicate == receipt and receipt["receiving_case_id"] == str(active)
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await f.review({**cmd, "basis": "不同依据"})
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        assert (await store.task(queued, lock=False))["state"] == "skipped"
        assert f.moving in await store.members(old)
        assert f.moving in await store.members(active)
        assert (await store.subject("incident", f.target))["severity"] == "high"
    with pytest.raises(StoreError, match="subject_scope_empty"):
        await f.submit()
    latest = await f.service.history(f.tenant, f.moving, limit=1)
    prior = await f.service.history(f.tenant, f.moving, cursor=latest["next_cursor"])
    assert prior["items"][0]["unlinked_at"] == latest["items"][0]["linked_at"]
    assert latest["items"][0]["receipt"] == receipt
    await f.review((await f.plan(target_incident_id=f.old))[1])
    again, move = await f.plan()
    assert [c["action"] for c in again["cases"] if c["receiver"]] == ["existing"]
    await f.review(move)
    assert len((await f.service.history(f.tenant, f.moving))["items"]) == 4


async def test_split_origin_still_open_and_stale_preview(flow):
    f = flow
    await f.add(f.old, uuid4(), "medium")
    _, stale = await f.plan()
    await f.create(alert_ids=[f.moving])
    with pytest.raises(StoreError, match="membership_preview_changed"):
        await f.review(stale)
    p, split = await f.plan(split=True)
    assert p["source"]["after_risk"] == "medium"
    result = await f.review(split)
    assert result == await f.review(split)
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        task = await store.task(UUID(result["incident_task_id"]), lock=False)
        assert task["intent"] == "initial" and task["kind"] == "incident_diagnosis"
        assert (await store.automatic_status("incident", f.old))[
            "next_check_at"
        ] is not None
        assert (
            await store.db.execute(
                text(
                    "SELECT count(*) FROM socai2.analysis_tasks WHERE tenant_id=:t AND kind='alert_triage'"
                ),
                {"t": f.tenant},
            )
        ).scalar_one() == 0


@pytest.mark.parametrize(
    "outcome", ["waiting", "completed", "failed", "unknown", "preparing"]
)
async def test_empty_stops_retry_and_running_attempt(flow, outcome):
    from app.socai2.analysis_dispatch_store import DispatchRepository

    f = flow
    tid = await f.submit()
    async with f.tasks.transaction(f.tenant) as store:
        attempt = await store.start_attempt(tid)
        if outcome == "waiting":
            await store.finish_attempt(
                attempt["id"],
                outcome="failed",
                error_code="execution_failed",
                retryable=True,
            )
            assert (await store.task(tid))["state"] == "waiting"
    if outcome == "completed":
        from app.socai2.stage_results import (
            INCIDENT_EXECUTOR_VERSION,
            IncidentOutput,
            StageResultService,
        )

        stage = StageResultService(f.tasks.sessions)
        saved = await stage.begin(
            f.tenant,
            "incident_diagnosis",
            f.old,
            uuid4(),
            producer=INCIDENT_EXECUTOR_VERSION,
            limits=None,
        )
        async with f.tasks.transaction(f.tenant) as store:
            fingerprint = await store.one(
                select(m.Artifacts.sha256).where(
                    m.Artifacts.id == saved["input_artifact_id"]
                )
            )
            await store.bind_run(
                attempt["id"], saved["run_id"], input_digest=fingerprint["sha256"]
            )
    p, request = await f.plan()
    assert str(tid) in p["source"]["affected_task_ids"]
    await f.review(request)
    if outcome == "completed":
        result = await stage.finish(
            f.tenant,
            saved["run_id"],
            IncidentOutput(
                summary="范围已变",
                conclusion="待核",
                source_refs=[],
                findings=[],
                open_questions=[],
                limitations=[],
            ),
        )
        assert not result["adopted"] and not await stage.freshness(
            f.tenant, saved["run_id"]
        )
    if outcome == "preparing":
        repo = DispatchRepository(f.tasks, f.tenant)
        assert await repo.begin(await repo.task(tid), attempt_id=attempt["id"]) is None
    async with f.tasks.transaction(f.tenant) as store:
        if outcome not in ("waiting", "preparing"):
            await store.finish_attempt(
                attempt["id"],
                outcome=outcome,
                retryable=outcome == "failed",
                error_code=None if outcome == "completed" else "execution_failed",
            )
        saved = await store.task(tid)
        assert saved["state"] == {"completed": "completed", "preparing": "skipped"}.get(
            outcome, "failed"
        )
        assert saved["next_retry_at"] is None
        status = await store.automatic_status("incident", f.old)
        assert (
            not status["eligible"]
            and status["ineligible_reason"] == "subject_scope_empty"
        )
        row = await store.one(
            select(m.AnalysisSubjectState).where(
                m.AnalysisSubjectState.tenant_id == f.tenant,
                m.AnalysisSubjectState.subject_id == f.old,
            )
        )
        state = next(iter(row.values()))
        assert state.next_check_at is None and state.last_completed_attempt_id is None


async def test_capacity_successor_and_exclusion(flow, monkeypatch):
    from app.socai2.case_allocation_policy import CaseAllocationPolicy

    f = flow
    root = await f.create(incident_ids=[f.target])
    policy = CaseAllocationPolicy.load()
    from dataclasses import replace

    monkeypatch.setattr(
        CaseAllocationPolicy,
        "load",
        staticmethod(lambda: replace(policy, max_alerts=1)),
    )
    p, cmd = await f.plan()
    assert p["cases"][0]["action"] == "successor"
    saved = await f.review(cmd)
    successor = UUID(saved["receiving_case_id"])
    assert successor != root and saved["case_task_id"]
    async with f.service.transaction(f.tenant, readonly=True) as store:
        assert (await store.case(root, lock=False))["receiving_case_id"] == successor
        assert (await store.case(successor, lock=False))["previous_case_id"] == root
        assert await store.members(successor) == {f.moving}
        assert await store.members(root) == {f.other}
    _, back = await f.plan(target_incident_id=f.old)
    await f.review(back)
    async with f.cases.transaction(f.tenant) as store:
        await store.db.execute(
            insert(m.CaseAlertExclusions).values(
                tenant_id=f.tenant,
                case_id=root,
                alert_id=f.moving,
                operation_key=uuid4(),
                excluded_by=f.actor.user_id,
                excluded_at=await store.now(),
            )
        )
    p, again = await f.plan()
    assert [c["action"] for c in p["cases"] if c["receiver"]] == ["excluded"]
    assert (await f.review(again))["receiving_case_id"] is None


@pytest.mark.parametrize("before_begin", [True, False])
async def test_dispatch_freeze_after_last_member_leaves(flow, before_begin):
    from app.socai2.analysis_dispatch_store import DispatchRepository
    from app.socai2.analysis_dispatch_types import PreparationSkipped
    from app.socai2.analysis_dispatcher import AttemptContext
    from app.socai2.analysis_incident_executor import (
        IncidentTaskExecutor,
        IncidentTaskPolicy,
    )
    from app.socai2.stage_results import StageResultService

    f = flow
    repo = DispatchRepository(f.tasks, f.tenant)
    executor = IncidentTaskExecutor(
        StageResultService(f.tasks.sessions),
        f.tasks,
        IncidentTaskPolicy(2, 1),
        gateway_factory=object,
    )
    task = await repo.task(await f.submit())
    attempt = await repo.prepare(task, started_at=await repo.now())
    material = await executor.load(task)
    if not before_begin:
        active = await repo.begin(task, material, attempt_id=attempt["id"])
    _, cmd = await f.plan()
    await f.review(cmd)
    if before_begin:
        assert await repo.begin(task, material, attempt_id=attempt["id"]) is None
    else:
        result = await executor.execute(AttemptContext(repo, task, active), material)
        assert isinstance(result, PreparationSkipped)
    assert (await repo.task(task["id"]))["state"] == "skipped"
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        assert not await store.one(
            select(m.Runs.id).where(m.Runs.tenant_id == f.tenant)
        )
        assert not (await store.automatic_status("incident", f.old))["eligible"]


async def test_http_preview_review_history_and_statistics(flow):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from investigation_http.adapters.identity import BusinessContext
    from investigation_http.dependencies import membership_service
    from investigation_http.external_routes.membership import router

    f = flow
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.business_context = BusinessContext(
        f.tenant, f.actor.user_id, f.actor.name
    )
    app.dependency_overrides[membership_service] = lambda: f.service
    path = f"/api/v1/socai2/alerts/{f.moving}/membership-"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        intent = {"target_incident_id": str(f.target)}
        assert (
            await client.post(path + "preview", json={**intent, "split": True})
        ).status_code == 422
        assert (
            await client.post(path + "preview", json={"target_incident_id": str(f.old)})
        ).status_code == 409
        preview = (
            (await client.post(path + "preview", json=intent)).raise_for_status().json()
        )
        body = {
            **intent,
            "operation_key": str(uuid4()),
            "preview_id": preview["preview_id"],
            "expected": preview["expected"],
            "reason": "归属纠正",
            "basis": "核对材料",
        }
        reply = (
            (await client.post(path + "reviews", json=body)).raise_for_status().json()
        )
        page = (await client.get(path + "history")).raise_for_status().json()
        assert page["items"][0]["receipt"] == reply
        for iid, count in ((f.old, 0), (f.target, 2)):
            view = await f.pages.read(f.tenant, "incidents", iid, "view")
            assert view.model_dump(mode="json")["derived"]["member_count"] == count


async def test_review_rolls_back_after_both_changes(flow, monkeypatch):
    from app.socai2.membership_cases import CasePlan

    async def fail(*args):
        raise RuntimeError("abort_before_receipt")

    f = flow
    await f.submit()
    preview, cmd = await f.plan()
    monkeypatch.setattr(CasePlan, "apply", fail)
    with pytest.raises(RuntimeError, match="abort_before_receipt"):
        await f.review(cmd)
    assert (await f.plan())[0] == preview
    history = await f.service.history(f.tenant, f.moving)
    assert len(history["items"]) == 1 and history["items"][0]["unlinked_at"] is None
