"""Isolated PG wiring, with explicit token count, model and query substitutes."""
import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.incident_batch_execution import read_incident_plan
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_results import D, I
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


async def run_checks(writer, reader, tenant, actor):
    flow = activity.Flow(writer, reader, tenant, actor, "deadline")
    flow.clock = await flow.repo.now()
    for port in flow.ports:
        await flow.add(port)
    with patch.object(activity, "Gateway", BatchGateway):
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
        for item in checked["members"]:
            assert (item["assessment"], item["state"], item["gap"]) == ("unknown", "unresolved", "context")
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


@pytest.mark.skipif(not PG, reason="isolated PG profile required")
async def test_incident_batch_publication_and_c1(monkeypatch):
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
        await run_checks(writer, reader, tenant, actor)
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
