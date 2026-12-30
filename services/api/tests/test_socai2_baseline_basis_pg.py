"""R1b. Actual PG transactions and independent readers, synthetic gateways only."""

from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from app.models import socai2 as m
from app.socai2.baseline_contracts import Question
from app.socai2.baseline_store import RES, A, BaselineStore, C, F, R, StoreError
from app.socai2.case_adoption_contracts import (
    HumanAssessmentRequest,
    ResultAdoptionRequest,
)
from app.socai2.case_contracts import CaseCreate, MemberChange
from app.socai2.case_update_scanner import follow_current
from app.socai2.human_task_contracts import TaskEdit
from app.socai2.human_task_service import HumanTaskService
from app.socai2.response_advice_sources import resolve_source
from app.socai2.stage_results import StageResultService
from app.socai2.subject_management import SubjectManagementService
from app.socai2.subject_management_contracts import FeedbackFields, SelectedSubject
from app.socai2.subject_risk_opinions import read as read_risk
from sqlalchemy import insert, null, select, text, update
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg
from test_socai2_activity_follow_material_pg import _revise
from test_socai2_case_human_assessment_pg import exercise as human_http
from test_socai2_investigation_task_feedback_pg import linked_task

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")]


async def start_flow(resources, *, single=True, outside=False):
    flow = Flow(*resources, "exception")
    flow.clock = await flow.repo.now()
    await flow.add(flow.ports[0])
    aid = next(iter(flow.members))
    if outside:
        await flow.add(flow.ports[1], exception=True)
    initial = await flow.tasks.submit(flow.tenant, kind="incident_diagnosis", subject_id=flow.iid,
                                      intent="initial", source="ingress", operation_key=uuid4())
    flow.first_incident = await flow.execute(initial["task_id"])
    selection = {"alert_ids": [aid]} if single else {"incident_ids": [flow.iid]}
    created = await flow.service.create_case(flow.tenant, CaseCreate(
        operation_key=uuid4(), title=uuid4().hex, **selection), actor=flow.actor)
    flow.cid = created.primary_case_id
    return flow, aid, created.allocations[0].initial_task.task_id


async def rerun(flow, kind, subject):
    request = await flow.tasks.submit(flow.tenant, kind=kind, subject_id=subject,
                                      intent="rerun", source="user", submitted_by=flow.actor.user_id,
                                      operation_key=uuid4())
    return request["task_id"]


async def run_result(flow, run_id):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        result = await store.one(select(RES).where(*store.where(RES, RES.c.case_id == flow.cid,
                                                                RES.c.source_run_id == run_id)))
        assert result and result["validation_state"] == "accepted"
        return result["id"]


async def direct_adopt(flow, result_id):
    async with flow.service.transaction(flow.tenant) as store:
        return (await store.db.execute(text("SELECT socai2.auto_adopt_baseline_result(:t,:r)"),
                                       {"t": flow.tenant, "r": result_id})).scalar_one()


async def assert_old_preview_refused(flow, preview):
    with pytest.raises(StoreError, match="result_adoption_preview_changed"):
        await flow.service.adopt_result(flow.tenant, flow.cid, preview.candidate.id, ResultAdoptionRequest(
            operation_key=uuid4(), expected_review_token=preview.review_token, reason=uuid4().hex,
            acknowledge_pending_work=True), actor=flow.actor)


async def change_diagnosis(flow, mode, aid):
    """Vary only the requested field at the typed stage publication boundary."""
    original = StageResultService.finish

    async def finish(service, tenant, run_id, output, **kwargs):
        if mode == "conclusion":
            output = output.model_copy(update={"conclusion": uuid4().hex})
        elif mode == "question":
            finding = output.findings[0]
            question = Question(id=uuid4().hex, text=uuid4().hex, scope=finding.scope,
                                evidence_requirements=[], state="open", answer=None,
                                evidence_refs=finding.support, limitations=[])
            output = output.model_copy(update={"open_questions": [question]})
        elif mode == "coverage":
            kwargs["validated_members"] = [dict(row, state="not_reviewed") for row in kwargs["validated_members"]]
        elif mode in {"counter", "outside_counter"}:
            findings = []
            for row in output.findings:
                if (aid in row.scope.alert_ids) == (mode == "counter"):
                    assert row.support and not row.counterevidence
                    row = row.model_copy(update={"counterevidence": row.support[:1]})
                findings.append(row)
            assert findings != output.findings
            output = output.model_copy(update={"findings": findings})
        return await original(service, tenant, run_id, output, **kwargs)

    with patch.object(StageResultService, "finish", finish):
        new_run = await flow.execute(await rerun(flow, "incident_diagnosis", flow.iid))
    assert new_run != flow.first_incident
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        d, i = m.IncidentDiagnoses.__table__, m.Incidents.__table__
        current = await store.one(select(d.c.source_run_id).join(i, i.c.latest_diagnosis_id == d.c.id).where(
            *store.where(i, i.c.id == flow.iid), d.c.tenant_id == flow.tenant))
        assert current["source_run_id"] == new_run


