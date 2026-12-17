"""Isolated PG wiring, with explicit token count, model and query substitutes."""
import json
import os
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
import test_socai2_activity_flow_pg as activity
from app.models.tenant import Tenant, User
from app.socai2 import analysis_task_store as tasks
from app.socai2 import incident_batch_execution, subject_risk_opinions
from app.socai2 import incident_batch_plan as planner
from app.socai2.analysis_dispatch_config import DispatchPolicy
from app.socai2.analysis_dispatch_runtime import load_profile
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.baseline_context import capture
from app.socai2.baseline_contracts import Actor, Start
from app.socai2.baseline_enrichment import S
from app.socai2.baseline_store import StoreError, digest
from app.socai2.case_incident_receipt import check_index
from app.socai2.case_update_inputs import diagnosis as case_diagnosis
from app.socai2.incident_batch_execution import read_incident_plan
from app.socai2.incident_batch_synthesis import SCOPED_SYNTHESIS
from app.socai2.runtime_policy import (
    DIRECT_SYNTHESIS,
    active_policy,
)
from app.socai2.stage_delivery import VERSION as DELIVERY_VERSION
from app.socai2.stage_delivery import decoded_unit, validate_sources
from app.socai2.stage_reader import StageReader
from app.socai2.stage_results import D, F, I, R
from sqlalchemy import insert, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_activity_follow_material_pg import _revise
from test_socai2_incident_batch_synthesis import answer_for

PG = os.environ.get("SOCAI2_INCIDENT_BATCH_PG")


class BatchGateway(activity.Gateway):
    """Force only the single-call context check to fail. The planner measures every later wire."""
    reject = False
    source_gap = False
    revise = False
    measured = 0
    sent = 0

    async def measure(self, wire, stage):
        measured = await super().measure(wire, stage)
        if stage == "I":
            self.measured += 1
            if self.measured == 1:
                beyond = measured["context_tokens"] + 1
                measured.update(context_fits=False, context_required_tokens=beyond,
                    reserved_input_tokens=beyond - wire["max_tokens"], reserved_total_tokens=beyond)
        return measured

    async def complete(self, wire, timeout):
        if self.task["subject_type"] != "incident":
            return await super().complete(wire, timeout)
        self.sent += 1
        assert timeout > 0
        self.flow.calls["incident"] += 1
        body = answer_for(wire)
        if self.reject and self.sent == 2:
            body["members"] = []
        if self.source_gap and self.sent == 1:
            body["members"][0]["gap"] = "missing_source"
        if self.revise and self.sent == 1:
            await _revise(self.flow.service, self.flow.tenant, next(iter(self.flow.members)))
        return {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps(body, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200}}


class TemplateGateway(BatchGateway):
    async def complete(self, wire, timeout):
        payload = await super().complete(wire, timeout)
        if self.task["subject_type"] != "incident":
            return payload
        message = payload["choices"][0]["message"]
        body = json.loads(message["content"])
        if "diagnosis" in body:
            endpoints = {a for f in body["findings"] for a in f["alert_refs"]}
            slots = {alias: i for i, alias in enumerate(sorted(endpoints), 1)}
            texts, bindings, ordinary = [None] * len(slots), [], {}
            for row in reversed(body["members"]):
                alias = row["alert_ref"]
                key = (row["state"], row["assessment"], tuple(row["limitations"]))
                text = {"s": row["state"], "t": row["assessment"], "l": row["limitations"]}
                if alias in slots:
                    texts[slots[alias]-1] = text
                elif key not in ordinary:
                    texts.append(text)
                    ordinary[key] = len(texts)
                bindings.append({"alert_ref": alias, "t": slots[alias] if alias in slots else ordinary[key],
                                 "r": row["source_ids"] if alias in slots else []})
            body.update(member_texts=texts, members=bindings)
            message["content"] = json.dumps(body, ensure_ascii=False)
        return payload


class DirectFlow(activity.Flow):
    async def add(self, port, *, exception=False):
        return await super().add(port, exception=exception, activity_observation={
            "action": "network_connect", "outcome": "success" if exception else "failure"})


