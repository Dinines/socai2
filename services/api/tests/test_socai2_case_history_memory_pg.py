"""Independent cases only. Use the isolated SOCAI2_ACTIVITY_FLOW_PG fixture."""

import json
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as flow
from app.models import socai2 as m
from app.socai2 import baseline_context, case_model_boundary, case_opening_goal
from app.socai2 import case_history_memory as memory
from app.socai2.baseline_store import F, digest, encoded
from app.socai2.case_adoption_contracts import HumanAssessmentRequest
from app.socai2.case_history_view import COMPARISONS
from app.socai2.investigation_first_check import read_first_check
from sqlalchemy import insert, select, update


def test_activity_requires_a_complete_directional_comparison():
    current = {"process.name": "archiver", "activity.action": "start"}
    assert memory.match_activity(current, current) == current
    assert not memory.match_activity(current, dict(current, **{"activity.action": "stop"}))
    assert not memory.match_activity(current, {"process.name": current["process.name"]})
    network = {k: (k if i < 3 else i) for i, k in enumerate(memory.NETWORK)}
    assert memory.match_activity(network, network) == network
    for field in network:
        assert not memory.match_activity(network, {**network, field: None})
    assert not memory.match_activity(network, {**network, "status_id": network["status_id"] + 1})


def test_history_requires_a_prior_run_and_coverage():
    rows = [{"assessment_id": uuid4(), "run_id": rid, "alert_cut": False,
             "case_cut": False, "overlaps": False, "aligned": aligned}
            for rid, aligned in ((None, True), (uuid4(), False))]
    omitted = Counter()
    assert not memory._choose(rows, [], None, omitted)
    assert omitted == {"scope_or_material_unverified": 2}


class Independent(flow.Flow):
    async def start(self, previous=None, *, exception=False):
        if previous:
            self.src, self.dst, self.ports = previous.src, previous.dst, previous.ports
        await self.add(self.ports[0], exception=exception)
        self.aid, self.mid = next(iter(self.members.items()))
        async with self.service.transaction(self.tenant) as store:
            for role, ip in (("src_endpoint", self.src), ("dst_endpoint", self.dst)):
                await store.db.execute(insert(m.AlertObjects).values(
                    tenant_id=self.tenant, id=uuid4(), alert_id=self.aid,
                    material_id=self.mid, object_type="ip", object_role="entity",
                    object_key="ip:" + ip, namespace=self.tenant.hex, raw_value=ip,
                    normalized_value=ip, source_path=f"$.ocsf_json.{role}.ip", attributes={},
                ))
        incident = await self.tasks.submit(
            self.tenant, kind="incident_diagnosis", subject_id=self.iid,
            intent="initial", source="ingress", operation_key=uuid4(),
        )
        await self.execute(incident["task_id"])
        case = await self.service.create_case(
            self.tenant, flow.CaseCreate(
                operation_key=uuid4(), title=flow.REVIEW, incident_ids=[self.iid]
            ), actor=self.actor,
        )
        self.cid = case.primary_case_id
        self.rid = await self.execute(case.allocations[0].initial_task.task_id)
        async with self.read.transaction(self.tenant, readonly=True) as store:
            self.context = await store.read_context(self.cid, self.rid)
        return self.context.update_context[memory.KEY]

    async def requests(self):
        async with self.read.transaction(self.tenant, readonly=True) as store:
            records = (await store.db.execute(select(F.c.content_json, F.c.sha256).where(
                *store.where(F, F.c.kind == "model_request", F.c.run_id == self.rid)
            ))).all()
        assert len(records) == 2
        assert all(digest(record) == sha for record, sha in records)
        return [record["payload"] for record, _ in records]

    async def opinion(self, direction):
        async with self.read.transaction(self.tenant, readonly=True) as store:
            current = await store.case(self.cid, lock=False)
        request = HumanAssessmentRequest(
            operation_key=uuid4(), expected_assessment_id=current["current_assessment_id"],
            expected_scope_revision=current["scope_revision"], human_verdict=direction,
            conclusion="仅判定本次连接涉及的访问。", reason="已核对此时段的工单记录与访问范围。",
        )
        return await self.service.create_human_assessment(self.tenant, self.cid, request, actor=self.actor)