async def append_late_query(flow, query):
    # Keep the paired alert run and its original terminal step and artifact intact.
    steps = m.RunSteps.__table__
    async with flow.service.transaction(flow.tenant) as store:
        step = await store.one(select(steps).where(*store.where(steps, steps.c.id == UUID(query["step_id"]))))
        artifact = await store.one(select(F).where(*store.where(F, F.c.id == UUID(query["id"]))))
        assert step and artifact and step["output_artifact_id"] == artifact["id"]
        step_id, artifact_id = uuid4(), uuid4()
        late_step = dict(step, id=step_id, seq=1000, output_artifact_id=artifact_id,
                         name="synthetic_late_receipt", usage=null(), error=null())
        await store.db.execute(insert(steps).values(**late_step))
        await store.db.execute(insert(F).values(**dict(artifact, id=artifact_id, step_id=step_id)))


async def mutate(flow, aid, mode, ctx):
    if mode in {"single", "whole"}:
        await flow.add(flow.ports[1], exception=True)
        if mode == "whole":
            assert len(await follow_current(flow.case, flow.tenant, flow.cid, automatic=True)) == 1
            assert not await follow_current(flow.case, flow.tenant, flow.cid, automatic=True)
    elif mode == "queries":
        await append_late_query(flow, ctx.alerts[str(aid)].queries[0])
    elif mode == "outside":
        other, = set(flow.members) - {aid}
        await _revise(flow.service, flow.tenant, other)
    elif mode in {"version", "conclusion", "counter", "outside_counter", "question", "coverage"}:
        await change_diagnosis(flow, mode, aid)
    elif mode == "task":
        await linked_task(flow, None, uuid4().hex)
    elif mode == "feedback":
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            row = await store.one(select(A.c.row_version).where(*store.where(A, A.c.id == aid)))
        manager = SubjectManagementService(flow.service.sessions)
        await manager.apply(flow.tenant, "alerts", [SelectedSubject(id=aid, expected_row_version=row["row_version"])],
                            FeedbackFields(disposition="false_positive", reason=uuid4().hex),
                            uuid4(), flow.actor, feedback=True)
    elif mode == "resolved":
        async with flow.service.transaction(flow.tenant) as store:
            await store.db.execute(update(C).where(*store.where(C, C.c.id == flow.cid)).values(
                handling_status="resolved", resolved_at=await store.now()))
    elif mode in {"missing_time", "corrected_time"}:
        async with flow.service.transaction(flow.tenant) as store:
            await store.db.execute(update(A).where(*store.where(A, A.c.id == aid)).values(
                event_time=None if mode == "missing_time" else flow.event_time + timedelta(seconds=1),
                event_time_source="unknown" if mode == "missing_time" else "source"))
    else:
        assert mode == "control"


