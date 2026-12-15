"""Run only with the isolated, migrated PostgreSQL profile for this batch."""

import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import F, StoreError
from app.socai2.case_adoption_contracts import HumanAssessmentRequest
from app.socai2.case_contracts import AssociationRequest
from app.socai2.case_successor_handoff import SCHEMA
from app.socai2.case_successor_view import KEY
from app.socai2.case_update_scanner import refresh_current
from app.socai2.investigation_activity_store import capture_activity, save_activity
from app.socai2.investigation_memory_contracts import FieldRef, OpenQuestion
from app.socai2.investigation_reply_contracts import QuestionTarget, ReplyBody
from app.socai2.runtime_policy import active_policy
from sqlalchemy import URL, insert, select, update
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_activity_flow_pg import PROFILE, Flow, Gateway
from test_socai2_activity_follow_pg import _add_member, _link
from test_socai2_investigation_memory import answer
from test_socai2_war_room_replies_periodic_pg import _baseline

PG_PROFILE = os.getenv("SOCAI2_SUCCESSOR_HANDOFF_PG")


async def _check(flow, *, fill, shrink):
    actor, tenant, service, read = flow.actor, flow.tenant, flow.service, flow.read
    executor = flow.case
    executor.allocation_policy = replace(
        executor.allocation_policy, max_alerts=2 if fill else 1
    )
    cid, claim, _, scope, mid = await _baseline(executor, flow.repo, actor)
    assert await read.read_successor_handoff(tenant, cid) is None
    (original,) = scope.alert_ids
    iid = uuid4()
    async with service.transaction(tenant) as store:
        namespace = (await store.case(cid, lock=False))["source_namespace"]
        await store.db.execute(
            insert(m.Incidents).values(
                tenant_id=tenant,
                id=iid,
                source_namespace=namespace,
                source_incident_id=str(iid),
                title=iid.hex,
            )
        )
        await _link(store, iid, original)
        snapshot = await capture_activity(
            store, "case", cid, executor.incident_policy.activity
        )
        activity_id = await save_activity(store, snapshot, now=await store.now())
    await service.associate(
        tenant,
        cid,
        AssociationRequest(
            operation_key=uuid4(),
            expected_scope_revision=claim.scope_revision,
            incident_ids=[iid],
        ),
        actor=actor,
    )
    (question,) = (await read.read_investigation_memory(tenant, cid)).questions
    gap = uuid4().hex
    await service.write_investigation_memory(
        tenant,
        cid,
        answer(
            question,
            verdict="unresolved",
            counter=[FieldRef(material_id=mid, path="/raw_json/process/pid")],
            gaps=[gap],
            next_step=uuid4().hex,
        ),
        actor=actor,
    )
    (question,) = (await read.read_investigation_memory(tenant, cid)).questions
    target = QuestionTarget(
        kind="question", question_id=question.question_id, version=question.version
    )
    reply = await service.reply_to_war_room(
        tenant,
        cid,
        ReplyBody(operation_key=uuid4(), target=target, body=uuid4().hex),
        actor=actor,
    )
    (original_judgment,) = (await read.read_assessment_history(tenant, cid)).items
    decision = HumanAssessmentRequest(
        operation_key=uuid4(),
        expected_assessment_id=original_judgment.id,
        expected_scope_revision=claim.scope_revision,
        human_verdict="needs_review",
        conclusion=uuid4().hex,
        reason=uuid4().hex,
    )
    saved = await service.create_human_assessment(tenant, cid, decision, actor=actor)

    if fill:
        # A material revision never consumes a member slot, even at capacity.
        async with service.transaction(tenant) as store:
            newer = uuid4()
            await store.db.execute(
                insert(m.AlertMaterials).values(
                    tenant_id=tenant,
                    id=newer,
                    alert_id=original,
                    revision=2,
                    raw_json={"process": {"pid": 1}},
                    detection={},
                    source_scope={},
                    retention={},
                    material_state="complete",
                )
            )
            await store.db.execute(
                update(m.Alerts)
                .where(m.Alerts.tenant_id == tenant, m.Alerts.id == original)
                .values(latest_material_id=newer)
            )
        assert await refresh_current(executor, tenant, cid, automatic=True) == []
        async with read.transaction(tenant, readonly=True) as store:
            assert await store.members(cid) == {original}
            assert (await store.case(cid, lock=False))["receiving_case_id"] == cid
        await _add_member(service, tenant, iid, namespace)
    await _add_member(service, tenant, iid, namespace)
    (receipt,) = await refresh_current(executor, tenant, cid, automatic=True)
    (next_item,) = [a for a in receipt.allocations if a.created]
    successor = next_item.case_id
    assert next_item.previous_case_id == cid and len(next_item.added_alert_ids) == 1
    async with read.transaction(tenant, readonly=True) as store:
        assert len(await store.members(cid)) == executor.allocation_policy.max_alerts
        assert await store.members(successor) == set(next_item.added_alert_ids)
        row = await store.case(successor, lock=False)
        assert row["current_assessment_id"] is None
        artifact = await store.one(
            select(F).where(
                *store.where(F, F.c.case_id == successor, F.c.schema_version == SCHEMA)
            )
        )
        assert artifact["source_refs"] == [] and gap not in json.dumps(
            artifact["content_json"]
        )
    assert not (await read.read_investigation_memory(tenant, successor)).questions
    frozen = await read.read_successor_handoff(tenant, successor)
    assert frozen["activity"]["artifact_id"] == str(activity_id)
    assert frozen["assessment"]["id"] == str(saved.assessment_id)
    assert (
        frozen["assessment"]["reason"] == decision.reason
        and frozen["assessment"]["origin"] == "human"
    )
    assert frozen["human_replies"][0]["body"] == reply.body
    (q,) = frozen["questions"]
    assert q["counter"][0]["material_id"] == str(mid) and q["scope"]["alert_ids"] == [
        str(original)
    ]
    if fill:
        assert q["applicability"] == "needs_review" and q["answer"] is None
        assert q["pending_inflow_sequences"] and q["pending_revision_sequences"]
        assert frozen["assessment"]["scope_changed"]
    else:
        assert q["answer"]["gaps"] == [gap]
        await service.write_investigation_memory(
            tenant,
            cid,
            answer(
                question,
                verdict="unresolved",
                gaps=[uuid4().hex],
                next_step=uuid4().hex,
            ),
            actor=actor,
        )
        await service.create_human_assessment(
            tenant,
            cid,
            decision.model_copy(
                update={
                    "expected_assessment_id": saved.assessment_id,
                    "operation_key": uuid4(),
                    "reason": uuid4().hex,
                }
            ),
            actor=actor,
        )
        (current,) = (await read.read_investigation_memory(tenant, cid)).questions
        await service.reply_to_war_room(
            tenant,
            cid,
            ReplyBody(
                operation_key=uuid4(),
                target=target.model_copy(update={"version": current.version}),
                body=uuid4().hex,
            ),
            actor=actor,
        )
    assert await read.read_successor_handoff(tenant, successor) == frozen

    original_measure = Gateway.measure
    calls = []

    async def measure(self, wire, stage):
        counted = await original_measure(self, wire, stage)
        has_ref = KEY in wire["messages"][1]["content"]
        calls.append((stage, has_ref))
        if shrink and has_ref:
            counted.update(context_fits=False)
        return counted

    with patch.object(Gateway, "measure", measure):
        run = await flow.execute(next_item.initial_task.task_id)
    context = await read.read_context(tenant, successor, run)
    assert context.update_context[KEY] == frozen
    assert context.scope.alert_ids == next_item.added_alert_ids
    assert not any(KEY in path for path in context.citation_roles)
    async with read.transaction(tenant, readonly=True) as store:
        requests = (
            (
                await store.db.execute(
                    select(F.c.content_json).where(
                        *store.where(
                            F,
                            F.c.case_id == successor,
                            F.c.run_id == run,
                            F.c.kind == "model_request",
                        )
                    )
                )
            )
            .scalars()
            .all()
        )
    visited = set()
    for request in requests:
        payload = request.get("payload", {})
        if KEY not in payload.get("case_boundary", {}):
            continue
        stage = payload["case_boundary"].get("stage", "C3")
        visited.add(stage)
        ledger = payload["case_boundary"][KEY]
        body = payload["body"]["messages"][1]["content"]
        assert (stage, True) in calls
        assert str(original) not in json.dumps(payload["source_map"])
        assert str(mid) not in body and str(question.question_id) not in body
        if shrink:
            assert (stage, False) in calls and KEY not in body
            assert ledger["preflight"]["context_fits"] is False
            assert all(
                item["reason"] == "model_context_capacity_exceeded"
                for item in ledger["items"]
            )
        else:
            assert reply.body in body and decision.reason in body
            if not fill:
                assert gap in body
            else:
                assert question.current_answer.answer not in body
    assert visited == {"C3", "C6"}

    if not fill:
        # Two distinct propositions under the same catalog question remain separate.
        catalog = await read.read_investigation_catalog(tenant, successor, run)
        await service.write_investigation_memory(
            tenant,
            successor,
            OpenQuestion(
                operation_key=uuid4(),
                run_id=run,
                context_artifact_id=catalog.context_artifact_id,
                question_key=question.question_key,
                proposition=uuid4().hex,
                next_step=uuid4().hex,
            ),
            actor=actor,
        )
        await _add_member(service, tenant, iid, namespace)
        (again,) = await refresh_current(executor, tenant, successor, automatic=True)
        third = again.receiving_case_id
        assert third != successor
        latest = await read.read_successor_handoff(tenant, third)
        assert (
            latest["reference"]["previous_handoff_id"]
            == frozen["reference"]["artifact_id"]
        )
        assert len(latest["questions"]) == 2
        assert {q["case_id"] for q in latest["questions"]} == {str(cid), str(successor)}
        assert len({q["origin"]["proposition"] for q in latest["questions"]}) == 2
        assert latest["human_replies"] == frozen["human_replies"]
        assert await read.read_successor_handoff(tenant, successor) == frozen
        # A key from a different tenant is never enough to retrieve a handoff.
        with pytest.raises(StoreError, match="case_not_found"):
            await read.read_successor_handoff(uuid4(), successor)


@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize(
    ("fill", "shrink"), [(False, False), (True, False), (False, True)]
)
async def test_case_successor_handoff(fill, shrink, monkeypatch):
    path = Path(PG_PROFILE).resolve()
    assert path.is_relative_to(PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, name in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(PROFILE / name))
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            await conn.execute(
                insert(User.__table__).values(
                    id=user,
                    tenant_id=tenant,
                    username=actor.name,
                    email=f"{user.hex}@{tenant.hex}.internal",
                    hashed_password=uuid4().hex,
                    is_active=False,
                )
            )
        await _check(
            Flow(writer, reader, tenant, actor, "deadline"), fill=fill, shrink=shrink
        )
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
