"""Read back signed core completion and non-dispatch on a dedicated temporary database."""
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.models.socai2 import Cases, Runs, RunSteps
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor, Limits
from app.socai2.baseline_store import F, digest
from app.socai2.case_opening_goal import CaseCreateWithGoal
from app.socai2.investigation_task_run import task_charges
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_delivery import validate_sources
from jsonschema import Draft202012Validator
from sqlalchemy import URL, insert, select
from sqlalchemy.ext.asyncio import create_async_engine

PG = os.environ.get("SOCAI2_C6_CORE_PG")


class Gateway(activity.Gateway):
    async def measure(self, wire, stage):
        result = await super().measure(wire, stage)
        if self.flow.mode == "capacity" and stage == "C6" and wire["response_format"]["json_schema"]["name"] == "CaseMissingCore":
            result.update(context_fits=False)
        return result

    async def complete(self, wire, timeout):
        response = await super().complete(wire, timeout)
        if self.task["subject_type"] != "case":
            return response
        message = response["choices"][0]["message"]
        answer = json.loads(message["content"])
        if "conclusion" not in answer:
            return response
        analysis = answer["analysis"]
        schema = wire["response_format"]["json_schema"]
        if schema["name"] == "CaseMissingCore":
            if self.flow.mode == "unknown":
                raise TimeoutError
            delta = {"analysis": {k: analysis[k] for k in ("members", "questions")},
                     "business_verdict": answer["business_verdict"], "conclusion": answer["conclusion"]}
            assert Draft202012Validator(schema["schema"]).is_valid(delta)
            if self.flow.mode == "conflict":
                delta["analysis"]["questions"].pop()
            message["content"] = json.dumps(delta)
        else:
            prior = {k: analysis[k] for k in ("conflicts", "domains", "findings", "summary")}
            prior["followups"] = [{"question_id": analysis["questions"][0]["id"], "mode": "human",
                "alert_ids": [r["alert_id"] for r in analysis["members"]],
                "objective": activity.REVIEW, "required_evidence": activity.REVIEW, "object_keys": [],
                "source_ids": [r["evidence_ids"][0] for r in analysis["members"]]}]
            # End within the second list item with a valid, unmodified first item.
            message["content"] = json.dumps({"analysis": prior})[:-3] + ', {"source_ids": ['
            if self.flow.mode == "unreported":
                response.pop("usage")
        return response