@pytest.mark.parametrize(("mode", "reason"), [
    ("control", None), ("single", None), ("whole", "scope_changed"),
    ("outside", "incident_member_versions_changed"), ("feedback", "member_versions_changed"),
    ("task", "human_feedback_changed"), ("version", "incident_version_changed"),
    ("counter", "incident_evidence_changed"), ("outside_counter", "incident_version_changed"),
    ("question", "incident_question_changed"), ("coverage", "incident_coverage_changed"),
    ("conclusion", "incident_conclusion_changed"), ("missing_time", "member_time_changed"),
    ("corrected_time", "member_time_changed"), ("resolved", "case_reopen_required"),
    ("queries", "paired_alert_queries_changed"),
])
async def test_frozen_baseline_through_publication(monkeypatch, mode, reason):
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, aid, tid = await start_flow(resources, single=mode != "whole",
                                           outside=mode in {"outside", "outside_counter"})
        frozen = []
        original = Gateway.complete

        async def intercept(gateway, wire, timeout):
            if gateway.task["subject_type"] == "case" and not frozen:
                async with flow.read.transaction(flow.tenant, readonly=True) as store:
                    run = await store.one(select(R.c.id).where(*store.where(R, R.c.case_id == flow.cid,
                                                                          R.c.state == "running")))
                    rid = run["id"]
                    context_id, ctx = await store.read_context_record(flow.cid, rid)
                    assert set(ctx.scope.alert_ids) == {aid}
                    basis = ctx.basis["incidents"][str(flow.iid)]
                    assert basis["source_run_id"] == str(flow.first_incident)
                    assert set(basis["selected"]) == set(map(str, flow.members))
                    assert all(owners == [str(aid)] for owners in basis["paths"].values())
                    assert (await store.input_freshness(rid))["state"] == "current"
                    frozen.append((rid, context_id, ctx))
                await mutate(flow, aid, mode, ctx)
            return await original(gateway, wire, timeout)

        with patch.object(Gateway, "complete", intercept):
            run_id = await flow.execute(tid)
        (rid, context_id, ctx), = frozen
        assert run_id == rid
        result_id = await run_result(flow, rid)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            assert await store.read_context_record(flow.cid, rid) == (context_id, ctx)
            assert await store.members(flow.cid) == (set(flow.members) if mode == "whole" else {aid})
            current = await store.input_freshness(rid)
            write = await store.write_freshness(rid)
            if mode == "queries":
                sql = (await store.db.execute(text("SELECT socai2.baseline_input_freshness(:t,:r)"),
                                              {"t": flow.tenant, "r": rid})).scalar_one()
                assert sql == current and current["state"] == "stale" and reason in current["reasons"]
            run = await store.one(select(R).where(*store.where(R, R.c.case_id == flow.cid, R.c.id == rid)))
            application = await read_risk(store, run, "application")
            assert run["state"] == "completed" and application
            receipt = (await store.db.execute(text("""
                SELECT t.after_value#>'{operation_receipt,input_freshness}'
                FROM socai2.activities a JOIN socai2.activity_targets t ON t.tenant_id=a.tenant_id AND t.activity_id=a.id
                WHERE a.tenant_id=:tenant AND t.case_id=:cid AND a.action='baseline_published'
                  AND t.after_value#>>'{operation_receipt,run_id}'=:rid"""),
                {"tenant": flow.tenant, "cid": flow.cid, "rid": str(rid)})).scalar_one()
            assert receipt == current
        page = await flow.read.read_case(flow.tenant, flow.cid)
        preview = await flow.read.preview_result_adoption(flow.tenant, flow.cid, result_id)
        assert preview.input_freshness == current
        assert preview.can_adopt == (reason is None)
        assert (await flow.read.read_result(flow.tenant, flow.cid, result_id))["result"].id == result_id
        direct = await direct_adopt(flow, result_id)
        if reason:
            assert reason in write["reasons"] and write["state"] == "stale"
            assert page["case"].current_assessment_id is None
            assert application["reason_code"] in {"input_changed", "frozen_scope_changed"}
            assert direct["state"] in {"stale_input", "stale_scope", "case_reopen_required"}
            if mode == "whole":
                await check_early_stop(flow, tid, rid, "memory_context_changed")
            elif mode == "queries":
                assert direct["state"] == "stale_input" and direct["input_freshness"] == write
        else:
            assert write == current == {"state": "current", "reasons": []}
            assert direct["state"] == "already_adopted"
            assert page["current_assessment"]["input_freshness"] == current


async def check_early_stop(flow, tid, rid, reason):
    memory = await flow.read.read_investigation_task_memory(flow.tenant, flow.cid, tid, rid)
    assert memory.state == "blocked" and memory.reason == reason and not memory.calls
    replay = await flow.service.run_investigation_task_memory(flow.tenant, flow.cid, tid, rid, actor=flow.actor)
    assert memory == replay == await flow.read.read_investigation_task_memory(flow.tenant, flow.cid, tid, rid)


