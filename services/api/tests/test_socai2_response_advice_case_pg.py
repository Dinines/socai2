"""Adoption through native Case writes, with an explicit isolated database only."""

import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import test_socai2_response_advice_tasks_pg as pg
from response_advice_pg_sources import _add
from sqlalchemy import select, text, update
from test_socai2_response_advice_alert_pg import AdviceGateway, new_alert

from app.models.tenant import User
from app.socai2.baseline_context import reference
from app.socai2.baseline_contracts import (
    FULL_EXECUTOR_VERSION,
    Actor,
    Publication,
    Start,
)
from app.socai2.baseline_store import CA, A, C, StoreError
from app.socai2.case_adoption_contracts import (
    HumanAssessmentRequest,
    ResultAdoptionRequest,
)
from app.socai2.case_contracts import PrepareBaseline
from app.socai2.case_service import CaseService
from app.socai2.enums import Origin, Validation
from app.socai2.response_advice_runtime import configure_advice, configure_case_writer
from app.socai2.response_advice_tasks import ResponseAdviceService, enqueue_advice
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_results import StageResultService
from investigation_http.adapters import services

database = pg.database
pytestmark = pg.pytestmark


def policy(directory):
    profile = directory / "worker.toml"
    template = pg.ROOT / "deploy/local-investigation/response-advice.example.toml"
    profile.write_text(
        template.read_text()
        .replace("enabled = false", "enabled = true", 1)
        .replace("case_enabled = false", "case_enabled = true")
    )
    return profile


def runtime(writer, directory, gateway=None):
    case = CaseService(writer)
    executors = {
        "alert_triage": SimpleNamespace(service=StageResultService(writer)),
        "case_investigation": SimpleNamespace(service=case),
    }
    worker = configure_advice(
        executors,
        policy(directory),
        gateway_factory=(lambda: gateway) if gateway else None,
    )
    return case, worker


async def prepare(owner, tenant, *, executor=None, alert_id=None):
    # Only the fresh test database lacks the existing Case publication privileges.
    async with owner.begin() as db:
        role = db.get_bind().dialect.identifier_preparer.quote_identifier(
            json.loads(Path(pg.PROFILE).read_text())["writer"]
        )
        for grants in (
            "UPDATE ON socai2.cases, socai2.runs, socai2.run_members",
            (
                "INSERT ON socai2.results, socai2.result_members, socai2.case_assessments, "
                "socai2.case_assessment_sources, socai2.case_assessment_members"
            ),
            "SELECT, INSERT ON socai2.activities, socai2.activity_targets",
            "EXECUTE ON FUNCTION socai2.auto_adopt_baseline_result(uuid,uuid)",
        ):
            await db.execute(text(f"GRANT {grants} TO {role}"))
    service = CaseService(owner)
    aid = alert_id or await new_alert(owner, tenant)
    actor = Actor(user_id=uuid4(), name="Analyst")
    cid = uuid4()
    async with service.transaction(tenant) as store:
        await _add(
            store,
            User.__table__,
            id=actor.user_id,
            email=f"{actor.user_id}@example.invalid",
            username=actor.name,
            hashed_password="!",
            is_active=False,
        )
        await _add(
            store,
            C,
            id=cid,
            continuation_root_case_id=cid,
            receiving_case_id=cid,
            source_namespace="lyc_advice",
            title="非工作时间远程访问核查",
            scope_revision=1,
            created_by=actor.user_id,
        )
        await _add(
            store,
            CA,
            id=uuid4(),
            case_id=cid,
            alert_id=aid,
            membership_source="manual",
            source_operation_id=uuid4(),
        )
        mid = (
            await store.one(
                select(A.c.latest_material_id).where(*store.where(A, A.c.id == aid))
            )
        )["latest_material_id"]
        limits = active_policy().case.limits(await store.now(), FULL_EXECUTOR_VERSION)

    prepared = await service.prepare_baseline(
        tenant,
        cid,
        PrepareBaseline(operation_key=uuid4(), expected_scope_revision=1),
        actor=actor,
    )

    async def idle(claim):
        assert claim.newly_claimed

    rid = prepared.pending_run_id
    await service.start(
        tenant,
        cid,
        rid,
        Start(operation_key=uuid4(), expected_scope_revision=1),
        actor=actor,
        executor=executor or idle,
        executor_version=FULL_EXECUTOR_VERSION,
        limits=limits,
    )
    report = Publication(
        operation_key=uuid4(),
        terminal_state="completed",
        stop_reason="completed",
        title="非工作时间远程登录待确认",
        conclusion="非工作时间发生了一次成功的远程登录。尚未确认该次登录有无授权，需向账号负责人核实并比对维护变更记录。",
        conclusion_state="uncertain",
        conclusion_origin="model",
        validation_state="accepted",
        business_verdict="needs_review",
        closing_note="受控调查判断，用于验证采用和后续建议。",
        findings=[],
        questions=[],
        recommendations=[],
        change_kind="initial",
        change_summary=None,
        case_impact={
            "summary": None,
            "supported_changes": [],
            "cannot_generalize": [],
            "next_steps": [],
            "affected_scope": {
                "kind": "whole_case",
                "alert_ids": [aid],
                "object_keys": [],
                "window_start": None,
                "window_end": None,
                "limitations": [],
            },
        },
        delivery_state="complete",
        members=[
            {
                "alert_id": aid,
                "read_state": "read",
                "assessment_state": "analyzed",
                "conclusion_covered": True,
                "assessment": "远程登录成功，授权待确认。",
                "limitations": "缺少维护记录。",
                "evidence_refs": [reference("alert_material", mid, "observation")],
            }
        ],
    )
    return cid, rid, actor, report