class DirectGateway(BatchGateway):
    split = False

    async def complete(self, wire, timeout):
        payload = await super().complete(wire, timeout)
        if self.task["subject_type"] != "incident":
            return payload
        message = payload["choices"][0]["message"]
        body = json.loads(message["content"])
        if "diagnosis" not in body:
            # One ordinary member has a different unresolved gap from its peers.
            if len(body["members"]) > 1:
                body["members"][0]["gap"] = "identity"
                message["content"] = json.dumps(body, ensure_ascii=False)
        else:
            messages = wire.get("messages") or wire["input"]
            matrix = messages[-1]["content"].splitlines()[4:]
            scopes = {line.split()[0]: line.split()[-1] for line in matrix}
            groups, singles = {}, []
            for row in reversed(body["members"]):
                key = scopes[row["alert_ref"]]
                if key.startswith("G"):
                    groups[key] = {"kind": "group", "group_ref": key, "applies_to": "all",
                                   "assessment": row["assessment"], "limitations": ["缺少业务背景。"]}
                elif key == "U":
                    singles.append({"kind": "retain", "alert_ref": row["alert_ref"],
                                    "assessment": row["assessment"], "limitations": ["缺少身份信息。"]})
                else:
                    singles.append(dict(row, kind="single", reason="required", counterevidence_ids=[],
                                        limitations=["需核对来源和目标。"]))
            body["members"] = [*singles, *groups.values()]
            for item in (*body["findings"], *body["open_questions"]):
                del item["alert_refs"]
            assert body["severity_opinion"]["source_refs"] == body["diagnosis"]["source_ids"]
            body["severity_opinion"]["source_refs"] = "diagnosis"
            if self.split:
                question, = body["open_questions"]
                body["open_questions"] = [dict(question, source_ids=[sid]) for sid in question["source_ids"]]
            message["content"] = json.dumps(body, ensure_ascii=False)
        return payload


class SplitGateway(DirectGateway):
    split = True


class SynthesisTimeoutGateway(DirectGateway):
    async def complete(self, wire, timeout):
        messages = wire.get("messages") or wire["input"]
        if not messages[-1]["content"].startswith("事件范围 "):
            return await super().complete(wire, timeout)
        assert self.sent == 2 and timeout > 0
        self.sent += 1
        self.flow.calls["incident"] += 1
        raise httpx.ReadTimeout("synthesis")


async def dispatch_rerun(flow, gateway_type):
    tenant = flow.tenant
    request = await flow.tasks.submit(tenant, kind="incident_diagnosis", subject_id=flow.iid,
        intent="rerun", source="user", operation_key=uuid4(), submitted_by=flow.actor.user_id)
    task_id = request["task_id"]
    task = await flow.repo.task(task_id)
    assert await flow.repo.eligibility(task_id) == "ready"
    await flow.repo.enqueued(task_id)
    config = load_profile(activity.PROFILE / "analysis-dispatch.example.json")["dispatch"]
    config["receipt_directory"] = str(Path(PG).resolve().parent / "receipts")
    dispatcher = AnalysisDispatcher(flow.repo, None, DispatchPolicy(**config), flow.executors)
    gateway = gateway_type(flow, task)
    task["_claimed_at"] = await flow.repo.now()
    with (
        patch.object(flow.incident, "gateway_factory", lambda: gateway),
        patch.object(activity.baseline_enrichment_sources, "connected", return_value=False),
        patch.object(activity.baseline_enrichment_sources, "query", flow._empty_query),
    ):
        completion = await dispatcher._run(task)
    assert completion.action == "finish" and gateway.sent == 3
    return task_id, completion


async def current_incident(flow, previous):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        incident = await store.one(select(I).where(*store.where(I, I.c.id == flow.iid)))
        assert incident["latest_diagnosis_id"] == previous["id"]
        case = await store.case(flow.cid, lock=False)
        context = await capture(store.db, flow.tenant, flow.cid, Start(operation_key=uuid4(),
            expected_scope_revision=case["scope_revision"]), incident_policy=flow.incident.policy)
        return context.incidents[str(flow.iid)]


