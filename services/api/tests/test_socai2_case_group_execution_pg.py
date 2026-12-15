"""Execute group admission through native Case tasks on a designated disposable PG."""
import json
import os
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import F, digest
from app.socai2.investigation_task_budget import read_decision
from app.socai2.investigation_task_run import read_task
from app.socai2.runtime_policy import active_policy
from sqlalchemy import URL, insert, select
from sqlalchemy.ext.asyncio import create_async_engine

PG = os.environ.get("SOCAI2_CASE_GROUP_PG")


class GroupGateway(activity.Gateway):
    """Controlled capacity stop. Actual requests and replies go through the Run ledger."""

    async def measure(self, wire, stage):
        measured = await super().measure(wire, stage)
        if self.task["subject_type"] == "case":
            # Both a dry run and actual admission must see the same ordinary
            # capacity stop. Do not count either measurement as a model call.
            sha = digest(wire)
            self.flow.metered[stage, sha] += 1
            ordinary = stage in self.flow.oversize and self.flow.ordinary.setdefault(stage, sha) == sha
            too_large = (stage == "C6" and getattr(self.flow, "oversize_synthesis", False)
                         and wire["response_format"]["json_schema"]["name"] != "socai2_part")
            if ordinary or too_large:
                measured.update(context_fits=False, reserved_total_tokens=measured["context_tokens"] + 1)
        return measured

    async def complete(self, wire, timeout):
        if self.task["subject_type"] != "case" or wire["response_format"]["json_schema"]["name"] == "investigation_answers":
            return await super().complete(wire, timeout)
        async with self.flow.read.transaction(self.flow.tenant, readonly=True) as store:
            row = await store.one(select(F).where(*store.where(F, F.c.case_id == self.task["subject_id"],
                F.c.kind == "model_request")).order_by(F.c.captured_at.desc()).limit(1))
            saved = row["content_json"]
            prepared = saved["payload"]
            assert prepared["body"] == wire and digest(saved) == row["sha256"]
            group = prepared.get("case_group")
            if not group:
                return await super().complete(wire, timeout)
            plan = await store.one(select(F).where(*store.where(F, F.c.run_id == row["run_id"],
                F.c.id == UUID(group["plan_artifact_id"]))))
            assert digest(plan["content_json"]) == plan["sha256"]
            assert plan["content_json"]["state"] == "ready"
            assert plan["content_json"]["version"] == group["version"] == "socai2.case-group-plan.v3"
            assert plan["content_json"]["stage"] == group["stage"]
            aliases = plan["content_json"]["members"]
            if group["purpose"] == "local_analysis":
                refs = defaultdict(list)
                for sid, ref in prepared["source_map"].items():
                    if ref["ref"]["type"] == "alert_material" and ref["ref"]["role"] == "observation":
                        refs[aliases[ref["alert_ids"][0]]].append(sid)
                # One late exception and a second, distinct reference. Earlier
                # groups cannot stand in for this member in the final request.
                exception = group["aliases"][-1] if group["index"] == len(plan["content_json"]["parts"]) else None
                body = {"finding": activity.REVIEW, "members": [{"alert_ref": alias,
                    "assessment": "conflict" if alias == exception else "unknown", "state": "unresolved",
                    "evidence_ids": refs[alias][-(2 if alias == exception else 1):],
                    "exception": alias == exception, "gap": "context", "cross_check": "ownership"}
                    for alias in group["aliases"]]}
                if getattr(self.flow, "contradict_source", False):
                    body["members"][0].update(assessment="observed", gap="missing_source")
            else:
                body = activity._case_answer(prepared, await store.read_context(row["case_id"], row["run_id"]))
                if "conclusion" in body:
                    # The shared fixture otherwise puts all 40 references into
                    # one statement, outside the 32-reference response contract.
                    conclusion = body["conclusion"]
                    conclusion["alert_ids"] = conclusion["alert_ids"][:1]
                    statement = conclusion.get("statements", [conclusion])[0]
                    statement["support_ids"] = statement["support_ids"][:1]
                if group["relations"]:
                    body["group_checks"] = [{"id": rel["id"], "source_ids": rel["source_ids"],
                        "counter_ids": rel["counter_ids"], "decision": "unresolved", "gap": "context",
                        "reason": activity.REVIEW} for rel in group["relations"]]
        self.flow.calls["case"] += 1
        return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant",
                "content": json.dumps(body, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200}}