@pytest.mark.parametrize("kind", ["incident", "outside"])
async def test_interrupted_reference_stays_historical(monkeypatch, kind):
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, aid, tid = await start_flow(resources, outside=True)
        rid = await flow.execute(tid)
        cid, tenant = flow.cid, flow.tenant
        result = await run_result(flow, rid)
        preview = await flow.read.preview_result_adoption(tenant, cid, result)
        assert preview.can_adopt
        async with flow.read.transaction(tenant, readonly=True) as store:
            context = await store.read_context_record(cid, rid)
            source = await resolve_source(store, "case", cid)
            assert source.state == "current" and source.source.run_id == rid
        if kind == "incident":
            table = m.Incidents.__table__
            identity, field = flow.iid, "latest_diagnosis_id"
        else:
            table = A
            identity, = set(flow.members) - {aid}
            field = "latest_material_id"
        async with flow.service.transaction(tenant) as store:
            where = store.where(table, table.c.id == identity)
            original = (await store.db.execute(select(table.c[field]).where(*where))).scalar_one()
            assert original
            await store.db.execute(update(table).where(*where).values({field: None}))
        async with flow.read.transaction(tenant, readonly=True) as store:
            assert (await store.input_freshness(rid))["state"] != "current"
        async with flow.service.transaction(tenant) as store:
            await store.db.execute(update(table).where(*where).values({field: original}))
        await assert_old_preview_refused(flow, preview)
        page = await flow.read.read_case(tenant, cid)
        assert page["case"].current_assessment_id == source.source.assessment_id
        assert page["current_assessment"]["input_freshness"]["state"] == "stale"
        assert not (await flow.read.preview_result_adoption(tenant, cid, result)).can_adopt
        async with flow.read.transaction(tenant, readonly=True) as store:
            assert await store.read_context_record(cid, rid) == context
            assert (await resolve_source(store, "case", cid)).state == "stale"
            historic = await resolve_source(store, "case", cid, assessment_id=source.source.assessment_id)
            assert historic.state == "historical" and historic.source.result_id == result


@pytest.mark.parametrize("excluded", [False, True])
async def test_task_revision_applicability(monkeypatch, excluded):
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, aid, tid = await start_flow(resources, single=False, outside=excluded)
        service = HumanTaskService(flow.service.sessions)
        cid, tenant = flow.cid, flow.tenant
        task = await linked_task(flow, None, uuid4().hex)
        scope = (await flow.read.read_case(tenant, cid))["case"].scope_revision
        if excluded:
            changed = await flow.service.change_members(tenant, cid, MemberChange(
                operation_key=uuid4(), expected_scope_revision=scope, alert_ids=[aid]), actor=flow.actor)
            scope = changed.source.scope_revision
        rid = await flow.execute(tid)
        result = await run_result(flow, rid)
        async with flow.read.transaction(tenant, readonly=True) as store:
            ctx = await store.read_context(cid, rid)
            assert ctx.tasks[str(task.id)].usable_feedback is not excluded
        original = task.current

        async def edit(current, completed):
            request = TaskEdit(operation_key=uuid4(), expected_scope_revision=scope,
                               expected_row_version=current.row_version, title=uuid4().hex,
                               state="completed" if completed else "in_progress",
                               result_text=original.result_text if completed else None,
                               result_scope=original.result_scope if completed else None)
            return (await service.write(tenant, cid, request, actor=flow.actor, task_id=task.id)).task

        task = await edit(task, True)
        preview = await flow.read.preview_result_adoption(tenant, cid, result)
        assert preview.can_adopt
        task = await edit(task, False)
        if not excluded:
            await edit(task, True)
        async with flow.read.transaction(tenant, readonly=True) as store:
            fresh = await store.input_freshness(rid)
            assert fresh["state"] == ("current" if excluded else "stale")
            assert ("human_feedback_changed" in fresh["reasons"]) != excluded
        await assert_old_preview_refused(flow, preview)