async def check_corrupt_review(reader, rid, plan):
    """Change private readback copies only, never the stored artifacts."""
    verify = incident_batch_execution._verify_member_review
    *parts, last = plan["attempts"]
    args = (plan["plan"]["plan"], parts)
    request = last["request"]
    response, original = last["response"], last["original_response_artifact_id"]
    for field in ("support", "path", "value_span"):
        altered = deepcopy(response)
        rows = altered["member_review"]["members"]
        rows[0][field] = next(row[field] for row in rows if row[field] != rows[0][field])
        with pytest.raises(StoreError, match="incident_member_review_invalid"):
            verify(*args, request, altered, original)
    # Even a self-consistent review hash cannot change this run's signed local judgment.
    changed = deepcopy(request)
    review = changed["batch"]["review"]
    assert review["rows"][review["retain_aliases"][0]]["gap"] == "identity"
    review["rows"][review["retain_aliases"][0]]["gap"] = "context"
    review["review_digest"] = digest({k: v for k, v in review.items() if k != "review_digest"})
    with pytest.raises(StoreError, match="incident_member_review_invalid"):
        verify(*args, changed, response, original)

    def mismatched(plan, parts, request, response, original_id):
        return verify(plan, parts, request, altered, original_id)

    with patch.object(incident_batch_execution, "_verify_member_review", mismatched):
        view = await reader.partial_analysis(await reader.run(rid))
    assert not view["available"] and view["content"] is None and view["reason"] == "incident_member_review_invalid"


async def check_direct_split(flow, previous, catalog):
    tenant, reason = flow.tenant, "incident_batch_unresolved_gap_missing"
    task_id, completion = await dispatch_rerun(flow, SplitGateway)
    assert completion.result.outcome == "failed" and completion.result.error_code == reason
    ended = await flow.repo.finish(completion)
    result = await flow.tasks.read_task(tenant, "incident", flow.iid, task_id)
    assert result["status"] == ended["state"] == "failed" and result["reason_code"] == reason
    assert result["retry_count"] == 0 and result["next_retry_at"] is None
    attempt, = result["attempts"]
    rid = attempt["run_id"]
    async with flow.read.transaction(tenant, readonly=True) as store:
        plan = await read_incident_plan(store, flow.iid, rid)
        assert plan["state"] == "failed" and plan["stop_reason"] == reason
        assert plan["delivery"] == "none" and plan["publication"] is None
        assert [s["state"] for s in plan["attempts"]] == ["completed", "completed", "failed"]
        last = plan["attempts"][-1]
        response = last["response"]
        assert not response["validated_members"] and not response["received_analysis"]
        assert response["validation_diagnostics"] == [{"reason_code": reason, "path": "$.findings[0]"}]
        reader = StageReader(store, "incident_diagnosis", flow.iid)
        page = await reader.page()
        assert page.current_pointer_id == previous["id"] and page.current.run.id == flow.first_incident
        entry, = [item for item in page.entries if item.run.id == rid]
        assert entry.run.state == entry.result.state == "failed" and entry.result.diagnosis is None
        assert entry.result.business_verdict is None and not entry.is_current_pointer and not entry.valid_for_current_input
        assert entry.partial_analysis.available and entry.partial_analysis.content == response["member_review"]
        review = entry.partial_analysis.content
        assert review["process_only"] and review["reason_code"] == reason
        failure, = review["failures"]
        relation, = failure["relations"]
        assert len(relation["alert_refs"]) == len(failure["questions"]) == 2
        assert {q["alert_refs"][0] for q in failure["questions"]} == set(relation["alert_refs"])
        assert len(review["members"]) == 5 and len({m["path"] for m in review["members"]}) == 4
        assert [m["alert_ref"] for m in review["members"]] == last["request"]["batch"]["review"]["selected_aliases"]
        inherited = []
        for member in review["members"]:
            assert member["original_artifact_id"] == last["original_response_artifact_id"]
            raw = decoded_unit(response, member["original_content_path"], member["value_span"], member["value_sha256"])
            if raw["kind"] == "retain":
                inherited.append(raw["alert_ref"])
                local = last["request"]["batch"]["review"]["rows"][raw["alert_ref"]]
                assert member["state"] == local["state"] and member["support"][0]["source_id"] == local["support"]
            assert raw["assessment"] == member["assessment"] and raw["limitations"] == member["limitations"]
            support, = member["support"]
            assert support["alert_ids"] == [member["alert_id"]] and not member["counterevidence"]
            assert last["request"]["source_map"][support["source_id"]]["ref"] == support["ref"]
        assert len(inherited) == 1 and inherited == last["request"]["batch"]["review"]["retain_aliases"]
        await check_corrupt_review(reader, rid, plan)
        assert (await store.one(select(D).where(*store.where(D, D.c.id == previous["id"])))) == previous
        candidate = await subject_risk_opinions.read(store, {"id": rid}, "candidate")
        assert candidate["unit"] is None
        application = await subject_risk_opinions.read(store, {"id": rid}, "application")
        assert application["reason_code"] == "opinion_missing_or_invalid" and application["before"] == application["after"]
    same = await current_incident(flow, previous)
    assert same.diagnosis_usable and same.analysis_material["source_run_id"] == str(flow.first_incident)
    assert await flow.read.read_investigation_catalog(tenant, flow.cid, flow.initial_run) == catalog


