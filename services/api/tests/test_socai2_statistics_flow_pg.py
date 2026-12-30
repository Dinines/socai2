"""Cross-check the six statistics views against one isolated, persisted flow."""

from uuid import uuid4

import pytest
from app.models.socai2 import RunSteps
from app.socai2.case_adoption_contracts import HumanAssessmentRequest
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_service import StatisticsService
from sqlalchemy import select
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_investigation_statistics_readback(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        flow = Flow(writer, reader, tenant, actor, "statistics")
        await flow.baseline()
        cid, rid = flow.cid, flow.initial_run
        ((aid, mid),) = flow.members.items()
        run = await flow.read.read_run(tenant, cid, rid)
        (result_id,) = run["result_ids"]
        result = await flow.read.read_result(tenant, cid, result_id)
        report_id = result["result"].report_artifact_id
        assert report_id
        original = await flow.read.read_artifact(tenant, cid, rid, report_id)
        assert original["content_json"] or original["content_text"]

        async with flow.read.transaction(tenant, readonly=True) as store:
            case = await store.case(cid, lock=False)
        saved = await flow.service.create_human_assessment(
            tenant,
            cid,
            HumanAssessmentRequest(
                operation_key=uuid4(),
                expected_assessment_id=case["current_assessment_id"],
                expected_scope_revision=case["scope_revision"],
                human_verdict="benign",
                conclusion="本轮已完成人工核查。",
                reason="核对本轮调查报告后记录人工判断。",
            ),
            actor=actor,
        )
        history = await flow.read.read_assessment_history(tenant, cid)
        stats = StatisticsService(flow.read.sessions)
        cutoff = await flow.repo.now()
        other_tenant = uuid4()
        for resource in stats.catalog().resources:
            empty = await stats.read(other_tenant, resource, StatisticsQuery(as_of=cutoff))
            assert empty.total == 0 and not empty.items

        async def page(resource, **filters):
            query = StatisticsQuery(as_of=cutoff, limit=200, **filters)
            response = await stats.read(tenant, resource, query)
            assert response.as_of == cutoff and response.next_cursor is None
            return response

        (alert,) = (await page("alerts")).items
        assert alert.refs["alert_id"] == str(aid)
        assert alert.refs["first_material_id"] == str(mid)
        (incident,) = (await page("incidents")).items
        assert incident.refs["alert_id"] == str(aid)
        assert incident.refs["incident_id"] == str(flow.iid)
        assert incident.refs["run_id"] == str(flow.first_incident)
        assert incident.refs["case_id"] == str(cid)

        investigations = await page("investigations")
        assert (
            investigations.summary["cases"].value
            == investigations.summary["runs"].value
            == 1
        )
        steps = {i.refs["step_id"] for i in investigations.items if "step_id" in i.refs}
        assert steps
        for item in investigations.items:
            assert item.refs["case_id"] == str(cid)
            if "run_id" in item.refs:
                assert item.refs["run_id"] == str(rid)
                assert item.refs["result_id"] == str(result_id)
                assert item.refs["report_artifact_id"] == str(report_id)
        models = await page("models")
        assert models.summary["model_calls"].value == sum(flow.calls.values())
        assert {i.refs["run_id"] for i in models.items} == {
            alert.refs["first_run_id"],
            str(flow.first_incident),
            str(rid),
        }
        # Stage and model steps have separate identities within the same run.
        async with flow.read.transaction(tenant, readonly=True) as store:
            table = RunSteps.__table__
            rows = (
                await store.db.execute(
                    select(table.c.id, table.c.kind).where(
                        *store.where(
                            table, table.c.run_id == rid, table.c.started_at <= cutoff
                        )
                    )
                )
            ).all()
        assert steps == {str(row.id) for row in rows if row.kind == "stage"}
        assert {
            i.refs["step_id"] for i in models.items if i.refs["run_id"] == str(rid)
        } == {str(row.id) for row in rows if row.kind == "model"}
        knowledge = await page("knowledge")
        assert knowledge.summary["queries"].value == 0
        human = await page("human", dimension="action")
        action = next(
            g for g in human.groups if g.key == "case_human_assessment_created"
        )
        assert (
            action.metrics["operations"].value == human.summary["feedback"].value == 1
        )
        assert any(
            i.refs.get("assessment_id") == str(saved.assessment_id)
            and i.refs.get("case_id") == str(cid)
            for i in human.items
        )
        assert await flow.read.read_assessment_history(tenant, cid) == history
        assert await flow.read.read_artifact(tenant, cid, rid, report_id) == original
        assert await flow.read.read_investigation_memory(tenant, cid) == flow.original