async def test_manual_judgment_during_later_case(monkeypatch):
    from test_socai2_activity_flow_pg import _opinion

    confirmed, potential = uuid4().hex, uuid4().hex

    def opinion(refs):
        return {**_opinion(refs), "impact_basis": {"confirmed": [confirmed], "potential": [potential]}}

    monkeypatch.setattr("test_socai2_activity_flow_pg._opinion", opinion)
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, _, tid = await start_flow(resources)
        first = await flow.execute(tid)
        result = await run_result(flow, first)
        cid, tenant = flow.cid, flow.tenant
        submitted = await rerun(flow, "case_investigation", cid)
        original = Gateway.complete
        manual = []

        async def intercept(gateway, wire, timeout):
            if gateway.task["subject_type"] == "case" and not manual:
                preview = await flow.read.preview_result_adoption(tenant, cid, result)
                judgment = await flow.service.create_human_assessment(tenant, cid, HumanAssessmentRequest(
                    operation_key=uuid4(), expected_assessment_id=preview.current_assessment.id,
                    expected_scope_revision=preview.scope_revision, human_verdict="false_positive",
                    conclusion=uuid4().hex, reason=uuid4().hex), actor=flow.actor)
                manual.append(judgment.assessment_id)
                await assert_old_preview_refused(flow, preview)
            return await original(gateway, wire, timeout)

        with patch.object(Gateway, "complete", intercept):
            second = await flow.execute(submitted)
        later = await run_result(flow, second)
        await check_early_stop(flow, submitted, second, "human_assessment_changed")
        assert (await direct_adopt(flow, later))["state"] == "newer_assessment"
        detail = await flow.read.read_case(tenant, cid)
        assert detail["case"].current_assessment_id == manual[0]
        human = detail["risk_impact"]
        assert human.assessment_id == manual[0] and human.result_id is None
        assert not human.confirmed and not human.source_refs and human.previous_conclusion
        async with flow.read.transaction(tenant, readonly=True) as store:
            assert (await store.write_freshness(second))["reasons"] == ["human_assessment_changed"]
            assert (await store.input_freshness(second))["state"] == "current"
            assert (await resolve_source(store, "case", cid)).source.assessment_id == manual[0]
        reviewed = await flow.read.preview_result_adoption(tenant, cid, later)
        assert reviewed.can_adopt and reviewed.current_assessment.id == manual[0]
        chosen = await flow.service.adopt_result(tenant, cid, later, ResultAdoptionRequest(
            operation_key=uuid4(), expected_review_token=reviewed.review_token,
            reason=uuid4().hex, acknowledge_pending_work=True), actor=flow.actor)
        assert chosen.previous_assessment_id == manual[0]
        detail = await flow.read.read_case(tenant, cid)
        assert detail["case"].current_assessment_id == chosen.assessment_id
        risk = detail["risk_impact"]
        assert risk.previous_assessment_id == manual[0] and risk.previous_conclusion
        assert risk.result_id == later and risk.source_run_id == second
        assert risk.limitations and risk.source_refs and risk.reason
        assert risk.confirmed == [confirmed] and risk.potential == [potential]
        assert not risk.residual_risks
        assert detail["case"].priority_value is not None


async def test_existing_human_http_contract(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, _, tenant, actor):
        recorded = []
        await human_http(writer, tenant, actor, lambda key, *_: recorded.append(key))
        assert "adoption_gates" in recorded and "explicit_adoption_and_late_replay" in recorded


async def test_unbound_manifest_does_not_authorize_a_current_result(monkeypatch):
    """Build an original pre-binding manifest. No already saved artifact is changed."""
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, _, tid = await start_flow(resources)
        save = BaselineStore.save_input_artifact

        async def legacy(store, case_id, run_id, identity, payload, **options):
            if options["kind"] == "input_snapshot" and payload.get("run_kind") == "baseline":
                payload = {key: value for key, value in payload.items() if key != "basis_binding"}
            await save(store, case_id, run_id, identity, payload, **options)

        with patch.object(BaselineStore, "save_input_artifact", legacy):
            rid = await flow.execute(tid)
        result = await run_result(flow, rid)
        preview = await flow.read.preview_result_adoption(flow.tenant, flow.cid, result)
        assert not preview.can_adopt and preview.input_freshness["state"] == "unverified"
        assert (await direct_adopt(flow, result))["state"] == "stale_input"
        assert (await flow.read.read_result(flow.tenant, flow.cid, result))["result"].id == result
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            assert (await store.read_context(flow.cid, rid)).case_id == flow.cid
            assert (await store.case(flow.cid, lock=False))["current_assessment_id"] is None


async def test_original_and_partial_reference_directories_must_be_complete(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, _, tid = await start_flow(resources, outside=True)
        rid = await flow.execute(tid)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            # Compare transient copies of the real C1, with only an original,
            # a binding or an outside selected member removed from the locator.
            result = await store.one(text("""
                WITH c AS (SELECT socai2.baseline_bound_context(:t,:rid) AS body),
                ref AS (SELECT body->'incidents'->CAST(:iid AS text) AS i,
                               body#>'{basis,incidents}'->CAST(:iid AS text) AS b FROM c)
                SELECT socai2.baseline_incident_issue(:t,:iid,i,b) AS intact,
                   socai2.baseline_incident_issue(:t,:iid,i#-'{analysis_material,originals,0}',b) AS missing,
                   socai2.baseline_incident_issue(:t,:iid,i,b-'paths') AS unbound,
                   socai2.baseline_incident_issue(:t,:iid,i,b#-ARRAY['selected',CAST(:aid AS text)]) AS incomplete
                FROM ref""").bindparams(t=flow.tenant, iid=flow.iid, rid=rid, aid=str(list(flow.members)[-1])))
            assert result["intact"] is None
            for key in ("missing", "unbound", "incomplete"):
                assert result[key] == "incident_source_unverified"