async def test_only_newly_adopted_case_enqueues(database, tmp_path):
    tenant, owner, writer, reader = database
    case, _ = runtime(writer, tmp_path)
    cid, rid, _, report = await prepare(owner, tenant)
    read = ResponseAdviceService(reader)
    assert (await read.read(tenant, "case", cid)).source_state == "missing"
    out = await case.publish(tenant, cid, rid, report)
    assert out["adoption"]["state"] == "adopted"
    current = await read.read(tenant, "case", cid)
    assert current.state == "queued" and current.source.assessment_id == UUID(
        out["adoption"]["assessment_id"]
    )
    assert current.source.run_id == rid and current.source.result_id == UUID(
        out["result_id"]
    )
    assert out == await case.publish(tenant, cid, rid, report)
    assert current == await read.read(tenant, "case", cid)


async def test_advice_follows_adopted_version(database, tmp_path, monkeypatch):
    tenant, owner, writer, reader = database
    gateway = AdviceGateway()
    _, worker = runtime(writer, tmp_path, gateway)
    monkeypatch.setattr(
        services.settings,
        "SOCAI2_RESPONSE_ADVICE_POLICY_FILE",
        str(tmp_path / "worker.toml"),
    )
    monkeypatch.setattr(services, "case_sessions", lambda method: owner)
    case = services.cases("POST")
    cid, rid, actor, report = await prepare(owner, tenant)
    await case.publish(tenant, cid, rid, report)
    read = ResponseAdviceService(reader)
    first = await read.read(tenant, "case", cid)
    assert first.task_id and not gateway.calls
    from app.socai2.response_advice_sources import resolve_source

    async with worker.transaction(tenant, readonly=True) as store:
        projection = await worker.projectors["case"](
            store, await resolve_source(store, "case", cid)
        )
        assert projection.context.source == first.source
        assert "该告警" in str(projection.evidence) and "M1" not in str(
            projection.evidence
        )
    assert await worker.run_one(tenant) == first.task_id
    first = await read.read(tenant, "case", cid)
    assert first.state == "completed", first.error_code
    plan = await worker.read_operations(tenant, "case", cid, first.task_id)
    assert plan.operations[0].operation_id == first.advice.items[0].id
    request = HumanAssessmentRequest(
        operation_key=uuid4(),
        expected_assessment_id=first.source.assessment_id,
        expected_scope_revision=1,
        human_verdict="benign",
        conclusion="维护已获授权。",
        reason="已核实当班维护计划。",
    )
    human = await case.create_human_assessment(tenant, cid, request, actor=actor)
    assert human == await case.create_human_assessment(
        tenant, cid, request, actor=actor
    )
    current = await read.read(tenant, "case", cid)
    assert current.source.assessment_id == human.assessment_id
    assert current.source.run_id is None and current.source.result_id is None
    assert (
        current.state == "queued"
        and current.advice is None
        and current.task_id != first.task_id
    )
    with pytest.raises(StoreError, match="advice_source_not_found"):
        await worker.read_operations(tenant, "case", cid, first.task_id)
    assert await worker.run_one(tenant) == current.task_id
    latest = await read.read(tenant, "case", cid)
    assert latest.state == "completed"
    assert request.conclusion in str(
        gateway.calls[-1]
    ) and report.conclusion not in str(gateway.calls[-1])
    assert (
        await worker.read_operations(tenant, "case", cid, latest.task_id)
    ).operations[0].action_type == "verify_activity"
    params = {
        "assessment_id": first.source.assessment_id,
        "run_id": rid,
        "result_id": first.source.result_id,
    }
    history = await pg.http_read(monkeypatch, reader, tenant, first.source, params)
    assert history.status_code == 200 and history.json()["source_state"] == "historical"
    assert history.json()["advice"] == first.advice.model_dump(mode="json")
    params["assessment_id"] = human.assessment_id
    assert (
        await pg.http_read(monkeypatch, reader, tenant, first.source, params)
    ).status_code == 404
    result = first.source.result_id
    preview = await case.preview_result_adoption(tenant, cid, result)
    adoption = ResultAdoptionRequest(
        operation_key=uuid4(),
        expected_review_token=preview.review_token,
        reason="补充资料不足，恢复待核判断。",
        acknowledge_pending_work=True,
    )
    restored = await case.adopt_result(tenant, cid, result, adoption, actor=actor)
    assert restored == await case.adopt_result(
        tenant, cid, result, adoption, actor=actor
    )
    last = await read.read(tenant, "case", cid)
    assert (
        last.source.assessment_id == restored.assessment_id
        and last.source.result_id == result
    )
    assert last.task_id not in (None, first.task_id, current.task_id)
    assert await worker.run_one(tenant) == last.task_id
    assert (await read.read(tenant, "case", cid)).state == "completed"
    assert await worker.run_one(tenant) is None and len(gateway.calls) == 3
    async with case.transaction(tenant) as store:
        await store.db.execute(
            update(C).where(*store.where(C, C.c.id == cid)).values(scope_revision=2)
        )
    assert (await read.read(tenant, "case", cid)).source_state == "stale"
    with pytest.raises(StoreError, match="advice_source_not_current"):
        await worker.read_operations(tenant, "case", cid, last.task_id)