async def check_direct_timeout(flow, previous, catalog):
    tenant = flow.tenant
    task_id, completion = await dispatch_rerun(flow, SynthesisTimeoutGateway)
    assert completion.result.outcome == "unknown" and completion.result.error_code == "call_timeout"
    ended = await flow.repo.finish(completion)
    result = await flow.tasks.read_task(tenant, "incident", flow.iid, task_id)
    assert result["status"] == ended["state"] == "failed" and result["reason_code"] == "call_timeout"
    assert result["retry_count"] == 0 and result["next_retry_at"] is None and result["ended_at"]
    assert await flow.repo.eligibility(task_id) == "discard"
    attempt, = result["attempts"]
    assert attempt["local_state"] == "ended" and attempt["local_ended_at"]
    assert attempt["outcome"] == "unknown" and attempt["error_code"] == "call_timeout"
    assert not attempt["retryable"] and attempt["error_detail"]["exception_type"] == "ReadTimeout"
    rid = attempt["run_id"]
    assert rid == result["latest_run_id"] and rid != flow.first_incident

    async with flow.read.transaction(tenant, readonly=True) as store:
        state = await store.one(select(tasks.S).where(*store.where(tasks.S,
            tasks.S.c.subject_type == "incident", tasks.S.c.subject_id == flow.iid)))
        assert state["automatic_stop_reason"] == "call_timeout" and state["stopped_task_id"] == task_id
        for run_id in (flow.first_incident, rid):
            row = await store.one(select(tasks.A).where(*store.where(tasks.A, tasks.A.c.run_id == run_id)))
            assert row["input_digest"] == state["stopped_input_digest"] and row["input_digest"]
        run = await store.one(select(R).where(*store.where(R, R.c.id == rid)))
        assert run["state"] == "unknown" and run["ended_at"] is None
        diagnosis = await store.one(select(D).where(*store.where(D, D.c.source_run_id == rid)))
        assert diagnosis["state"] == "unknown" and diagnosis["error"]["code"] == "call_timeout"
        assert diagnosis["diagnosis"] is None and diagnosis["business_verdict"] is None
        assert (await store.one(select(D).where(*store.where(D, D.c.id == previous["id"])))) == previous
        steps = (await store.db.execute(select(S).where(*store.where(S, S.c.run_id == rid,
            S.c.stage_code == "I")).order_by(S.c.seq))).mappings().all()
        assert [step["state"] for step in steps] == ["unknown", "completed", "completed", "unknown"]
        assert steps[0]["ended_at"] is steps[-1]["ended_at"] is None
        view = await read_incident_plan(store, flow.iid, rid)
        assert view["state"] == "unknown" and view["stop_reason"] == "call_timeout"
        assert view["delivery"] == "none" and view["publication"] is None
        assert [s["request"]["batch"]["phase"] for s in view["attempts"]] == ["part", "part", "synthesis"]
        *parts, last = view["attempts"]
        review = last["request"]["batch"]["review"]
        assert review["synthesis_protocol"] == DIRECT_SYNTHESIS
        aliases = []
        for part in parts:
            assert part["original_response_artifact_id"] and part["usage"]["usage_state"] == "reported"
            assert part["response"]["validation_error"] is None
            aliases.extend(member["alert_ref"] for member in part["response"]["checked_part"]["members"])
        assert len(aliases) == len(set(aliases)) == len(flow.members) and set(aliases) == set(review["selected_aliases"])
        assert last["original_response_artifact_id"] is None and last["response"]["raw"] is None
        assert last["response"]["request_dispatched"] is None and last["response"]["validation_error"] == "call_timeout"
        assert last["usage"]["usage_state"] == "unavailable"
        assert all(last["usage"][k] is None for k in ("input_tokens", "output_tokens", "total_tokens", "cost"))
        artifacts = (await store.db.execute(select(F).where(*store.where(F, F.c.run_id == rid,
            F.c.step_id.in_([steps[0]["id"], steps[-1]["id"]]))))).mappings()
        originals = {str(row["id"]): row["content_json"] for row in artifacts}
        receipt = validate_sources(originals[str(steps[0]["output_artifact_id"])], originals)
        assert receipt.execution.call_state == "unknown" and receipt.execution.local_state == "ended"
        assert receipt.execution.request_dispatched is None and not receipt.execution.retry_allowed
        assert receipt.parse.state == "no_response" and receipt.delivery.state == "none"
        assert not receipt.retained_units and not receipt.use.material_paths and not receipt.use.adoption_eligible

    same = await current_incident(flow, previous)
    assert same.diagnosis_usable and same.analysis_material["source_run_id"] == str(flow.first_incident)
    assert case_diagnosis(same) == same.analysis_material["business_view"]
    await _revise(flow.service, tenant, next(iter(flow.members)))
    changed = await current_incident(flow, previous)
    assert not changed.diagnosis_usable and changed.analysis_material is None and case_diagnosis(changed) is None
    assert "incident_terminal_material_unavailable" in changed.limitations
    assert await flow.read.read_investigation_catalog(tenant, flow.cid, flow.initial_run) == catalog


