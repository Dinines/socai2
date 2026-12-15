"""Opt-in PostgreSQL check. The caller supplies an isolated tenant and local profile."""

import json
from hashlib import sha512
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from agents.app.investigation_v2.memory_graph import run_memory_graph
from app.models import socai2 as m
from app.socai2 import baseline_enrichment_sources, case_model_boundary
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatch_types import Completion
from app.socai2.analysis_dispatcher import AttemptContext
from app.socai2.baseline_store import F, digest, encoded
from app.socai2.case_c3_passages import select_passages
from app.socai2.case_update_scanner import refresh_current
from app.socai2.investigation_answer_review import prepare_questions
from app.socai2.investigation_batch_contracts import CLAIM_SCHEMA, BatchClaim
from app.socai2.investigation_context import load_profile
from app.socai2.investigation_memory_contracts import FieldRef
from app.socai2.investigation_packet_reuse import verified_batch_step, verified_exchange
from app.socai2.investigation_reply_context import RULE
from app.socai2.investigation_reply_contracts import (
    AssessmentTarget,
    QuestionTarget,
    ReplyBody,
)
from app.socai2.investigation_task_run import TaskMemoryRuntime
from app.socai2.runtime_policy import active_policy
from socai2_test_model_view import synthetic_measure
from sqlalchemy import insert, select, update
from test_socai2_case_followup_boundary import final_answer
from test_socai2_case_model_boundary import answer_for
from test_socai2_investigation_batch_projection import response_for
from test_socai2_investigation_memory import answer
from test_socai2_war_room_replies_periodic_pg import _baseline


class Gateway:
    """Only the response and token counter are doubles. Read the actual persisted request."""

    def __init__(self, service, tenant):
        self.service, self.tenant = service, tenant
        policy = active_policy().model
        self.provider, self.model, self.schema_profile = (
            policy.protocol,
            policy.alias,
            policy.schema_profile,
        )
        self.calls = []
        self.returned = []
        self.claim = None

    async def configure(self, *_):
        return True

    async def measure(self, wire, stage):
        return {
            **await synthetic_measure(wire, stage),
            "output_tokens": wire["max_tokens"],
        }

    async def whole_requests(self, kind="model_request"):
        async with self.service.transaction(self.tenant, readonly=True) as store:
            rows = await store.db.execute(
                select(F)
                .where(
                    *store.where(F, F.c.run_id == self.claim.run_id, F.c.kind == kind)
                )
                .order_by(F.c.captured_at)
            )
            records = rows.mappings().all()
            assert all(digest(r["content_json"]) == r["sha256"] for r in records)
            return [r["content_json"]["payload"] for r in records]

    async def complete(self, wire, timeout):
        assert timeout > 0
        self.calls.append(wire)
        if wire["response_format"]["json_schema"]["name"] != "investigation_answers":
            prepared = (await self.whole_requests())[-1]
            assert prepared["body"] == wire
            context = await self.service.read_context(
                self.tenant, self.claim.case_id, self.claim.run_id
            )
            boundary = prepared["case_boundary"]
            if boundary.get("stage") == "C6":
                info = context.update_context["comparison_context"]
                comparison = {
                    "state": info["state"],
                    "result_id": info["comparison_result_id"],
                }
                body = final_answer(prepared, context, comparison)
            else:
                body = answer_for(prepared, context)
        elif "question" in json.loads(wire["messages"][1]["content"]):
            async with self.service.transaction(self.tenant, readonly=True) as store:
                row = await store.one(
                    select(F).where(
                        *store.where(
                            F,
                            F.c.case_id == self.claim.case_id,
                            F.c.schema_version == CLAIM_SCHEMA,
                        )
                    )
                )
            claim = BatchClaim.model_validate(row["content_json"])
            assert claim.run_id == self.claim.run_id
            body = response_for(claim.plan, claim.plan.steps[len(self.calls) - 2])
        else:
            (question,) = json.loads(wire["messages"][1]["content"])["questions"]
            checks = [
                {"ref": f["ref"], "direction": "context", "reason": uuid4().hex}
                for item in question["materials"]
                for f in item["fields"]
            ]
            body = {
                "answers": [
                    {
                        "question": question["ref"],
                        "verdict": "unresolved",
                        "checks": checks,
                        "answer": uuid4().hex,
                        "change_reason": uuid4().hex,
                        "gaps": [uuid4().hex],
                        "next_step": uuid4().hex,
                    }
                ]
            }
            from test_socai2_investigation_field_map import wire_rows

            wire_rows(wire, body["answers"])
        response = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(body)},
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
        }
        self.returned.append(response)
        return response