async def test_c6_registers_after_delivery_receipt(database, tmp_path, monkeypatch):
    from collections import Counter

    import test_socai2_activity_flow_pg as activity
    from test_socai2_baseline_evidence import SyntheticLake

    from app.socai2.baseline_executor import BaselineExecutor

    tenant, owner, writer, reader = database
    case = CaseService(owner)
    configure_case_writer(case, policy(tmp_path))
    monkeypatch.setattr("app.socai2.baseline_enrichment.sources.CONNECTED", frozenset())
    read = ResponseAdviceService(reader)

    answer = activity._case_answer

    def initial_answer(prepared, context):
        # Manual first-round starts have no dispatcher comparison snapshot.
        if "comparison_context" not in context.update_context:
            context = context.model_copy(
                update={
                    "update_context": {
                        **context.update_context,
                        "comparison_context": {
                            "state": "initial",
                            "comparison_result_id": None,
                        },
                    }
                }
            )
        return answer(prepared, context)

    monkeypatch.setattr(activity, "_case_answer", initial_answer)

    async def before_final(claim):
        assert (await read.read(tenant, "case", claim.case_id)).task_id is None

    async def execute(claim):
        flow = SimpleNamespace(tenant=tenant, read=case, calls=Counter())
        gateway = activity.Gateway(
            flow, {"subject_type": "case", "subject_id": claim.case_id}
        )
        executor = BaselineExecutor(
            case,
            tenant,
            gateway=gateway,
            lake=SyntheticLake(),
            before_finalize=before_final,
        )
        receipt = await executor.execute(claim)
        assert receipt["outcome"]["adoption"]["state"] == "adopted"
        assert (
            await case.finalize(tenant, claim.case_id, claim.run_id, gateway=gateway)
            == receipt
        )

    alert_id = await new_alert(owner, tenant, observed_ms=1_797_900_123_000)
    cid, rid, _, _ = await prepare(owner, tenant, executor=execute, alert_id=alert_id)
    from app.socai2.baseline_store import RES, F
    view = await case.read_attack_chain(tenant, cid)
    assert view.state == "current" and view.chain.revision == 1
    async with case.transaction(tenant, readonly=True) as store:
        result = await store.one(select(RES).where(*store.where(RES, RES.c.id == view.chain.result_id)))
        report = await store.one(select(F).where(*store.where(F, F.c.id == result["report_artifact_id"])))
        original = report["content_json"]["attack_chain"]
        assert original["version_id"] == str(view.chain.version_id)
        assert original["result_id"] == str(view.chain.result_id)
        assert original["evidence_key"] == view.chain.evidence_key
        (material,) = [
            (i, a) for i, a in enumerate(view.chain.process.activities, 1)
            if any(e.alert_id == alert_id for e in a.evidence)
        ]
        index, activity_row = material
        assert activity_row.at and activity_row.kind != "signal"
        snapshot = next(h for h in original["highlights"] if h["item_id"] == activity_row.id)
        assert snapshot["ordinal"] == index
        assert snapshot["at"] == activity_row.at.isoformat()
        assert snapshot["sources"] == ["alert_material"]
        md = await store.one(select(F).where(*store.where(
            F, F.c.run_id == rid, F.c.kind == "report_markdown"
        )))
        fragment = md["content_text"].split("## 攻击链路")[1].split("## 成员覆盖")[0]
        assert str(view.chain.version_id) in fragment
        assert snapshot["at"] in fragment and "告警材料" in fragment
        assert "无法确认攻击入口、传播路径和影响范围" in fragment
        assert any(ref["id"] == original["version_id"] for ref in report["source_refs"])
    queued = await read.read(tenant, "case", cid)
    assert queued.state == "queued" and queued.source.run_id == rid
    _, worker = runtime(writer, tmp_path, AdviceGateway())
    assert await worker.run_one(tenant) == queued.task_id
    assert (await read.read(tenant, "case", cid)).state == "completed"
    assert await worker.run_one(tenant) is None