async def check_direct_receipt(flow, tenant, view, catalog):
    async with flow.read.transaction(tenant, readonly=True) as store:
        row = await store.one(select(F).where(*store.where(F, F.c.run_id == flow.first_incident,
            F.c.kind == "source_snapshot", F.c.schema_version == DELIVERY_VERSION)))
        context = await store.one(select(F).where(*store.where(F, F.c.id == catalog.context_artifact_id)))
        candidate = await subject_risk_opinions.read(store, {"id": flow.first_incident}, "candidate")
    receipt = row["content_json"]
    last = view["attempts"][-1]
    request, response = last["request"], last["response"]
    review = request["batch"]["review"]
    assert view["plan"]["plan"]["synthesis_protocol"] == review["synthesis_protocol"] == DIRECT_SYNTHESIS
    analysis = response["received_analysis"]
    index = check_index(receipt, request, analysis, response=response)
    assert response["scope_metrics"]["received_analysis_bytes"] > 0
    assert len(index) == len(analysis["members"]) == len(flow.members) == 5
    assert len(view["attempts"]) == 3 and len(review["checks"]) == 1
    assert view["plan"]["plan"]["synthesis_prompt_version"] == review["synthesis_prompt_version"] == 3
    assert "member_review" not in response
    units = receipt["retained_units"]
    severity, = [u for u in units if u["path"] == "$.severity_opinion"]
    assert severity["value"]["source_refs"] == "diagnosis"
    assert analysis["severity_opinion"]["source_refs"] == analysis["diagnosis"]["source_ids"]
    assert [r["source_id"] for r in candidate["unit"]["resolved_refs"]] == analysis["diagnosis"]["source_ids"]
    members = [u for u in units if u["kind"] == "members"]
    assert len(members) == 4
    inherited, = [u for u in members if u["value"]["kind"] == "retain"]
    assert [inherited["value"]["alert_ref"]] == review["retain_aliases"]
    assert not {"state", "source_ids"}.intersection(inherited["value"])
    assert inherited["resolved_refs"][0]["source_id"] == review["rows"][review["retain_aliases"][0]]["support"]
    group, = [u for u in members if u["value"]["kind"] == "group"]
    assert len(group["declared_scope"]["alert_refs"]) == len(group["resolved_refs"]) == 2
    assert receipt["use"]["material_paths"].count(group["path"]) == 1
    material = context["content_json"]["incidents"][str(flow.iid)]["analysis_material"]
    assert [m["alert_id"] for m in analysis["members"]] == material["input_selection"]["selected_alert_ids"]
    projected = [u for u in material["units"] if u["path"].startswith("$.members[")]
    shared = [u for u in projected if u["path"] == group["path"]]
    assert len(shared) == 2 and shared[0]["value"] == shared[1]["value"]
    assert shared[0]["source_refs"] != shared[1]["source_refs"]
    for member, unit in zip(analysis["members"], projected, strict=True):
        path, refs = index[member["alert_id"]]
        assert unit["path"] == path and unit["scope"]["alert_ids"] == [member["alert_id"]]
        assert unit["value"]["assessment"] == member["assessment"]
        assert unit["source_refs"] == [r["ref"] for r in refs]
        assert all(r["alert_ids"] == [member["alert_id"]] for r in refs)
    for unit in units:
        assert unit["original_artifact_id"] == last["original_response_artifact_id"]
        assert decoded_unit(response, unit["original_content_path"], unit["value_span"],
                            unit["value_sha256"]) == unit["value"]
    finding, = [u for u in units if u["kind"] == "findings"]
    saved, = analysis["findings"]
    for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
        assert saved[key] == finding["value"][key]
    assert set(review["checks"][0]["source_ids"]) <= set(saved["source_ids"])
    for kind in ("findings", "open_questions"):
        raw, = [u for u in units if u["kind"] == kind]
        assert "alert_refs" not in raw["value"]
        item, = [u for u in material["units"] if u["path"] == raw["path"]]
        assert item["scope"]["alert_ids"] == sorted(analysis[kind][0]["alert_ids"])
        assert item["source_refs"] == [r["ref"] for r in raw["resolved_refs"]]