async def fresh(store, context, **kwargs):
    ctx = context.model_copy(update={"captured_at": await store.now(), **kwargs})
    result = (await memory.freeze(store, ctx)).update_context[memory.KEY]
    assert "history_unavailable" not in result["omissions"]
    return result["items"]


@pytest.mark.skipif(not flow.PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize("direction", ["false_positive", "malicious"])
async def test_case_reference(monkeypatch, direction):
    async def check(writer, reader, tenant, actor, *, scenario):
        def independent():
            return Independent(writer, reader, tenant, actor, scenario)

        old, new, different = (independent() for _ in range(3))
        empty = await old.start()
        assert not empty["items"] and empty["omissions"] == {"no_matching_history": 1}
        # A first run without prior update metadata has the same materials and model wire.
        before = old.context.model_copy(update={"update_context": None})
        after = before.model_copy(update={"update_context": {memory.KEY: empty}})
        assert read_first_check(before) is read_first_check(after) is None
        assert baseline_context.selected_refs(before) == baseline_context.selected_refs(after)
        async with old.read.transaction(tenant, readonly=True) as store:
            original = await store.read_material(old.cid, old.rid, old.mid)
        context_id = uuid4()

        def initial(ctx):
            return case_model_boundary.build(
                ctx, context_id, [], [], {str(old.aid): original}, execution_time=ctx.captured_at
            )

        a, b = initial(before), initial(after)
        assert a["ready"] and b["ready"] and a["messages"] == b["messages"]
        receipt = await old.opinion(direction)
        frozen = await new.start(old)
        item, = frozen["items"]
        assert item["case_id"] == str(old.cid) and item["run_id"] == str(old.rid)
        assert item["assessment_id"] == str(receipt.assessment_id)
        assert item["revision"] == receipt.assessment_revision and item["verdict"] == direction
        assert item["reason"] and item["conclusion"] and item["member_count"] == 1
        pair, = item["matches"]  # two matching IP objects are a single pair of alerts
        assert pair["member_id"] == str(new.aid) and pair["material_id"] == str(new.mid)
        assert pair["prior_member_id"] == str(old.aid) and pair["prior_material_id"] == str(old.mid)
        assert set(pair["activity"]) == set(memory.NETWORK)
        seen = set()
        for request in await new.requests():
            body = request["body"]
            ledger = request["case_boundary"][memory.KEY]
            seen.add(ledger["stage"])
            assert digest(body) == ledger["offered_wire_sha256"] == request["token_measurement"]["body_sha256"]
            assert ledger["snapshot_sha256"] == digest(frozen)
            assert ledger["items"][0]["reason"] == "offered"
            offered = body["messages"][ledger["message_index"]]["content"]
            ref, = json.loads(offered)["historical_reference"]
            assert ref["scope"] == "entire_prior_case" and ref["source"] == "human_case_assessment"
            assert all(ref[k] == item[k] for k in ("revision", "scope_revision", "verdict", "reason", "conclusion"))
            link, = ref["matches"]
            assert link["current_member"] == request["case_boundary"]["member_aliases"][str(new.aid)]
            assert link["equal_dimensions"] == [COMPARISONS[path] for path in memory.NETWORK]
            assert link["prior_event_time"] == pair["event_time"]
            assert not any(path in offered for path in memory.NETWORK)
            for hidden in (old.cid, old.aid, old.mid, old.rid, receipt.assessment_id):
                assert str(hidden) not in offered and str(hidden).encode() not in encoded(request["source_map"])
        assert seen == {"C3", "C6"}
        mismatch = await different.start(old, exception=True)
        assert not mismatch["items"] and "different_or_incomplete_activity" in mismatch["omissions"]
        assert old.calls == new.calls == different.calls
        if direction == "malicious":
            count = Counter()
            original_measure = flow.Gateway.measure

            async def limited(gateway, wire, stage):
                measured = await original_measure(gateway, wire, stage)
                if stage in {"C3", "C6"}:
                    count[stage] += 1
                    if "historical_reference" in wire["messages"][-1]["content"]:
                        return {**measured, "context_fits": False}
                return measured

            with monkeypatch.context() as patches:
                patches.setattr(flow.Gateway, "measure", limited)
                constrained = independent()
                await constrained.start(old)
            assert constrained.calls == new.calls and count == {"C3": 2, "C6": 2}
            for request in await constrained.requests():
                ledger = request["case_boundary"][memory.KEY]
                assert ledger["items"][0]["reason"] == "model_context_capacity_exceeded"
                assert ledger["omitted_measurement"]["context_fits"] is False
                assert digest(request["body"]) == request["token_measurement"]["body_sha256"]
                assert b"historical_reference" not in encoded(request["body"])
                assert "case_group" not in request
        ctx = new.context
        async with new.read.transaction(tenant, readonly=True) as store:
            with monkeypatch.context() as patch:
                # An as-yet unregistered opening is claimed directly after C1.
                patch.setattr(case_opening_goal, "read_opening",
                              AsyncMock(return_value=SimpleNamespace(goal_id=uuid4())))
                guarded = (await memory.freeze(store, ctx)).update_context[memory.KEY]
                assert not guarded["items"] and guarded["omissions"] == {"question_budget_protected": 1}
            same_root = {**ctx.case, "continuation_root_case_id": str(old.cid)}
            assert not await fresh(store, ctx, case=same_root)
            shared = ctx.scope.model_copy(update={"alert_ids": [*ctx.scope.alert_ids, old.aid]})
            assert not await fresh(store, ctx, scope=shared)
            assert not await fresh(store, ctx, update_context={"first_check": {"questions": [{"target_question_path": "$.questions[0]"}]}})
            assert not await fresh(store, ctx, update_context={"predecessor_reference": {"length": 1}})
        await old.opinion("needs_review")
        async with new.read.transaction(tenant, readonly=True) as store:
            assert not await fresh(store, ctx)
        revised = await old.opinion("malicious" if direction == "false_positive" else "false_positive")
        async with new.service.transaction(tenant) as store:
            later, = await fresh(store, ctx)
            assert later["assessment_id"] == str(revised.assessment_id) and later["verdict"] != direction
            # Material v2 still matches the same activity and object, but
            # the original assessment is only verifiable against v1.
            mid = uuid4()
            original = old.context.alerts[str(old.aid)].material
            material = await store.read_material(old.cid, old.rid, old.mid)
            await store.db.execute(insert(m.AlertMaterials).values(
                tenant_id=tenant, id=mid, alert_id=old.aid, revision=original["revision"] + 1,
                ocsf_json=material["ocsf_json"], detection={}, source_scope={}, retention={},
                material_state="complete",
            ))
            await store.db.execute(update(m.Alerts).where(
                m.Alerts.tenant_id == tenant, m.Alerts.id == old.aid,
            ).values(latest_material_id=mid))
            await store.db.execute(insert(m.AlertObjects).values(
                tenant_id=tenant, id=uuid4(), alert_id=old.aid, material_id=mid,
                object_type="ip", object_role="entity", object_key="ip:" + old.src,
                namespace=tenant.hex, raw_value=old.src, normalized_value=old.src,
                source_path="$.ocsf_json.src_endpoint.ip", attributes={},
            ))
            assert not await fresh(store, ctx)
        async with new.read.transaction(tenant, readonly=True) as store:
            assert (await store.read_context(new.cid, new.rid)).update_context[memory.KEY] == frozen

    monkeypatch.setattr(flow, "run_checks", check)
    await flow.test_activity_flow("deadline", monkeypatch)
