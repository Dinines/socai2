"""Contract-only advice checks. No external data, database, model, or action service."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app.socai2.response_advice import (
    AdviceAnswer,
    AdviceContext,
    AdviceSource,
    ResponseAdvice,
    assemble,
)
from app.socai2.response_advice_catalog import (
    RULES,
    VERSION,
    Action,
    Category,
    Fact,
    Subject,
    TargetType,
)
from app.socai2.response_advice_schema import catalogue, schema

NOW = datetime.now(UTC)
READ = Draft202012Validator(schema(model=False))
WRITE = Draft202012Validator(schema(model=True))
DOCS = Path(__file__).resolve().parents[3] / "docs" / "integration"


def context(subject="case", action="verify_activity", **changes):
    code = RULES[action]
    kind = code.targets[0]
    if kind in get_args(Subject):
        kind = subject
    sid, member = uuid4(), uuid4()
    members = [] if subject == "alert" else [member]
    data = {
        "source": {
            "subject_type": subject,
            "subject_id": sid,
            "run_id": uuid4(),
            "result_id": uuid4(),
            "material_revision": 1 if subject == "alert" else None,
            "diagnosis_revision": 1 if subject == "incident" else None,
            "scope_revision": 0 if subject == "case" else None,
            "assessment_id": uuid4() if subject == "case" else None,
            "assessment_revision": 1 if subject == "case" else None,
        },
        "verdict": "benign"
        if action == "no_intervention"
        else "true_positive"
        if subject == "alert"
        else "malicious",
        "members": members,
        "evidence": {
            "E1": {"ref": str(uuid4()), "role": "observation"},
            "E2": {"ref": str(uuid4()), "role": "source_label"},
            "E3": {"ref": str(uuid4()), "role": "human_statement"},
        },
        "targets": {
            "T": {
                "ref": str(sid) if kind == subject else str(uuid4()),
                "target_type": kind,
                "confirmed": True,
                "facts": [*code.required, *code.one_of[:1]],
                "member_refs": members,
                "evidence_ids": ["E1", "E2"],
            }
        },
        "knowledge": {"K": str(uuid4())},
        "playbooks": {"P": str(uuid4())},
    }
    data.update(changes)
    return AdviceContext.model_validate(data)


def choice(action="verify_activity", **changes):
    data = {
        "action_type": action,
        "target_id": "T",
        "evidence_ids": ["E1"],
        "knowledge_ids": ["K"],
        "playbook_ids": ["P"],
        "priority": "high",
        "risk_level": "unknown",
        "instruction": "instruction",
        "timing": "timing",
        "reason": "reason",
        "preconditions": ["condition"],
        "business_impact": "impact",
        "limitations": [],
        "verification": "verification",
        "escalation_condition": "condition",
        "observation_minutes": 15 if action == "monitor_activity" else None,
    }
    return {**data, **changes}


def answer(*items):
    return AdviceAnswer.model_validate({"items": list(items)})


def test_contracts_are_in_sync():
    assert set(RULES) == set(get_args(Action)) and len(RULES) == 20
    assert {r.category for r in RULES.values()} == set(get_args(Category))
    for rule in RULES.values():
        assert set(rule.targets) <= set(get_args(TargetType))
        assert set(rule.required + rule.one_of) <= set(get_args(Fact))
    for name, document in (("catalog", catalogue()), ("delivery", READ.schema)):
        assert json.loads((DOCS / f"response-advice.{name}.json").read_text()) == document
    for validator in (READ, WRITE):
        validator.check_schema(validator.schema)


@pytest.mark.parametrize("subject", get_args(Subject))
@pytest.mark.parametrize("action", RULES)
def test_frozen_choices_and_delivery_round_trip(subject, action, tmp_path):
    ctx = context(subject, action)
    assert action in ctx.choices()["T"]
    selected = answer(choice(action))
    WRITE.validate(selected.model_dump(mode="json"))
    advice = assemble(ctx, selected, NOW)
    file = tmp_path / "contract.json"
    file.write_text(advice.model_dump_json())
    READ.validate(json.loads(file.read_text()))
    loaded = ResponseAdvice.model_validate_json(file.read_bytes())
    assert loaded == advice == assemble(ctx, selected, NOW)
    assert loaded.status == "complete" and loaded.subject_type == subject
    (item,) = loaded.items
    assert item.category == RULES[action].category and item.intent == RULES[action].intent
    assert item.target_ref == ctx.targets["T"].ref
    assert set(item.member_refs) == ctx.members
    assert item.evidence_refs == (ctx.evidence["E1"].ref,)
    assert item.knowledge_refs == (ctx.knowledge["K"],) and item.playbook_refs == (ctx.playbooks["P"],)


@pytest.mark.parametrize("action", RULES)
def test_candidate_requirements(action):
    ctx = context("incident", action)
    raw = ctx.model_dump()
    raw["targets"]["T"]["facts"] = []
    missing = AdviceContext.model_validate(raw)
    if RULES[action].required or RULES[action].one_of:
        assert action not in missing.choices().get("T", [])
        with pytest.raises(ValueError):
            assemble(missing, answer(choice(action)), NOW)
    if RULES[action].intervention:
        for verdict in ("benign", "needs_review", "false_positive", None):
            assert action not in context("incident", action, verdict=verdict).choices().get("T", [])
        with pytest.raises(ValueError, match="direct observation"):
            assemble(ctx, answer(choice(action, evidence_ids=["E2"])), NOW)
        with pytest.raises(ValidationError):
            answer(choice(action, preconditions=[]))


@pytest.mark.parametrize(
    "change",
    [
        {"action_type": "manual_task"},
        {"action_type": "execute"},
        {"execution_mode": "manual"},
        {"parameters": {}},
        {"category": "network"},
        {"id": str(uuid4())},
        {"instruction": "  "},
        {"evidence_ids": []},
        {"observation_minutes": True},
        {"priority": "critical"},
        {"risk_level": "urgent"},
    ],
)
def test_reject_untrusted_model_fields(change):
    with pytest.raises(ValidationError):
        answer({**choice(), **change})


@pytest.mark.parametrize(
    "change",
    [
        {"target_id": "other"},
        {"evidence_ids": ["E3"]},
        {"evidence_ids": ["E1", "E1"]},
        {"knowledge_ids": ["E1"]},
        {"playbook_ids": ["K"]},
        {"action_type": "block_indicator"},
    ],
)
def test_never_promote_the_second_item(change):
    with pytest.raises(ValueError):
        assemble(context(), answer({**choice(), **change}, choice()), NOW)


def test_monitoring_only_and_no_intervention():
    for action in ("monitor_activity", "no_intervention"):
        with pytest.raises(ValidationError):
            answer(choice(action, escalation_condition=None))
    for minutes in (0, None, False):
        with pytest.raises(ValidationError):
            answer(choice("monitor_activity", observation_minutes=minutes))
    ctx = context("alert", "verify_activity", verdict="false_positive")
    with pytest.raises(ValueError, match="contradictory"):
        assemble(ctx, answer(choice("no_intervention"), choice()), NOW)
    unknown = context("alert", verdict=None)
    assert unknown.choices() == {"T": ["verify_activity"]}


def test_original_identity_and_scope():
    for subject, field in (
        ("alert", "material_revision"),
        ("incident", "diagnosis_revision"),
        ("case", "assessment_revision"),
    ):
        ctx = context(subject)
        raw = ctx.model_dump()
        raw["source"][field] = 0
        with pytest.raises(ValidationError):
            AdviceContext.model_validate(raw)
        raw = ctx.model_dump()
        raw["targets"]["T"]["member_refs"] = [uuid4()]
        with pytest.raises(ValidationError):
            AdviceContext.model_validate(raw)
        raw = ctx.model_dump()
        raw["targets"]["T"]["target_type"] = "case" if subject != "case" else "alert"
        with pytest.raises(ValidationError):
            AdviceContext.model_validate(raw)
    case = context().source
    human = AdviceSource.model_validate({**case.model_dump(), "run_id": None, "result_id": None})
    assert human.scope_revision == 0 and human.item_id(1) != case.item_id(1)
    with pytest.raises(ValidationError):
        AdviceSource.model_validate({**case.model_dump(), "run_id": None})


def test_ordered_delivery_and_status():
    ctx = context()
    raw = ctx.model_dump()
    raw["targets"]["T"]["facts"] = ["question", "signal", "scope", "acceptance_criteria"]
    ctx = AdviceContext.model_validate(raw)
    options = [choice(), choice("monitor_activity"), choice("create_ticket")]
    advice = assemble(ctx, answer(*options), NOW, incomplete_scope=True)
    assert advice.status == "partial" and [i.sequence for i in advice.items] == [1, 2, 3]
    READ.validate(advice.model_dump(mode="json"))
    for items in ([], options * 2):
        with pytest.raises(ValidationError):
            answer(*items)
    with pytest.raises(ValueError):
        assemble(ctx, answer(choice(), choice()), NOW)
    missing = ResponseAdvice(
        **ctx.source.model_dump(),
        schema_version=VERSION,
        status="unavailable",
        generated_at=None,
        items=(),
        gaps=("generation_failed",),
    )
    READ.validate(missing.model_dump(mode="json"))
    for field, value in (
        ("id", str(uuid4())),
        ("sequence", 3),
        ("category", "identity"),
        ("target_type", "process"),
    ):
        data = advice.model_dump(mode="json")
        data["items"][0][field] = value
        with pytest.raises(ValidationError):
            ResponseAdvice.model_validate(data)
        if field in {"category", "target_type"}:
            assert not READ.is_valid(data)


def test_dedicated_session_uses_only_source_candidates():
    from app.socai2.response_advice_schema import answer_schema

    ctx = context("alert", "isolate_endpoint")
    raw = ctx.model_dump()
    raw["targets"]["S"] = dict(
        raw["targets"]["T"],
        ref=str(uuid4()),
        target_type="observation",
        facts=["question"],
        evidence_ids=["E3"],
    )
    ctx = AdviceContext.model_validate(raw)
    view = answer_schema(ctx)
    Draft202012Validator.check_schema(view)
    check = Draft202012Validator(view)
    assert ctx.targets["T"].ref not in json.dumps(view)
    assert check.is_valid({"items": [choice("isolate_endpoint")]})
    assert check.is_valid({"items": [choice(target_id="S", evidence_ids=["E3"])]})
    for item in (
        choice("isolate_endpoint", target_id="S", evidence_ids=["E3"]),
        choice("isolate_endpoint", evidence_ids=["E2"]),
        choice("isolate_endpoint", knowledge_ids=["not-in-scope"]),
        choice("isolate_endpoint", knowledge_ids=["K", "K"]),
        choice("isolate_endpoint", playbook_ids=["P", "P"]),
        choice("isolate_endpoint", target_id="other"),
        choice("isolate_endpoint", evidence_ids=["E3"]),
    ):
        assert not check.is_valid({"items": [item]})
    assert answer_schema(context("incident", targets={})) is None


@pytest.mark.parametrize("subject", get_args(Subject))
def test_schema_rejects_revision_and_sequence_mixups(subject):
    for other in set(get_args(Subject)) - {subject}:
        data = assemble(context(subject), answer(choice()), NOW).model_dump(mode="json")
        data["items"][0]["target_type"] = other
        assert not READ.is_valid(data)
    data = assemble(context(subject), answer(choice()), NOW).model_dump(mode="json")
    data["result_id"] = None
    assert not READ.is_valid(data)
    data["run_id"] = None
    assert READ.is_valid(data) == (subject == "case")
    data = assemble(context(subject), answer(choice()), NOW).model_dump(mode="json")
    data["items"][0]["sequence"] = 2
    assert not READ.is_valid(data)
    data["items"][0]["sequence"] = 1
    data["scope_revision"] = None if subject == "case" else 0
    assert not READ.is_valid(data)