async def check_template_receipt(flow, tenant, view, catalog):
    async with flow.read.transaction(tenant, readonly=True) as store:
        row = await store.one(select(F).where(*store.where(F, F.c.run_id == flow.first_incident,
            F.c.kind == "source_snapshot", F.c.schema_version == DELIVERY_VERSION)))
        context = await store.one(select(F).where(*store.where(F, F.c.id == catalog.context_artifact_id)))
    receipt = row["content_json"]
    last = view["attempts"][-1]
    request, response = last["request"], last["response"]
    review = request["batch"]["review"]
    assert view["plan"]["plan"]["synthesis_protocol"] == review["synthesis_protocol"] == SCOPED_SYNTHESIS
    analysis = response["received_analysis"]
    check_index(receipt, request, analysis, response=response)
    units = receipt["retained_units"]
    texts = [u for u in units if u["kind"] == "member_texts"]
    members = [u for u in units if u["kind"] == "members"]
    material = context["content_json"]["incidents"][str(flow.iid)]["analysis_material"]["units"]
    selected = [u for u in material if u["path"].startswith("$.members[")]
    assert len(texts) == 3 < len(members) == len(flow.members) == len(selected) == 4
    assert len(view["attempts"]) == 3 and len(review["checks"]) == 1
    relation = review["checks"][0]
    endpoints = sorted([relation["left"], relation["right"]])
    assert review["private_slots"] == {a: i for i, a in enumerate(endpoints, 1)}
    assert all(t["path"] not in receipt["use"]["material_paths"] and not t["resolved_refs"] for t in texts)
    assert all(not u["path"].startswith("$.member_texts") for u in material)
    first, second = (m for m in members if not m["value"]["r"])
    assert first["value"]["t"] == second["value"]["t"] == 3
    assert first["resolved_refs"][0]["ref"] != second["resolved_refs"][0]["ref"]
    assert first["resolved_refs"][0]["alert_ids"] != second["resolved_refs"][0]["alert_ids"]
    for unit in [*texts, *members]:
        assert unit["original_artifact_id"] == last["original_response_artifact_id"]
        assert decoded_unit(response, unit["original_content_path"], unit["value_span"],
                            unit["value_sha256"]) == unit["value"]
    for unit, item, c1 in zip(members, analysis["members"], selected, strict=True):
        binding = unit["value"]
        alias = request["batch"]["member_aliases"][item["alert_id"]]
        assert binding["alert_ref"] == alias
        if alias in endpoints:
            assert binding["t"] == review["private_slots"][alias] and binding["r"]
        assert item["assessment"] == texts[binding["t"] - 1]["value"]["t"]
        assert item["source_ids"] == (binding["r"] or [review["rows"][alias]["support"]])
        assert all(request["source_map"][sid]["alert_ids"] == [item["alert_id"]] for sid in item["source_ids"])
        assert c1["path"] == unit["path"] and c1["scope"]["alert_ids"] == [item["alert_id"]]
        assert c1["value"]["assessment"] == item["assessment"]
        assert c1["source_refs"] == [request["source_map"][sid]["ref"] for sid in item["source_ids"]]
    for key in ("findings", "open_questions"):
        unit, = [u for u in units if u["kind"] == key]
        c1, = [u for u in material if u["path"] == unit["path"]]
        assert decoded_unit(response, unit["original_content_path"], unit["value_span"],
                            unit["value_sha256"]) == unit["value"]
        assert sorted(unit["value"]["alert_refs"]) == endpoints
        assert c1["scope"]["alert_ids"] == sorted(analysis[key][0]["alert_ids"])
        assert c1["source_refs"] == [r["ref"] for r in unit["resolved_refs"]]
    assert set(relation["source_ids"]) <= set(analysis["findings"][0]["source_ids"])