async def test_rollback_and_failed_registration_are_isolated(
    database, tmp_path, monkeypatch
):
    tenant, owner, writer, reader = database
    case, worker = runtime(writer, tmp_path)
    cid, rid, _, report = await prepare(owner, tenant)
    read = ResponseAdviceService(reader)
    with pytest.raises(RuntimeError, match="abort publication"):
        async with case.transaction(tenant) as store:
            await store.publish(cid, rid, report, on_adopted=case.on_case_adopted)
            assert (await read.read(tenant, "case", cid)).source_state == "missing"
            raise RuntimeError("abort publication")
    assert (await read.read(tenant, "case", cid)).source_state == "missing"

    async def fail_after_insert(store, source):
        await enqueue_advice(store, source)
        raise RuntimeError("registration failed")

    monkeypatch.setattr(
        "app.socai2.response_advice_runtime.enqueue_advice", fail_after_insert
    )
    receipt = await case.publish(tenant, cid, rid, report)
    adopted = await read.read(tenant, "case", cid)
    assert str(adopted.source.assessment_id) == receipt["adoption"]["assessment_id"]
    assert adopted.task_id is None and await worker.run_one(tenant) is None


async def test_no_advice_for_unadopted_or_disabled_versions(database, tmp_path):
    tenant, owner, writer, reader = database
    case, _ = runtime(writer, tmp_path)
    cid, rid, _, report = await prepare(owner, tenant)
    system = report.model_copy(
        update={
            "business_verdict": None,
            "conclusion_origin": Origin.SYSTEM,
            "validation_state": Validation.SYSTEM_ONLY,
        }
    )
    outcome = await case.publish(tenant, cid, rid, system)
    assert outcome["adoption"]["state"] != "adopted"
    read = ResponseAdviceService(reader)
    assert (await read.read(tenant, "case", cid)).task_id is None
    cid, rid, actor, report = await prepare(owner, tenant)
    disabled = CaseService(owner)
    configure_case_writer(
        disabled, pg.ROOT / "deploy/local-investigation/response-advice.example.toml"
    )
    outcome = await disabled.publish(tenant, cid, rid, report)
    assert outcome["adoption"]["state"] == "adopted"
    assert (await read.read(tenant, "case", cid)).task_id is None
    configure_case_writer(disabled, tmp_path / "missing.toml")
    request = HumanAssessmentRequest(
        operation_key=uuid4(),
        expected_assessment_id=UUID(outcome["adoption"]["assessment_id"]),
        expected_scope_revision=1,
        human_verdict="needs_review",
        conclusion="依据不足。",
        reason="缺少授权。",
    )
    human = await disabled.create_human_assessment(tenant, cid, request, actor=actor)
    current = await read.read(tenant, "case", cid)
    assert (
        current.task_id is None and current.source.assessment_id == human.assessment_id
    )
