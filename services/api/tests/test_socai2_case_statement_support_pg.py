"""Isolated PostgreSQL. Use native tasks and immutable C6 spans, without any model service."""

import json
from collections import defaultdict
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
import test_socai2_activity_flow_pg as activity
import test_socai2_c6_core_completion_pg as supplement
import test_socai2_case_group_execution_pg as grouped
from app.socai2 import baseline_context as c1
from app.socai2 import case_previous_analysis
from app.socai2.baseline_store import F, digest
from app.socai2.case_adoption_contracts import ResultAdoptionRequest
from app.socai2.case_followup_input import final_statement_guide
from sqlalchemy import select


@pytest.mark.skipif(not activity.PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize("mode", ["mixed", "label_only", "supplement", "group_mixed", "group_label_only"])
async def test_signed_final_and_adoption(monkeypatch, mode):
    original = activity._case_answer
    sent, conclusions = [], []
    group = mode.startswith("group_")
    refused = mode.endswith("label_only")

    def answer(prepared, context):
        reply = original(prepared, context)
        if "conclusion" not in reply:
            return reply
        boundary = prepared["case_boundary"]
        assert boundary[c1.STATEMENT_SUPPORT_KEY] == context.case_statement_support_version == c1.STATEMENT_SUPPORT_VERSION
        assert prepared["body"]["messages"][0]["content"].count(final_statement_guide(boundary)) == 1
        label = next(sid for sid, row in prepared["source_map"].items() if row["ref"]["role"] == "source_label")
        statement = reply["conclusion"]["statements"][0]
        refs = statement["support_ids"] if not refused else []
        statement.update(state="supported", support_ids=[label, *refs])
        sent.append(digest(statement))
        conclusions.append(deepcopy(reply["conclusion"]))
        return reply

    class FiveMemberGateway(grouped.GroupGateway):
        # The 40-member fixture selects a single member. Here a whole-case mock answer
        # with five observations and one label already fits the per-sentence limit.
        async def complete(self, wire, timeout):
            previous = len(conclusions)
            response = await super().complete(wire, timeout)
            if len(conclusions) > previous:
                message = response["choices"][0]["message"]
                message["content"] = json.dumps({**json.loads(message["content"]), "conclusion": conclusions[-1]})
            return response

    async def check(writer, reader, tenant, actor, *, scenario):
        flow = activity.Flow(writer, reader, tenant, actor, scenario)
        flow.clock, flow.mode = await flow.repo.now(), "complete"
        flow.ordinary, flow.metered, flow.oversize = {}, defaultdict(int), {"C6"} if group else set()
        for offset in range(5):
            await flow.add(flow.ports[0] + offset, exception=offset == 0)
        job = await flow.tasks.submit(tenant, kind="incident_diagnosis", subject_id=flow.iid,
            intent="initial", source="ingress", operation_key=uuid4())
        await flow.execute(job["task_id"])
        case = await flow.service.create_case(tenant, activity.CaseCreate(operation_key=uuid4(),
            title="连接结果核查", incident_ids=[flow.iid]), actor=actor)
        cid = case.primary_case_id
        flow.cid = cid
        _, _, _, result = await flow.dispatch(case.allocations[0].initial_task.task_id)
        rid = result["latest_run_id"]
        async with flow.read.transaction(tenant, readonly=True) as store:
            rows = (await store.db.execute(select(F).where(*store.where(F, F.c.case_id == cid,
                F.c.run_id == rid)))).mappings().all()
            current = (await store.case(cid, lock=False))["current_assessment_id"]
        sources = case_previous_analysis.Sources(rows, tenant, cid, rid)
        _, report = next(iter(sources.bodies(lambda b: b.get("type") == "delivery_report")))
        receipt = sources.receipt(report["stage_delivery"]["artifact_id"])
        if group:
            assert report["case_group_result"]["state"] == ("synthesis_incomplete" if refused else "accepted")
        if not (group and refused):
            assert any(u["path"].endswith("analysis.members[0]") for u in receipt["retained_units"])
        assert len(sent) == (2 if mode == "supplement" else 1)
        result_id = UUID(report["result_id"])
        saved = (await flow.read.read_result(tenant, cid, result_id))["result"]
        preview = await flow.read.preview_result_adoption(tenant, cid, result_id)
        before = flow.calls["case"]
        if group and refused:
            _, rejected = next(iter(sources.bodies(lambda b: b.get("payload", {}).get("case_group_invalid"))))
            assert rejected["payload"]["case_group_invalid"]["invalid_units"] == [
                {"path": "$.conclusion", "reason_code": "c6_statement_needs_support"}]
            assert not receipt["use"]["adoption_eligible"] and not preview.can_adopt
            assert saved.validation_state != "accepted" and current is None
            return
        if refused:
            assert receipt["invalid_units"] == [{"path": "$.conclusion", "reason_code": "c6_statement_needs_support"}]
            assert not receipt["use"]["adoption_eligible"] and not preview.can_adopt
            assert saved.conclusion is None and saved.validation_state == "rejected" and current is None
            return
        row, = [u for u in receipt["retained_units"] if u["path"].endswith(".conclusion")]
        assert digest(row["value"]["statements"][0]) == sent[-1]
        assert current and receipt["use"]["adoption_eligible"] and preview.can_adopt
        assert saved.conclusion == row["value"]["statements"][0]["text"]
        assert saved.validation_state == "accepted"
        result = await flow.service.adopt_result(tenant, cid, result_id,
            ResultAdoptionRequest(operation_key=uuid4(), expected_review_token=preview.review_token,
                                  reason="核对本轮已签依据。", acknowledge_pending_work=True), actor=actor)
        assert result.result_id == result_id and flow.calls["case"] == before

    monkeypatch.setattr(activity, "_case_answer", answer)
    if group:
        monkeypatch.setattr(activity, "Gateway", FiveMemberGateway)
    elif mode == "supplement":
        monkeypatch.setattr(activity, "Gateway", supplement.Gateway)
    monkeypatch.setattr(activity, "run_checks", check)
    await activity.test_activity_flow("deadline", monkeypatch)