async def run_checks(writer, reader, tenant, actor, *, template=False, direct=False):
    flow = (DirectFlow if direct else activity.Flow)(writer, reader, tenant, actor, "deadline")
    flow.clock = await flow.repo.now()
    # baseline adds the last member. V5 has two endpoints, a shared pair and one retained local.
    for port in ([flow.ports[0]] * 4 if direct else (*flow.ports, max(flow.ports) + 1)):
        await flow.add(port)
    gateway = DirectGateway if direct else TemplateGateway if template else BatchGateway
    with patch.object(activity, "Gateway", gateway):
        await flow.baseline()

    service = flow.incident.service
    async with flow.read.transaction(tenant, readonly=True) as store:
        view = await read_incident_plan(store, flow.iid, flow.first_incident)
        first = await store.one(select(I).where(*store.where(I, I.c.id == flow.iid)))
        diagnosis = await store.one(select(D).where(*store.where(D, D.c.id == first["latest_diagnosis_id"])))
    assert diagnosis["source_run_id"] == flow.first_incident
    assert view["state"] == "completed" and view["publication"]["outcome"]["adopted"]
    assert view["publication"]["outcome"]["current_at_commit"] is True
    assert await service.freshness(tenant, flow.first_incident)
    expected = view["plan"]["plan"]["reserve"]["model_calls"]
    assert len(view["attempts"]) == flow.calls["incident"] == expected >= 3
    assert [s["request"]["batch"]["phase"] for s in view["attempts"]] == ["part"] * (expected - 1) + ["synthesis"]
    assert all(s["state"] == "completed" and s["usage"]["usage_state"] == "reported" and
        s["response"]["validation_error"] is None for s in view["attempts"])
    assert all(s["response"]["checked_part"] for s in view["attempts"][:-1])
    assert all(s["original_response_artifact_id"] for s in view["attempts"])
    protocol = view["plan"]["plan"]["part_protocol"]
    assert protocol == "socai2_incident_part_v2"
    for part, step in zip(view["plan"]["plan"]["parts"], view["attempts"][:-1], strict=True):
        checked = step["response"]["checked_part"]
        assert protocol == step["request"]["batch"]["part_protocol"] == checked["part_protocol"]
        assert checked["source_binding"] == view["plan"]["plan"]["source_binding"]
        assert checked["part_no"] == part["part_no"]
        assert checked["members"] == json.loads(step["response"]["raw"]["choices"][0]["message"]["content"])["members"]
        for index, item in enumerate(checked["members"]):
            expected_gap = "identity" if direct and len(checked["members"]) > 1 and index == 0 else "context"
            assert (item["assessment"], item["state"], item["gap"]) == ("unknown", "unresolved", expected_gap)
            owners = step["request"]["source_map"][item["support"]]["alert_ids"]
            assert [part["member_aliases"][aid] for aid in owners] == [item["alert_ref"]]
        for row in part["record_layout"]:
            for position in row:
                assert part["record_indices"][position] >= 0
                for sid in part["record_sources"][position]:
                    ref = step["request"]["source_map"][sid]["ref"]
                    # A whole execution receipt has no field path. The
                    # observations allowed as evidence must resolve to leaves.
                    assert ref["id"]
                    if ref["role"] in {"observation", "human_statement"}:
                        assert ref["source_path"]
    assert view["attempts"][-1]["request"]["batch"]["review"]["checks"]
    covered = diagnosis["diagnosis"]["delivery_assessment"]["member_coverage"]["analyzed_ids"]
    assert set(covered) == {str(k) for k in flow.members}
    catalog = await flow.read.read_investigation_catalog(tenant, flow.cid, flow.initial_run)
    assert catalog.incidents[0].source_run_id == flow.first_incident and catalog.incidents[0].units
    if direct:
        await check_direct_receipt(flow, tenant, view, catalog)
        await check_direct_split(flow, diagnosis, catalog)
        await check_direct_timeout(flow, diagnosis, catalog)
        return
    if template:
        await check_template_receipt(flow, tenant, view, catalog)
        return

    async def second_round(gateway):
        result = await service.execute_incident(tenant, flow.iid, uuid4(), gateway=gateway)
        async with flow.read.transaction(tenant, readonly=True) as store:
            current = await store.one(select(I).where(*store.where(I, I.c.id == flow.iid)))
            assert current["latest_diagnosis_id"] == first["latest_diagnosis_id"]
            return await read_incident_plan(store, flow.iid, result["run_id"])

    gateway = BatchGateway(flow, {"subject_type": "incident"})
    gateway.reject = True
    failed = await second_round(gateway)
    assert failed["state"] == "failed" and failed["publication"] is None
    assert len(failed["attempts"]) == gateway.sent == 2
    assert [row["state"] for row in failed["attempts"]] == ["completed", "failed"]
    assert failed["attempts"][-1]["response"]["validation_error"] == failed["stop_reason"]
    assert all(row["request"]["batch"]["phase"] == "part" for row in failed["attempts"])
    gateway = BatchGateway(flow, {"subject_type": "incident"})
    gateway.source_gap = True
    gap = await second_round(gateway)
    assert gap["state"] == "failed" and gap["publication"] is None
    assert len(gap["attempts"]) == gateway.sent == 1
    first_part = gap["attempts"][0]
    assert first_part["request"]["batch"]["part_protocol"] == protocol
    assert first_part["response"]["checked_part"] is None and first_part["original_response_artifact_id"]
    assert first_part["response"]["validation_error"] == gap["stop_reason"] == "incident_batch_missing_source"
    policy = active_policy()
    constrained = replace(policy, incident_diagnosis=replace(policy.incident_diagnosis, max_model_calls=2))
    gateway = BatchGateway(flow, {"subject_type": "incident"})
    with patch("app.socai2.runtime_policy.active_policy", return_value=constrained):
        refused = await second_round(gateway)
    assert refused["state"] == "failed" and refused["plan"]["mode"] == "not_sent"
    assert not refused["attempts"] and not gateway.sent and refused["publication"] is None
    gateway = BatchGateway(flow, {"subject_type": "incident"})
    gateway.revise = True
    stale = await second_round(gateway)
    assert stale["state"] == "completed" and not stale["publication"]["outcome"]["adopted"]
    assert not stale["publication"]["outcome"]["current_at_commit"]
    assert not await service.freshness(tenant, flow.first_incident)
    previous = await flow.read.read_investigation_catalog(tenant, flow.cid, flow.initial_run)
    assert previous == catalog
    return view["plan"]["plan"]["reserve"]["max_output_bytes"]