async def run_checks(executor, tenant, actor, reader, profile_path, *, batched=False):
    service, tasks = executor.service, executor.task_service
    repo = DispatchRepository(tasks, tenant)
    other, *_ = await _baseline(executor, repo, actor)
    (unrelated,) = (await service.read_assessment_history(tenant, other)).items
    foreign = await service.reply_to_war_room(
        tenant,
        other,
        ReplyBody(
            operation_key=uuid4(),
            target=AssessmentTarget(kind="assessment", assessment_id=unrelated.id),
            body=uuid4().hex,
        ),
        actor=reader,
    )
    cid, first, _, scope, mid = await _baseline(executor, repo, actor)
    first_context = await service.read_context(tenant, cid, first.run_id)
    assert "human_replies" not in first_context.update_context
    (original,) = (await service.read_assessment_history(tenant, cid)).items
    (question,) = (await service.read_investigation_memory(tenant, cid)).questions
    await service.write_investigation_memory(
        tenant,
        cid,
        answer(
            question,
            verdict="unresolved",
            support=[FieldRef(material_id=mid, path="/raw_json/process/pid")],
            gaps=[uuid4().hex],
            next_step=uuid4().hex,
        ),
        actor=actor,
    )
    before = await service.read_investigation_memory(tenant, cid)
    (question,) = before.questions

    async def reply(target):
        return await service.reply_to_war_room(
            tenant,
            cid,
            ReplyBody(operation_key=uuid4(), target=target, body=uuid4().hex),
            actor=reader,
        )

    assessment = AssessmentTarget(kind="assessment", assessment_id=original.id)
    whole = await reply(assessment)
    specific = await reply(
        QuestionTarget(
            kind="question", question_id=question.question_id, version=question.version
        )
    )
    assert before == await service.read_investigation_memory(tenant, cid)
    assert not await repo.pending_tasks(1, all_waiting=True)
    (aid,) = scope.alert_ids
    profile = load_profile(profile_path).model_copy(update={"use_history": False})
    raw = {"process": {"pid": 1}}
    if batched:
        # Select distinct fixture leaves, leaving the deployed packet and Run limits intact.
        modules = [{"sha512": sha512(uuid4().bytes).hexdigest()} for _ in range(154)]
        raw["process"]["modules"] = modules
        paths = [f"/raw_json/process/modules/{i}/sha512" for i in range(len(modules))]
        profile = profile.model_copy(
            update={"observation_paths": [*profile.observation_paths, *paths]}
        )
    async with service.transaction(tenant) as store:
        newer = uuid4()
        await store.db.execute(
            insert(m.AlertMaterials).values(
                tenant_id=tenant,
                id=newer,
                alert_id=aid,
                revision=2,
                raw_json=raw,
                detection={},
                source_scope={},
                retention={},
                material_state="complete",
            )
        )
        await store.db.execute(
            update(m.Alerts)
            .where(m.Alerts.tenant_id == tenant, m.Alerts.id == aid)
            .values(latest_material_id=newer)
        )
    await refresh_current(executor, tenant, cid, automatic=False)
    pending = await service.read_investigation_memory(tenant, cid)
    (current,) = pending.questions
    assert current.version > question.version and current.pending_revision_sequences
    saved = await tasks.submit(
        tenant,
        kind="case_investigation",
        subject_id=cid,
        intent="rerun",
        source="user",
        submitted_by=actor.user_id,
        operation_key=uuid4(),
    )
    task = await repo.task(saved["task_id"])
    attempt = await repo.prepare(task, started_at=await repo.now())
    material = await executor.load(task)
    attempt = await repo.begin(task, material, attempt_id=attempt["id"])
    gateway = Gateway(service, tenant)
    original_prepare = executor.prepare
    later = None

    async def prepare(ctx):
        nonlocal later
        gateway.claim = claim = await original_prepare(ctx)
        later = await reply(assessment)
        return claim

    with (
        patch.object(
            service, "task_memory", TaskMemoryRuntime(profile, run_memory_graph)
        ),
        patch.object(executor, "prepare", prepare),
        patch.object(executor, "gateway_factory", lambda claim: gateway),
        patch.object(
            executor,
            "lake_factory",
            lambda claim: SimpleNamespace(configured=lambda: False),
        ),
        patch.object(baseline_enrichment_sources, "connected", return_value=False),
    ):
        outcome = await executor.execute(AttemptContext(repo, task, attempt), material)
    await repo.finish(Completion(task, attempt["id"], await repo.now(), outcome))
    rid = gateway.claim.run_id
    frozen = await service.read_context(tenant, cid, rid)
    rows = frozen.update_context["human_replies"]
    by_id = {row["reply"]["reply_id"]: row for row in rows}
    assert set(by_id) == {str(whole.reply_id), str(specific.reply_id)}
    for saved in (whole, specific):
        assert by_id[str(saved.reply_id)]["reply"] == saved.model_dump(mode="json")
        assert (
            saved.author_id == reader.user_id
            and saved.author_name_snapshot == reader.name
        )
    assert by_id[str(specific.reply_id)]["version_status"] == "historical"
    assert by_id[str(whole.reply_id)]["version_status"] == "current"
    linked = await service.read_assessment_history(tenant, cid)
    assert any(
        (r.id, r.revision) == (whole.target.assessment_id, whole.target.revision)
        for r in linked.items
    )
    assert "human_replies" not in frozen.update_context["business_view"]
    assert all("human_replies" not in path for path in frozen.citation_roles)
    replies = await service.read_war_room_replies(tenant, cid, actor=actor)
    saved = {r.reply_id: r for r in replies.items}
    for original_reply in (whole, specific, later):
        assert (
            saved[original_reply.reply_id].model_dump(exclude={"is_current"})
            == original_reply.model_dump()
        )
    assert not saved[specific.reply_id].is_current
    assert await service.read_context(tenant, cid, first.run_id) == first_context
    assert (
        await service.read_investigation_memory(tenant, cid, sequence=before.sequence)
        == before
    )
    assert await service.read_investigation_memory(tenant, cid) == pending

    result = await service.read_investigation_task_memory(tenant, cid, task["id"], rid)
    assert result.state == "returned" and result.analysis.delivery == "complete"
    assert result.decision.binding.selection == "pending"
    assert result.analysis.candidate_count == 1
    assert result == await service.read_investigation_task_memory(
        tenant, cid, task["id"], rid
    )
    snapshot = await service.read_investigation_context(
        tenant, cid, result.context.artifact_id
    )
    assert snapshot.mode == ("batched" if batched else "single")
    if batched:
        record = await service.read_investigation_batches(
            tenant, cid, result.analysis.analysis_id
        )
        plan = record.claim.plan
        assert [s.phase for s in plan.steps] == ["packet", "packet", "synthesis"]
        reviews = {}
        for step, part in zip(plan.steps, record.attempts, strict=True):
            assert verified_batch_step(snapshot, record, step, reviews) == (
                part.review,
                part.response_id,
            )
            reviews[step.number] = part.review
        assert reviews[plan.steps[-1].number].relations
        mapping = plan.mapping
        parts = record.attempts
        question_view = json.loads(parts[-1].request["wire"]["messages"][1]["content"])[
            "question"
        ]
    else:
        record = await service.read_investigation_analysis(
            tenant, cid, result.analysis.analysis_id
        )
        messages, mapping, schema = prepare_questions(snapshot)
        assert verified_exchange(record.request, record.response, messages, schema)
        (question_view,) = json.loads(messages[1]["content"])["questions"]
        parts = [record]
    (item,) = question_view["human_statements"]
    assert item["role"] == "human_statement" and item["body"] == specific.body
    assert item["target"] == {
        "kind": "question",
        "version": question.version,
        "version_status": "historical",
    }
    assert question_view["answer"]["role"] == "historical_judgment"
    assert {m["material_id"] for m in mapping.values()} == {str(newer)}
    (ledger,) = snapshot.sources[question_view["ref"]]["human_replies"]
    assert ledger["reply_id"] == str(specific.reply_id) and ledger["packets"]
    if batched:
        assert ledger["packets"] == [1, 2]
    assert sorted(ledger["deferred"] + ledger["packets"]) == [
        p.number for p in snapshot.packets
    ]
    assert len(result.calls) == len(parts)
    initial, final = await gateway.whole_requests()
    assert gateway.calls == [
        initial["body"],
        *(p.request["wire"] for p in parts),
        final["body"],
    ]
    for n, part in enumerate(parts, 1):
        wire = part.request["wire"]
        assert whole.body not in encoded(wire).decode()
        assert (
            part.response["content"]
            == gateway.returned[n]["choices"][0]["message"]["content"]
        )
        if n in ledger["deferred"]:
            assert (
                specific.body not in encoded(wire).decode()
                and ledger["deferred_reason"] == "packet_budget"
            )
        else:
            assert (
                RULE in wire["messages"][0]["content"]
                and specific.body in encoded(wire).decode()
            )
    first_response, final_response = await gateway.whole_requests("model_response")
    assert (
        first_response["raw"] == gateway.returned[0]
        and final_response["raw"] == gateway.returned[-1]
    )
    assert first_response["validation_error"] is None
    assert final_response["validation_error"] is None
    detail = await service.read_run(tenant, cid, rid)
    assert detail["usage"]["model_calls"] == len(gateway.calls)
    async with service.transaction(tenant, readonly=True) as store:
        row = await store.one(
            select(F).where(
                *store.where(
                    F,
                    F.c.run_id == rid,
                    F.c.schema_version == case_model_boundary.SCHEMA,
                )
            )
        )
        assert digest(row["content_json"]) == row["sha256"]
        view = row["content_json"]
    assert initial["case_boundary"] == view["case_boundary"]
    assert initial["body"]["messages"][:2] == view["messages"]
    passages, sources = select_passages(
        initial, initial["body"]["messages"], {}, ["questions"]
    )
    assert (
        specific.body in passages[0]["content"] and whole.body in passages[0]["content"]
    )
    assert sources == initial["source_map"]
    assert final["case_boundary"]["stage"] == "C6"
    assert not initial["case_boundary"].get("stage")
    for request in (initial, final):
        assert RULE in request["body"]["messages"][0]["content"]
        assert request["final_reservation"]["model_calls"] > 0
        selected = json.loads(
            request["body"]["messages"][1]["content"].splitlines()[-1]
        )["human_statements"]
        for row in request["case_boundary"]["human_replies"]:
            statement = selected[row["position"]]
            source = by_id[row["reply_id"]]["reply"]
            assert statement["body"] == source["body"]
            assert statement["created_at"] == source["created_at"]
            assert statement["role"] == "human_statement"
            assert source["body"] not in encoded(request["source_map"]).decode()
    for wire in gateway.calls:
        assert all(
            x not in encoded(wire).decode()
            for x in (
                str(reader.user_id),
                reader.name,
                str(question.question_id),
                str(whole.reply_id),
                str(specific.reply_id),
                str(original.id),
                later.body,
                foreign.body,
            )
        )