async def verify(flow, run_id):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        rows = (await store.db.execute(select(F).where(*store.where(F, F.c.case_id == flow.cid, F.c.run_id == run_id,
            F.c.kind.in_(["model_request", "model_response", "source_snapshot"]))))).mappings().all()
        assert all(digest(r["content_json"]) == r["sha256"] for r in rows)
        records = {str(r["id"]): r["content_json"] for r in rows}
        report, = [r for r in records.values() if r.get("type") == "delivery_report"]
        steps = RunSteps.__table__
        all_calls = (await store.db.execute(select(steps).where(*store.where(steps,
            steps.c.run_id == run_id, steps.c.kind == "model"))
            .order_by(steps.c.seq))).mappings().all()
        calls = [c for c in all_calls if c["stage_code"] == "C6"]
        charges = [*all_calls, *await task_charges(store, flow.cid, run_id)]
        dispatched = flow.mode in {"complete", "conflict", "unknown"}
        assert len(calls) == 1 + dispatched
        record = report["c6_core_completion"]
        assert record["attempt"] == 1 and record["purpose"] == "complete_missing_case_core"
        if flow.mode != "unknown":
            assert record["request_dispatched"] is dispatched
        runs = Runs.__table__
        persisted = await store.one(select(runs).where(*store.where(runs, runs.c.id == run_id)))
        limits = Limits.model_validate(persisted["limits"])
        assert all(c["started_at"] < limits.deadline_at for c in all_calls)
        if flow.mode != "unknown":
            assert all(c["ended_at"] <= limits.deadline_at for c in all_calls)
            assert persisted["ended_at"] <= limits.deadline_at
        assert report["execution"]["model_calls"] == len(charges) <= limits.max_model_calls
        if flow.mode in {"unreported", "unknown"}:
            assert report["execution"]["total_tokens"] is None
        else:
            assert all(c["usage"]["usage_state"] == "reported" for c in charges)
            total = sum(c["usage"]["total_tokens"] for c in charges)
            assert report["execution"]["total_tokens"] == total <= limits.max_tokens
        initial = records[record["initial_receipt_id"]]
        validate_sources(initial, records)
        assert initial["parse"]["truncated"] and initial["execution"]["finish_reason"] == "stop"
        assert len(initial["retained_units"]) == 8 and not initial["use"]["adoption_eligible"]
        assert any(g["path"] == "$.analysis.followups[1]" for g in initial["missing_units"])
        first = records[str(calls[0]["input_artifact_id"])]["payload"]
        if dispatched:
            second = records[str(calls[1]["input_artifact_id"])]["payload"]
            assert first["source_map"] == second["source_map"]
            assert first["body"]["messages"][1:] == second["body"]["messages"][1:-1]
            plan = records[record["plan_artifact_id"]]
            assert plan["missing"] == second["section_completion"]["missing"]
            assert record["response_artifact_id"] == str(calls[1]["output_artifact_id"])
            if flow.mode == "unknown":
                assert calls[-1]["state"] == "unknown" and report["execution"]["total_tokens"] is None
                assert persisted["state"] == "unknown" and persisted["ended_at"] is None
                assert report["result_id"] is None and report["execution"]["adoption_eligible"] is False
            validate_sources(records[record["receipt_id"]], records)
        elif flow.mode == "capacity":
            assert record["reason"] == "model_context_capacity_exceeded" and "plan_artifact_id" in record
        elif flow.mode == "unreported":
            assert record["reason"] == "c6_supplement_unverified_initial_execution" and "plan_artifact_id" not in record
        case = Cases.__table__
        current = await store.one(select(case).where(*store.where(case, case.c.id == flow.cid)))
        assert (current["current_assessment_id"] is not None) == (flow.mode == "complete")
        assert report["execution"]["model_calls"] == flow.calls["case"] == 3 + dispatched
        assert report["result"]["delivery_state"] == "partial" and report["delivery"] is None
        if flow.mode == "complete":
            assert record["state"] == "accepted" and report["result"]["validation_state"] == "accepted"
            combined = records[record["receipt_id"]]
            assert report["citation_review"]["stage_delivery_artifact_id"] == record["receipt_id"]
            for call in calls:
                payload = records[str(call["output_artifact_id"])]["payload"]
                assert payload["citation_review"]["derived_sha256"] == digest(payload["derived"])
            assert combined["retained_units"][:8] == initial["retained_units"]
            assert len({u["original_artifact_id"] for u in combined["retained_units"]}) == 2
            assert all(u["path"].startswith("$.supplement.") for u in combined["retained_units"][8:])
            assert combined["use"]["adoption_eligible"] and combined["delivery"]["state"] == "partial"
        elif flow.mode == "unknown":
            assert record["state"] == "unknown" and record["reason"]
            assert report["stage_delivery"]["artifact_id"] == record["initial_receipt_id"]
        else:
            assert report["result"]["validation_state"] == "rejected"
            assert record["state"] == ("rejected" if dispatched else "not_sent") and record["reason"]
            assert report["stage_delivery"]["artifact_id"] == record["initial_receipt_id"]


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="dedicated temporary PG required")
@pytest.mark.parametrize("mode", ["complete", "conflict", "unreported", "capacity", "unknown"])
async def test_native_core_delivery_pg(monkeypatch, mode):
    path = Path(PG).resolve()
    assert path.is_relative_to(activity.PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, name in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(activity.PROFILE / name))
    monkeypatch.setattr(activity, "Gateway", Gateway)
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(insert(Tenant.__table__).values(id=tenant, name=tenant.hex, slug=tenant.hex))
            await conn.execute(insert(User.__table__).values(id=user, tenant_id=tenant, username=actor.name,
                email=f"{user.hex}@example.invalid", hashed_password=uuid4().hex, is_active=False))
        flow = activity.Flow(writer, reader, tenant, actor, "exception")
        flow.clock, flow.mode = await flow.repo.now(), mode
        for offset in range(5):
            await flow.add(flow.ports[0] + offset, exception=offset == 0)
        submitted = await flow.tasks.submit(flow.tenant, kind="incident_diagnosis", subject_id=flow.iid,
            intent="initial", source="ingress", operation_key=uuid4())
        await flow.execute(submitted["task_id"])
        receipt = await flow.service.create_case(flow.tenant, CaseCreateWithGoal(operation_key=uuid4(),
            title="连接结果核查", incident_ids=[flow.iid], opening_goal={"question_key": "member_relationships",
            "proposition": "多条记录对应的活动是否相关？", "next_step": "核对记录的范围与结果。"}), actor=actor)
        flow.cid = receipt.primary_case_id
        _, _, outcome, result = await flow.dispatch(receipt.allocations[0].initial_task.task_id)
        await verify(flow, result["latest_run_id"])
        expected = {"complete": "completed", "unknown": "unknown"}.get(mode, "failed")
        assert outcome.outcome == result["attempts"][0]["outcome"] == expected
        assert result["status"] == ("completed" if mode == "complete" else "failed")
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