async def verify_groups(flow, case_run, calls, *, mode=None):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        rows = (await store.db.execute(select(F).where(*store.where(F, F.c.case_id == flow.cid,
            F.c.run_id == case_run, F.c.kind.in_(["source_snapshot", "model_response", "model_request"])))
            .order_by(F.c.captured_at))).mappings().all()
        assert all(digest(r["content_json"]) == r["sha256"] for r in rows)
        records = {str(r["id"]): r["content_json"] for r in rows}
        plans = {r["stage"]: r for r in records.values() if r.get("type") == "case_group_plan"}
        reports = [r for r in records.values() if r.get("type") == "delivery_report"]
        assert len(reports) == 1
        report = reports[0]
        assert report["execution"]["model_calls"] == flow.calls["case"] - calls <= 6
        charges = await activity.task_charges(store, flow.cid, case_run)
        assert len(charges) == int(mode in {"single", "single_question", "contradiction"})
        assert plans.keys() == flow.oversize
        decision = await read_decision(store, flow.cid, case_run)
        if mode:
            estimate = decision.final_preflight
            saved = await read_task(store, flow.cid, decision.binding.task_id, case_run)
            assert saved.decision == decision and saved.decision.binding.questions
            if mode == "capacity":
                assert estimate.mode == "blocked" and saved.reason == estimate.reason == "case_group_relation_too_large"
                assert plans["C6"]["single_stop"] == "case_group_synthesis_too_large"
                assert len(plans["C6"]["relation_packets"]) == 1
                assert not plans["C6"]["relation_packets"][0]["measurement"]["context_fits"]
                assert not saved.calls and not saved.candidate_source
                assert plans["C6"]["state"] == "not_sent" and plans["C6"]["reason"] == saved.reason
                assert report["delivery"] is None and report["execution"]["model_calls"] == 1
                return
            assert estimate.mode == ("single" if mode == "single" else "grouped")
            assert estimate.reason is None and sum(estimate.charges) == estimate.reserved_tokens
            assert estimate.calls == (1 if mode == "single" else 3)
            assert decision.final_reservation["model_calls"] == max(2, estimate.calls)
            assert all(flow.metered["C6", sha] >= 2 for sha in estimate.body_sha256)
            if mode == "question":
                # Three C3 calls leave room only for the full grouped C6.
                assert saved.reason == "final_model_call_reserved" and saved.state == "blocked"
                assert not saved.calls and not saved.candidate_source
                assert report["execution"]["model_calls"] == 6
            else:
                assert saved.calls and not decision.reason
                assert report["execution"]["model_calls"] == (3 if mode in {"single", "contradiction"} else 5)
        else:
            assert decision is None or decision.final_preflight is None
            assert flow.metered["C6", flow.ordinary["C6"]] == 1
        for stage, plan in plans.items():
            assert plan["version"] == "socai2.case-group-plan.v3"
            if mode and stage == "C6":
                assert estimate.charges == plan["reserve"]["charges"]
                assert estimate.synthesis_extra_bytes == plan["synthesis"]["extra_bytes"]
                assert estimate.body_sha256 == [
                    p["measurement"]["body_sha256"] for p in [*plan["parts"], plan["synthesis"]]]
            assert plan["state"] == "ready", (stage, plan["reason"])
            assert len(plan["parts"]) == 2
            assert sorted(a for p in plan["parts"] for a in p["aliases"]) == sorted(plan["members"].values())
            assert plan["reserve"]["calls"] == 3
            requests = [r["payload"] for r in records.values() if r.get("direction") == "request"
                        and r["payload"].get("case_group", {}).get("source_binding") == plan["source_binding"]]
            if mode == "contradiction":
                [request] = requests
                group = report["case_group_result"]
                assert request["case_group"]["purpose"] == "local_analysis" and group["state"] == "local_incomplete"
                assert group["checked_parts"] == 0 and sorted(group["unreviewed_members"]) == sorted(plan["members"].values())
                [identity] = group["part_response_ids"]
                part = records[identity]["payload"]
                assert part["validation_error"] == group["reason"] == "case_group_part_state_invalid"
                row = json.loads(part["raw"]["choices"][0]["message"]["content"])["members"][0]
                assert row["gap"] == "missing_source" and row["evidence_ids"]
                assert part["checked_part"] is None and report["delivery"] is None
                assert records[identity]["usage"]["usage_state"] == "reported"
                return
            assert [r["case_group"]["purpose"] for r in requests] == [
                "local_analysis", "local_analysis", "cross_group_synthesis"]
            assert all(r["reserved_token_upper_bound"] <= r["case_group"]["reserved_tokens"] for r in requests)
            assert all(digest(r["body"]) == r["case_group"]["body_sha256"] for r in requests)
            final = requests[-1]["case_group"]
            assert len(final["part_response_ids"]) == len(plan["parts"])
            assert plan["synthesis"]["reserved_tokens"] == (
                plan["synthesis"]["measurement"]["reserved_total_tokens"] + plan["synthesis"]["extra_bytes"])
            assert final["reserved_tokens"] == plan["synthesis"]["reserved_tokens"]
            for n, identity in enumerate(final["part_response_ids"], 1):
                part = records[identity]["payload"]
                assert part["raw"]["choices"] and part["checked_part"]["part_no"] == n
                assert part["checked_part"]["source_binding"] == plan["source_binding"]
                request = requests[n - 1]
                group = request["case_group"]
                member = request["body"]["response_format"]["json_schema"]["schema"]["$defs"]["LocalMember"]
                props = member["properties"]
                assert props["evidence_ids"]["minItems"] == 1 and "missing_source" not in props["gap"]["enum"]
                assert records[group["plan_artifact_id"]] == plan
                assert group["body_sha256"] == plan["parts"][n - 1]["measurement"]["body_sha256"]
                assert group["index"] == n and group["aliases"] == plan["parts"][n - 1]["aliases"]
                answer = json.loads(part["raw"]["choices"][0]["message"]["content"])
                for raw, checked in zip(answer["members"], part["checked_part"]["members"], strict=True):
                    assert "support" not in raw and "counterevidence" not in raw
                    assert "evidence_ids" not in checked and checked["alert_ref"] == raw["alert_ref"]
                    assert [checked["support"], *checked["counterevidence"]] == raw["evidence_ids"]
                    assert set(raw["evidence_ids"]) <= requests[-1]["source_map"].keys()
                    late = n == len(plan["parts"]) and raw["alert_ref"] == group["aliases"][-1]
                    assert checked["exception"] == raw["exception"] == late
                    assert len(checked["counterevidence"]) == int(late)
        if mode != "single":
            assert report["case_group_result"]["state"] == "accepted"
        assert report["delivery"] is not None


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="isolated local PG required")
@pytest.mark.parametrize("mode", ["meter", "large", "question", "single_question", "single", "capacity", "contradiction"])
async def test_case_group_execution(monkeypatch, mode):
    path = Path(PG).resolve()
    assert path.is_relative_to(activity.PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, filename in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(activity.PROFILE / filename))
    monkeypatch.setattr(activity, "Gateway", GroupGateway)
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(insert(Tenant.__table__).values(id=tenant, name=tenant.hex, slug=tenant.hex))
            await conn.execute(insert(User.__table__).values(id=user, tenant_id=tenant, username=actor.name,
                email=f"{actor.name}@example.org", hashed_password=uuid4().hex, is_active=False))
        flow = activity.Flow(writer, reader, tenant, actor, "exception")
        question = mode in {"question", "single_question", "single", "capacity", "contradiction"}
        flow.ordinary, flow.metered = {}, defaultdict(int)
        flow.clock, flow.oversize = await flow.repo.now(), {"C3", "C6"} if not question else set()
        for offset in range(39 if mode == "large" else 4):
            await flow.add(flow.ports[0] + offset, exception=offset == 0 and not question)
        await flow.baseline()
        if question:
            await flow.add(flow.ports[0], exception=True)
            queued = await flow.scan(submitted=flow.subjects)
            await flow.execute(queued["incident"])
            flow.oversize = {"question": {"C3", "C6"}, "single": set()}.get(mode, {"C6"})
            flow.oversize_synthesis = mode == "capacity"
            flow.contradict_source = mode == "contradiction"
            calls = flow.calls["case"]
            _, _, outcome, result = await flow.dispatch(queued["case"])
            await verify_groups(flow, result["latest_run_id"], calls, mode=mode)
            assert outcome.outcome == result["status"]
            if mode not in {"capacity", "contradiction"}:
                assert outcome.outcome == "completed"
        else:
            await verify_groups(flow, flow.initial_run, 0)
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
