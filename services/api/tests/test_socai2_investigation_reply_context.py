"""Human statements travel with the relevant question, outside its evidence map."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_answer_review import prepare_questions
from app.socai2.investigation_batch_projection import plan_batches
from app.socai2.investigation_followup import prepare_followup
from app.socai2.investigation_packet_reuse import verified_batch_step
from app.socai2.investigation_reply_context import (
    RULE,
    add_case_replies,
    attach_question_replies,
    fit_c3_replies,
)
from test_socai2_investigation_batch_projection import split_context
from test_socai2_investigation_batch_service import (
    context as context,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    job as job,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    setup as setup,  # noqa: PLC0414
)
from test_socai2_investigation_context_packets import (
    assemble as assemble,  # noqa: PLC0414
)
from test_socai2_investigation_followup import parent as parent  # noqa: PLC0414
from test_socai2_investigation_followup import record
from test_socai2_investigation_followup import submission as submission  # noqa: PLC0414
from test_socai2_investigation_packet_reuse import compare
from test_socai2_investigation_packet_reuse import current as current  # noqa: PLC0414


@pytest.fixture
def replies(context):
    items = []
    for question in context.packets[0].view["questions"]:
        source = context.sources[question["ref"]]
        items.append(
            {
                "reply": {
                    "reply_id": str(uuid4()),
                    "target": {
                        "kind": "question",
                        "question_id": source["question_id"],
                        "version": source["version"],
                    },
                    "created_at": datetime.now(UTC).isoformat(),
                    "body": uuid4().hex,
                    "author_id": str(uuid4()),
                    "author_name_snapshot": uuid4().hex,
                },
                "reason": "question",
                "version_status": "current",
                "question": {k: question[k] for k in ("text", "proposition")},
            }
        )
    return SimpleNamespace(update_context={"human_replies": items})


def with_replies(context, replies, limit=None):
    result = context.model_copy(deep=True)
    packets = attach_question_replies(
        replies,
        result.packets,
        result.sources,
        limit or result.profile.max_packet_bytes,
    )
    return result.model_copy(update={"packets": packets})


@pytest.fixture
def batched(context, replies):
    return with_replies(split_context(context), replies)


def assert_scoped(question, replies, source):
    (statement,) = question["human_statements"]
    (matched,) = (
        item["reply"]
        for item in replies.update_context["human_replies"]
        if item["reply"]["target"]["question_id"] == source["question_id"]
    )
    assert statement == {
        "role": "human_statement",
        "target": {
            "kind": "question",
            "version_status": "current",
            "version": source["version"],
        },
        "body": matched["body"],
        "created_at": matched["created_at"],
    }
    visible = encoded(question).decode()
    for item in replies.update_context["human_replies"]:
        row = item["reply"]
        assert (row["body"] in visible) == (row == matched)
        for private in (
            row["author_id"],
            row["author_name_snapshot"],
            row["reply_id"],
            row["target"]["question_id"],
        ):
            assert private not in visible


def test_single_separates_replies_from_direct_evidence_and_other_questions(
    context, replies
):
    plain, fields, schema = prepare_questions(context)
    result = with_replies(context, replies)
    messages, mapping, constrained = prepare_questions(result)
    assert mapping == fields and constrained == schema
    # The field-map and knowledge citation instructions can follow the reply rule.
    assert messages[0]["content"].count(RULE) == 1
    assert messages[0]["content"].replace(RULE, "", 1) == plain[0]["content"]
    for q in json.loads(messages[-1]["content"])["questions"]:
        assert_scoped(q, replies, result.sources[q["ref"]])
    result.packets[0].view["questions"][0]["human_statements"][0]["body"] = uuid4().hex
    with pytest.raises(StoreError, match="memory_context_invalid"):
        prepare_questions(result)


def test_no_room_preserves_required_fields_and_records_deferred_sources(
    context, replies
):
    (packet,) = context.packets
    result = with_replies(context, replies, packet.bytes_used)
    assert result.packets == context.packets
    assert prepare_questions(result) == prepare_questions(context)
    for q in packet.view["questions"]:
        (row,) = result.sources[q["ref"]]["human_replies"]
        assert row["packets"] == [] and row["deferred"] == [packet.number]
        assert row["deferred_reason"] == "packet_budget"


def test_followup_uses_only_its_own_frozen_reply(context, replies, parent):
    result = with_replies(context, replies)
    saved = record(result, parent.response["content"])
    messages, fields, _, targets = prepare_followup(result, saved)
    assert fields == parent.mapping and RULE in messages[0]["content"]
    (item,) = json.loads(messages[1]["content"])["questions"]
    assert list(targets) == [item["ref"]]
    assert_scoped(item, replies, result.sources[item["ref"]])


def test_c3_preserves_tool_catalog_and_correct_index_if_replies_exceed_budget(replies):
    initial = [
        {"role": "system", "content": uuid4().hex},
        {"role": "user", "content": uuid4().hex},
    ]
    messages = list(initial)
    boundary = {
        "c3_passages": {
            "parts": [{"kind": "scope", "length": len(initial[1]["content"])}]
        },
        "c3_completion": {"system": initial[0]["content"]},
    }
    add_case_replies(replies, messages, boundary, 32768, stage="C3")
    assert messages[0]["content"].endswith(RULE)
    assert boundary["c3_passages"]["body_sha256"] == digest(messages[1]["content"])
    tools = {"role": "user", "content": uuid4().hex}
    messages.append(tools)
    fit_c3_replies(replies, messages, boundary, len(encoded([*initial, tools])))
    assert messages == [*initial, tools]
    assert boundary["c3_completion"]["system"] == initial[0]["content"]
    assert len(boundary["c3_passages"]["parts"]) == 1
    assert boundary["c3_passages"]["body_sha256"] == digest(initial[1]["content"])
    assert all(row["reason"] == "input_budget" for row in boundary["human_replies"])


@pytest.mark.asyncio
async def test_each_packet_and_synthesis_replay_one_statement_per_origin(
    context, replies, batched, job
):
    plain = plan_batches(split_context(context))
    receipt = await job.run()
    record = await job.read()
    assert receipt == record.receipt and receipt.delivery == "complete"
    assert record.claim.plan.mapping == plain.mapping
    assert len(record.attempts) == job.gateway.complete.await_count == len(plain.steps)
    reviews = {}
    for step, attempt, call in zip(
        record.claim.plan.steps,
        record.attempts,
        job.gateway.complete.await_args_list,
        strict=True,
    ):
        verified = verified_batch_step(batched, record, step, reviews)
        assert verified == (attempt.review, attempt.response_id)
        reviews[step.number] = attempt.review
        assert call.args[0] == attempt.request["wire"]
        assert "human_statements" in step.inputs
        messages = attempt.request["wire"]["messages"]
        assert RULE in messages[0]["content"]
        user = json.loads(messages[-1]["content"])
        assert_scoped(user["question"], replies, batched.sources[step.question])
        for item in replies.update_context["human_replies"]:
            assert (item["reply"]["body"] in encoded(user).decode()) == (
                item["reply"]["target"]["question_id"] == str(step.question_id)
            )
    assert {s.phase for s in record.claim.plan.steps} == {
        "packet",
        "synthesis",
        "whole",
    }


@pytest.mark.asyncio
async def test_same_text_new_origin_cannot_reuse_a_packet(batched, current, job):
    await job.run()
    record = await job.read()
    assert all(d.reuse for d in compare(current, batched, record))
    source = current.sources[record.claim.plan.steps[0].question]
    source["human_replies"][0]["reply_id"] = str(uuid4())
    assert all(
        d.reason == "context_changed" and not d.reuse
        for d in compare(current, batched, record)
    )


def test_assessment_projection_keeps_source_without_exposing_version_links():
    from app.socai2.baseline_model_view import candidates
    from app.socai2.case_input_text import project_context
    from app.socai2.runtime_policy import load_policy
    from test_socai2_case_model_boundary import POLICY

    config = load_policy(POLICY).case_io.config
    ref = {"type": "artifact", "source_path": "$.current_assessment"}
    old = {
        "origin": "model",
        "revision": 1,
        "id": str(uuid4()),
        "conclusion": uuid4().hex,
    }
    added = {**old, "human_verdict": None, "previous_assessment_id": None}
    assert project_context(ref, added, config, []) == project_context(
        ref, old, config, []
    )
    manual = {
        **added,
        "origin": "human",
        "previous_assessment_id": old["id"],
        "human_verdict": uuid4().hex,
    }
    projected = project_context(ref, manual, config, [])
    assert projected["human_verdict"] == manual["human_verdict"]
    assert projected["origin"] == "human" and "previous_assessment_id" not in projected
    assert manual["previous_assessment_id"] == old["id"]
    assert "human_verdict" not in project_context(
        ref, {**manual, "origin": "model"}, config, []
    )
    frozen = SimpleNamespace(
        case={},
        tasks={},
        alerts={},
        incidents={},
        adopted_task_revisions={},
        current_assessment=manual,
        citation_roles={
            "$.case": "source_label",
            "$.current_assessment": "prior_analysis",
        },
    )
    item = next(
        r
        for r in candidates(frozen, uuid4(), [])
        if r["ref"]["source_path"] == "$.current_assessment"
    )
    assert "previous_assessment_id" not in item["value"]
    assert item["original"] == manual


@pytest.mark.asyncio
async def test_same_material_across_reply_boundaries(
    assemble, history, setup, monkeypatch
):
    """Keep the same original members, counterevidence, paths and packet allowance."""
    from copy import deepcopy
    from hashlib import sha512
    from pathlib import Path

    from app.socai2.investigation_context import load_profile
    from app.socai2.investigation_context_contracts import PreparedContext
    from app.socai2.investigation_context_packets import ContextWork

    base, _ = await assemble()
    (q,) = base.state.questions
    raw = deepcopy(base.materials)
    paths = list(base.profile.observation_paths)
    modules = [{"sha512": sha512(uuid4().bytes).hexdigest()} for _ in range(154)]
    raw[min(raw)].setdefault("raw_json", {}).setdefault("process", {})["modules"] = (
        modules
    )
    paths += [f"/raw_json/process/modules/{n}/sha512" for n in range(len(modules))]
    profile = load_profile(
        Path(__file__).resolve().parents[3]
        / "deploy/local-investigation/investigation-memory-context.json"
    )
    profile = profile.model_copy(
        update={"observation_paths": paths, "use_history": False}
    )
    recorded, actual = [], []
    for length in (0, 16, 620):
        entries = []
        if length:
            entries.append(
                {
                    "reason": "question",
                    "version_status": "current",
                    "reply": {
                        "reply_id": str(uuid4()),
                        "created_at": base.context.captured_at.isoformat(),
                        "target": {
                            "kind": "question",
                            "version": q.version,
                            "question_id": str(q.question_id),
                        },
                        "body": uuid4().hex * length,
                    },
                }
            )
        source = base.context.model_copy(
            update={"update_context": {"human_replies": entries} if entries else {}}
        )
        work = ContextWork(
            history,
            history.tenant,
            base.state,
            source,
            base.selections.values(),
            raw,
            profile,
        )
        numbers = work.plan(await work.required(), await work.recall())
        for n in numbers:
            work.render(n)
        packets = work.finish(numbers)
        assert len(packets) == 2 and not work.gaps
        saved = PreparedContext(
            artifact_id=uuid4(),
            case_id=base.state.case_id,
            run_id=q.origin.run_id,
            context_artifact_id=q.origin.context_artifact_id,
            sequence=base.state.sequence,
            scope_revision=1,
            actor_id=q.origin.actor_id,
            captured_at=source.captured_at,
            profile=profile,
            mode="batched",
            coverage="complete",
            sources=work.sources,
            packets=packets,
            gaps=[],
            history=work.history,
        )
        with monkeypatch.context() as local:
            setup.client.complete.reset_mock()
            analysis = job.__wrapped__(saved, history, setup, local)
            receipt = await analysis.run()
            stored = await analysis.read()
            assert receipt == stored.receipt and receipt.delivery == "complete"
            assert setup.client.complete.await_count == len(stored.attempts) == 3
        plan = stored.claim.plan
        reviews, seen = {}, []
        for step, part in zip(plan.steps, stored.attempts, strict=True):
            assert verified_batch_step(saved, stored, step, reviews) == (
                part.review,
                part.response_id,
            )
            reviews[step.number] = part.review
            visible = json.loads(part.request["wire"]["messages"][1]["content"])[
                "question"
            ]
            seen.append("human_statements" in visible)
        recorded.append(plan)
        actual.append(seen)
        if length:
            (row,) = saved.sources[plan.steps[0].question]["human_replies"]
            assert row["reply_id"] == entries[0]["reply"]["reply_id"]
            assert [n in row["packets"] for n in numbers] == seen[:2]
            if length == 620:
                assert row["deferred"] and row["deferred_reason"] == "packet_budget"
                assert row["deferred"] == [1] and row["packets"] == [2]
    plain, adjusted, full = recorded
    assert plain.mapping == full.mapping
    assert [s.field_refs for s in plain.steps] == [s.field_refs for s in full.steps]
    assert plain.steps[0].field_refs != adjusted.steps[0].field_refs
    assert plain.steps[-1].field_refs == adjusted.steps[-1].field_refs
    assert any("counter" in f["uses"] for f in plain.mapping.values())

    def original(plan):
        return {
            ref: {k: v for k, v in data.items() if k != "packet_number"}
            for ref, data in plan.mapping.items()
        }

    assert original(plain) == original(adjusted)
    assert actual == [[False] * 3, [True] * 3, [False, True, True]]
