"""Construct true disjoint views from the shared synthetic frozen answer fixture."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.investigation_answer_review import PRIOR_DIRECTION
from app.socai2.investigation_batch_projection import (
    plan_batches,
    prepare_batch,
    review_batch,
)
from app.socai2.investigation_context_contracts import ContextPacket
from jsonschema import Draft202012Validator
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_answers import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_answers import history as history  # noqa: PLC0414
from test_socai2_investigation_answers import profile as profile  # noqa: PLC0414


def split_context(context, *, split=True):
    """The first question can include two leaves of one alert in different packets."""
    copy = context.model_copy(deep=True)
    original = copy.packets[0].view
    packets = []
    for index, question in enumerate(original["questions"]):
        q = question["ref"]
        items = [m for m in original["materials"] if m["question"] == q]
        cards = [h for h in original["history"] if h["question"] == q]
        groups = [items]
        if split and index == 0:
            head = next(
                m
                for m in items
                if len(m["fields"]) > 1 and "support" in m["fields"][0]["uses"]
            )
            tail = deepcopy(head)
            head["fields"], tail["fields"] = head["fields"][:1], tail["fields"][1:]
            tail["ref"] = f"m{len(original['materials']) + 1}"
            source = copy.sources[head["ref"]]
            for part in (head, tail):
                paths = [f["path"] for f in part["fields"]]
                copy.sources[part["ref"]] = {
                    **source,
                    "paths": paths,
                    "uses": {k: v for k, v in source["uses"].items() if k in paths},
                    "citations": [v for v in source["citations"] if v["path"] in paths],
                }
            groups = [[head], [tail, *[m for m in items if m is not head]]]
        for group in groups:
            local = []
            for card in list(cards):
                alerts = set(card["alerts"]) & {m["alert"] for m in group}
                if alerts:
                    local.append({**card, "alerts": sorted(alerts)})
                    cards.remove(card)
            view = {
                "questions": [deepcopy(question)],
                "materials": group,
                "history": local,
            }
            packets.append(
                ContextPacket(
                    number=len(packets) + 1, bytes_used=len(encoded(view)), view=view
                )
            )
    return copy.model_copy(update={"packets": packets, "mode": "batched"})


@pytest.fixture
def batched(context):
    return split_context(context)


def response_for(plan, step):
    row = {"gaps": [uuid4().hex]}
    if step.phase != "synthesis":
        checks = {}
        for ref in step.field_refs:
            direction = next(
                (
                    PRIOR_DIRECTION[u]
                    for u in plan.mapping[ref]["uses"]
                    if u in PRIOR_DIRECTION
                ),
                "context",
            )
            checks[ref] = {"direction": direction, "reason": uuid4().hex}
        row["checks"] = checks
    if step.phase == "packet":
        row["finding"] = uuid4().hex
    else:
        row.update(
            verdict="unresolved",
            answer=uuid4().hex,
            change_reason=uuid4().hex,
            next_step=uuid4().hex,
        )
    if step.phase == "synthesis":
        refs = [
            next(
                ref
                for ref in step.field_refs
                if plan.mapping[ref]["packet_number"] == n
            )
            for n in step.packet_numbers
        ]
        row["relations"] = [
            {"refs": refs, "finding": "conflicting", "reason": uuid4().hex}
        ]
    return {step.question: row}


def test_plan_and_replay_preserve_each_leaf_and_packet_history(batched):
    plan = plan_batches(batched)
    assert [s.phase for s in plan.steps] == ["packet", "packet", "synthesis", "whole"]
    reviews = {}
    for step in plan.steps:
        messages, schema = prepare_batch(batched, plan, step, reviews)
        view = json.loads(messages[1]["content"])
        assert view["question"]["ref"] == step.question
        response = response_for(plan, step)
        Draft202012Validator(schema).validate(response)
        review = review_batch(json.dumps(response), plan, step, reviews)
        assert not review.issues
        if step.phase == "packet":
            assert review.answer is None and review.finding and not review.relations
            assert {m["ref"] for m in view["history"]} == {
                m["ref"]
                for m in batched.packets[step.packet_numbers[0] - 1].view["history"]
            }
        elif step.phase == "synthesis":
            assert "history" not in view and len(view["packets"]) == 2
            assert review.answer.checks == [
                c for prior in reviews.values() for c in prior.checks
            ]
            assert all(review.relations[0].refs)
        else:
            assert review.answer is not None
        reviews[step.number] = review


def resize(context):
    return context.model_copy(
        update={
            "packets": [
                p.model_copy(update={"bytes_used": len(encoded(p.view))})
                for p in context.packets
            ]
        }
    )


def test_single_and_incomplete_cannot_be_relabelled(context, batched):
    for snap in [
        context,
        context.model_copy(update={"mode": "batched"}),
        batched.model_copy(update={"coverage": "partial"}),
        batched.model_copy(update={"gaps": [{"reason": uuid4().hex}]}),
    ]:
        with pytest.raises(StoreError, match="memory_batch_complete_required"):
            plan_batches(snap)


@pytest.mark.parametrize(
    "fault",
    [
        "missing_packet",
        "duplicate_packet",
        "scope",
        "question",
        "uses",
        "source",
        "alert",
        "revision",
        "missing_citation",
        "role",
        "history",
        "path",
        "cross_question",
    ],
)
def test_frozen_packet_validation_rejects_disagreement_and_missing_sources(
    batched, fault
):
    packets = batched.packets
    first = packets[0].view
    material = first["materials"][0]
    field = material["fields"][0]
    q = first["questions"][0]["ref"]
    src = batched.sources[material["ref"]]
    if fault == "missing_packet":
        packets.pop()
    elif fault == "duplicate_packet":
        packets.append(packets[-1])
    elif fault == "scope":
        batched.sources[q]["scope"]["alert_ids"].append(str(uuid4()))
    elif fault == "question":
        packets[1].view["questions"][0]["proposition"] = uuid4().hex
    elif fault == "uses":
        field["uses"] = [uuid4().hex]
    elif fault == "source":
        del batched.sources[material["ref"]]
    elif fault == "alert":
        src["alert_id"] = str(uuid4())
    elif fault == "revision":
        src["revision"] += 1
    elif fault == "missing_citation":
        src["citations"].clear()
    elif fault == "role":
        field["role"] = "historical_reference"
    elif fault == "history":
        card = next(card for packet in packets for card in packet.view["history"])
        card["role"] = "observation"
    elif fault == "path":
        src["paths"].append(field["path"])
    elif fault == "cross_question":
        material["question"] = packets[-1].view["questions"][0]["ref"]
    with pytest.raises(StoreError):
        plan_batches(resize(batched))


def test_two_complete_questions_need_no_synthesis(context):
    separate = split_context(context, split=False)
    plan = plan_batches(separate)
    assert [step.phase for step in plan.steps] == ["whole", "whole"]
    for step in plan.steps:
        messages, schema = prepare_batch(separate, plan, step, {})
        user = json.loads(messages[1]["content"])
        assert user["question"]["ref"] == step.question
        assert {f["ref"] for m in user["materials"] for f in m["fields"]} == set(
            step.field_refs
        )
        assert set(schema["required"]) == {step.question}


@pytest.mark.parametrize(
    "fault",
    [
        "wrong_question",
        "no_check",
        "foreign_check",
        "duplicate",
        "history",
        "verdict",
        "foreign_reason",
        "direction",
        "malformed",
    ],
)
def test_local_failures_block_only_the_relevant_synthesis(batched, fault):
    plan = plan_batches(batched)
    packet, other, synthesis, sibling = plan.steps
    data = response_for(plan, packet)
    row = data[packet.question]
    ref = packet.field_refs[0]
    checks = row["checks"]
    if fault == "wrong_question":
        data = {sibling.question: row}
    elif fault == "no_check":
        del checks[ref]
    elif fault == "foreign_check":
        checks[other.field_refs[0]] = checks.pop(ref)
    elif fault == "history":
        key = next(key for key in batched.sources if key.startswith("h"))
        checks[key] = checks.pop(ref)
    elif fault == "verdict":
        row["verdict"] = "supported"
    elif fault == "foreign_reason":
        checks[ref]["reason"] = sibling.field_refs[0]
    elif fault == "direction":
        checks[ref]["direction"] = "unknown"
    content = json.dumps(data)
    if fault == "duplicate":
        content = "{" + content[1:-1] + "," + content[1:]
    elif fault == "malformed":
        content = uuid4().hex
    bad = review_batch(content, plan, packet, {})
    assert bad.issues and bad.answer is None
    reviews = {
        packet.number: bad,
        other.number: review_batch(
            json.dumps(response_for(plan, other)), plan, other, {}
        ),
    }
    with pytest.raises(StoreError, match="memory_batch_inputs_unavailable"):
        prepare_batch(batched, plan, synthesis, reviews)
    assert review_batch(
        json.dumps(response_for(plan, synthesis)), plan, synthesis, reviews
    ).issues
    assert review_batch(
        json.dumps(response_for(plan, sibling)), plan, sibling, reviews
    ).answer


def local_reviews(plan):
    return {
        s.number: review_batch(json.dumps(response_for(plan, s)), plan, s, {})
        for s in plan.steps
        if s.phase == "packet"
    }


@pytest.mark.parametrize(
    "fault",
    [
        "one_packet",
        "other_question",
        "duplicate",
        "foreign_reason",
        "missing_reviews",
        "forged_checks",
        "unresolved",
        "no_observation",
    ],
)
def test_no_final_answer_without_cross_packet_proof(batched, fault):
    plan = plan_batches(batched)
    left, right, step, sibling = plan.steps
    reviews = local_reviews(plan)
    data = response_for(plan, step)
    answer = data[step.question]
    link = answer["relations"][0]
    if fault == "one_packet":
        link["refs"] = right.field_refs[:2]
    elif fault == "other_question":
        link["refs"].append(sibling.field_refs[0])
    elif fault == "duplicate":
        link["refs"].append(link["refs"][0])
    elif fault == "foreign_reason":
        link["reason"] = sibling.field_refs[0]
    elif fault == "missing_reviews":
        del reviews[left.number]
    elif fault == "forged_checks":
        answer["checks"] = {}
    elif fault == "unresolved":
        answer["next_step"] = None
    elif fault == "no_observation":
        for item in plan.mapping.values():
            item["role"] = "source_label"
        answer["verdict"] = "supported"
    result = review_batch(json.dumps(data), plan, step, reviews)
    assert result.issues and result.answer is None


def test_synthesis_keeps_originals_for_proof_unknown_and_named_gaps(batched):
    plan = plan_batches(batched)
    left, right, step, _ = plan.steps
    originals = {}
    for local in (left, right):
        messages, _ = prepare_batch(batched, plan, local, {})
        user = json.loads(messages[1]["content"])
        for material in user["materials"]:
            for field in material["fields"]:
                originals[field["ref"]] = field["value"]
    reviews = local_reviews(plan)
    untouched = [
        c for c in reviews[right.number].checks if not plan.mapping[c.ref]["uses"]
    ]
    chosen = untouched[0]
    checks = reviews[right.number].checks
    checks[checks.index(chosen)] = chosen.model_copy(update={"direction": "unknown"})
    refs = [c.ref for c in untouched]
    if len(refs) > 2:
        reviews[right.number].gaps.append(refs[1])
    before = batched.model_dump_json()
    messages, _ = prepare_batch(batched, plan, step, reviews)
    assert batched.model_dump_json() == before
    user = json.loads(messages[1]["content"])
    assert "history" not in user and len(user["packets"]) == 2
    omitted = set()
    for local, packet in zip(reviews.values(), user["packets"], strict=True):
        assert packet["finding"] == local.finding and packet["gaps"] == local.gaps
        for material in packet["materials"]:
            for field in material["fields"]:
                ref = field["ref"]
                if "value" in field:
                    assert field["value"] == originals[ref]
                else:
                    omitted.add(ref)
                    assert field["direction"] == "context" and not field["uses"]
    assert omitted and chosen.ref not in omitted
    if len(refs) > 2:
        assert refs[1] not in omitted


def test_new_member_normal_context_preserves_the_actual_value(batched):
    view = batched.packets[1].view
    new = next(m for m in view["materials"] if not any(f["uses"] for f in m["fields"]))
    new["new_alert_pending"] = True
    batched.sources[new["ref"]]["inflow_sequence"] = batched.sequence
    batched.sources[new["question"]]["pending_inflow_sequences"] = [batched.sequence]
    frozen = resize(batched)
    plan = plan_batches(frozen)
    messages, _ = prepare_batch(frozen, plan, plan.steps[2], local_reviews(plan))
    packets = json.loads(messages[1]["content"])["packets"]
    member = next(m for m in packets[1]["materials"] if m.get("new_alert_pending"))
    assert [item["value"] for item in member["fields"]] == [
        f["value"] for f in new["fields"]
    ]


def test_two_packet_relation_cannot_hide_a_third_unexamined_packet(batched):
    first, second, last = batched.packets
    member = next(m for m in second.view["materials"] if len(m["fields"]) > 1)
    tail = deepcopy(member)
    tail["fields"] = [member["fields"].pop()]
    tail["ref"] = f"m{len([k for k in batched.sources if k.startswith('m')]) + 1}"
    source = batched.sources[member["ref"]]
    for part in (member, tail):
        paths = [f["path"] for f in part["fields"]]
        batched.sources[part["ref"]] = {
            **source,
            "paths": paths,
            "uses": {k: v for k, v in source["uses"].items() if k in paths},
            "citations": [v for v in source["citations"] if v["path"] in paths],
        }
    extra = ContextPacket(
        number=3,
        bytes_used=1,
        view={
            "questions": second.view["questions"],
            "materials": [tail],
            "history": [],
        },
    )
    frozen = resize(
        batched.model_copy(
            update={
                "packets": [first, second, extra, last.model_copy(update={"number": 4})]
            }
        )
    )
    plan = plan_batches(frozen)
    step = plan.steps[3]
    assert step.phase == "synthesis" and len(step.packet_numbers) == 3
    answers = local_reviews(plan)
    data = response_for(plan, step)
    assert review_batch(json.dumps(data), plan, step, answers).answer
    data[step.question]["relations"][0]["refs"].pop()
    result = review_batch(json.dumps(data), plan, step, answers)
    assert "invalid_relations" in result.issues and result.answer is None
