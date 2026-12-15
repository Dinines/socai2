"""An independently checked packet after timeout must not complete an incomplete Case stage."""
import json
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_enrichment import S
from app.socai2.baseline_failure import accounted_steps, locally_ended
from app.socai2.baseline_store import RES, F, R, digest
from app.socai2.investigation_task_run import read_task
from app.socai2.runtime_policy import active_policy
from sqlalchemy import URL, insert, select
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_case_group_execution_pg import PG, GroupGateway


class TimeoutGateway(GroupGateway):
    async def measure(self, wire, stage):
        self.stage = stage
        m = await super().measure(wire, stage)
        if self.task["subject_type"] != "case":
            return m
        m["context_tokens"] = active_policy().model.context_for(stage)
        schema = wire["response_format"]["json_schema"]
        if (not m["context_fits"] or (stage in self.flow.oversize and schema["name"] == "socai2_part"
                and schema["schema"]["properties"]["members"]["maxItems"] > 2)):
            m.update(context_fits=False, reserved_total_tokens=m["context_tokens"] + 1)
            m["reserved_input_tokens"] = m["reserved_total_tokens"] - m["output_tokens"]
        return m

    async def complete(self, wire, timeout):
        if self.task["subject_type"] == "case" and self.stage in self.flow.oversize:
            assert wire["response_format"]["json_schema"]["name"] == "socai2_part"
            self.flow.part_calls += 1
            if self.flow.part_calls == 2:
                self.flow.calls["case"] += 1
                raise TimeoutError()
        return await super().complete(wire, timeout)


async def check_timeout(flow, stage, task, run_id, previous, calls):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        run = await store.one(select(R).where(*store.where(R, R.c.id == run_id)))
        assert run["state"] == "unknown" and run["delivery_state"] == "partial"
        assert (await store.case(flow.cid, lock=False))["current_assessment_id"] == previous
        assert not await store.one(select(RES).where(*store.where(RES, RES.c.source_run_id == run_id)))
        rows = (await store.db.execute(select(F).where(*store.where(F, F.c.run_id == run_id,
            F.c.kind.in_(["source_snapshot", "model_request", "model_response"]))))).mappings().all()
        assert all(digest(row["content_json"]) == row["sha256"] for row in rows)
        records = {str(row["id"]): row["content_json"] for row in rows}
        [report] = [rec for rec in records.values() if rec.get("type") == "delivery_report"]
        execution = report["execution"]
        assert execution["usage_state"] == "unknown" and execution["total_tokens"] is None
        assert execution["model_calls"] == flow.calls["case"] - calls
        assert not execution["adoption_eligible"] and not execution["comparison_eligible"]
        assert execution["local_state"] == "ended" and report["result_id"] is None
        if stage == "C3":
            [group] = [r["basis"]["case_group_result"] for r in records.values()
                        if (r.get("basis") or {}).get("case_group_result")]
            assert report["delivery"] and execution["model_calls"] == 4
        else:
            group = report["case_group_result"]
            assert report["delivery"] is None and execution["model_calls"] == 5
        plan = records[group["plan_artifact_id"]]
        assert plan["stage"] == stage and len(plan["parts"]) == 3
        assert group["reason"] == "call_timeout" and group["state"] == "local_incomplete"
        assert group["checked_parts"] == 2 and group["checked_part_indices"] == [1, 3]
        assert group["timed_out_part_indices"] == [2]
        assert set(group["unreviewed_members"]) == set(plan["parts"][1]["aliases"])
        attempts = (await store.db.execute(select(S).where(*store.where(S, S.c.run_id == run_id,
            S.c.stage_code == stage, S.c.kind == "model")).order_by(S.c.seq))).mappings().all()
        assert [s["state"] for s in attempts] == ["completed", "unknown", "completed"]
        assert [str(s["output_artifact_id"]) for s in attempts] == group["part_response_ids"]
        for number, step in enumerate(attempts, 1):
            request = records[str(step["input_artifact_id"])]["payload"]
            packet = request["case_group"]
            assert packet["index"] == number and packet["purpose"] == "local_analysis"
            assert packet["aliases"] == plan["parts"][number - 1]["aliases"]
            assert packet["plan_artifact_id"] == group["plan_artifact_id"]
            if number == 2:
                assert await locally_ended(store, run_id, step)
                [charged] = await accounted_steps(store, run_id, [step])
                assert charged["reserved_tokens"] == request["reserved_token_upper_bound"] > 0
            else:
                assert records[str(step["output_artifact_id"])]["payload"]["checked_part"]
        memory = await read_task(store, flow.cid, task, run_id)
        if stage == "C3":
            assert not memory.calls and not memory.candidate_source
        else:
            assert len(memory.calls) == 1 and memory.candidate_source


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="isolated local PG required")
@pytest.mark.parametrize("stage", ["C3", "C6"])
async def test_group_middle_timeout(monkeypatch, stage):
    profile = Path(PG).resolve()
    assert profile.is_relative_to(activity.PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(profile.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, filename in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(activity.PROFILE / filename))
    monkeypatch.setattr(activity, "Gateway", TimeoutGateway)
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
        flow.ordinary, flow.metered = {}, defaultdict(int)
        flow.clock, flow.oversize, flow.part_calls = await flow.repo.now(), set(), 0
        for offset in range(4):
            await flow.add(flow.ports[0] + offset)
        await flow.baseline()
        await flow.add(flow.ports[0], exception=True)
        queued = await flow.scan(submitted=flow.subjects)
        await flow.execute(queued["incident"])
        async with flow.read.transaction(tenant, readonly=True) as store:
            previous = (await store.case(flow.cid, lock=False))["current_assessment_id"]
        flow.oversize = {stage}
        _, calls, outcome, result = await flow.dispatch(queued["case"])
        assert outcome.outcome == "unknown" and result["status"] == "failed" and len(result["attempts"]) == 1
        assert await flow.repo.eligibility(queued["case"]) == "discard"
        assert flow.part_calls == 3
        await check_timeout(flow, stage, queued["case"], result["latest_run_id"], previous, calls)
        if stage == "C6":
            other = activity.Flow(writer, reader, tenant, actor, "exception")
            other.ordinary, other.metered = {}, defaultdict(int)
            other.clock, other.oversize = await other.repo.now(), set()
            await other.baseline()
            assert other.cid != flow.cid and other.initial_run != result["latest_run_id"]
            assert flow.part_calls == 3 and await flow.repo.eligibility(queued["case"]) == "discard"
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