@pytest.mark.skipif(not PG, reason="isolated PG profile required")
async def test_incident_batch_publication_and_c1(monkeypatch, tmp_path):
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
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(insert(Tenant.__table__).values(id=tenant, name=tenant.hex, slug=tenant.hex))
            await conn.execute(insert(User.__table__).values(id=user, tenant_id=tenant, username=actor.name,
                email=f"{user.hex}@{tenant.hex}.internal", hashed_password=uuid4().hex, is_active=False))
        ceiling = await run_checks(writer, reader, tenant, actor)
        # Force a fresh small plan through the normal bounded V4 selection path.
        policy = active_policy()
        model = replace(policy.model, output_tokens={**policy.model.output_tokens, "I": ceiling - 1})
        with patch.object(planner, "active_policy", return_value=replace(policy, model=model)):
            await run_checks(writer, reader, tenant, actor, template=True)
        # Enable V5 for the whole isolated path, including input selection and readback.
        direct = tmp_path / "direct.toml"
        direct.write_text((activity.PROFILE / "investigation-policy-case-v1.toml").read_text()
                          + f'\n[incident_synthesis]\nprotocol="{DIRECT_SYNTHESIS}"\n'
                          + 'max_answer_bytes=32768\nmax_projection_bytes=131072\n')
        monkeypatch.setenv("SOCAI2_INVESTIGATION_POLICY", str(direct))
        active_policy.cache_clear()
        await run_checks(writer, reader, tenant, actor, direct=True)
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
