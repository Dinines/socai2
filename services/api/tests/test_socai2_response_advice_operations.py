"""Machine-readable steps stay linked to the public advice without parsing text."""

import json

import pytest
from pydantic import ValidationError
from test_socai2_response_advice import DOCS, NOW, answer, choice, context

from app.socai2.response_advice import AdviceContext, assemble
from app.socai2.response_advice_operations import OperationPlan, bind_operations


def test_operation_sequence_and_frozen_monitoring_signal():
    data = context("incident").model_dump()
    data["targets"]["T"].update(facts=["question", "signal"], signal_ids=["E1"])
    ctx = AdviceContext.model_validate(data)
    reply = answer(choice(), choice("monitor_activity", observation_minutes=30))
    advice = assemble(ctx, reply, NOW)
    plan = bind_operations(ctx, reply, advice)
    verify, monitor = plan.operations
    assert (
        verify.operation_id == advice.items[0].id
        and monitor.operation_id == advice.items[1].id
    )
    assert monitor.member_refs == verify.member_refs and monitor.member_refs
    assert monitor.signal_refs == (ctx.evidence["E1"].ref,)
    assert monitor.observation_minutes == 30 and monitor.escalation_condition
    assert OperationPlan.model_validate_json(plan.model_dump_json()) == plan
    assert (
        json.loads((DOCS / "response-advice.operations.json").read_text())
        == OperationPlan.model_json_schema()
    )
    data["targets"]["T"]["signal_ids"] = ["E2"]
    with pytest.raises(ValidationError):
        AdviceContext.model_validate(data)
    data["targets"]["T"]["signal_ids"] = []
    with pytest.raises(ValueError, match="cited signal"):
        bind_operations(AdviceContext.model_validate(data), reply, advice)


def test_no_intervention_cannot_be_dispatched():
    ctx = context("alert", "no_intervention")
    reply = answer(choice("no_intervention"))
    plan = bind_operations(ctx, reply, assemble(ctx, reply, NOW))
    (review,) = plan.operations
    assert review.manual_review_only is True and review.reopen_condition
    with pytest.raises(ValidationError):
        type(review).model_validate(
            {**review.model_dump(), "manual_review_only": False}
        )


def test_terminal_inspection_uses_only_original_observations():
    ctx = context("incident", "inspect_asset")
    reply = answer(choice("inspect_asset"))
    plan = bind_operations(ctx, reply, assemble(ctx, reply, NOW))
    (inspection,) = plan.operations
    assert inspection.asset_refs == (ctx.evidence["E1"].ref,)
    assert inspection.target_ref == ctx.targets["T"].ref
    with pytest.raises(ValueError):
        bind_operations(
            ctx, reply, assemble(context("incident", "inspect_asset"), reply, NOW)
        )


def test_monitoring_cannot_expand_to_other_signals_or_half_an_address_pair():
    data = context("alert").model_dump()
    data["targets"]["T"].update(facts=["signal"], signal_ids=["E1", "E2"])
    data["evidence"]["E2"]["role"] = "observation"
    ctx = AdviceContext.model_validate(data)
    reply = answer(choice("monitor_activity", evidence_ids=["E1"]))
    advice = assemble(ctx, reply, NOW)
    assert bind_operations(ctx, reply, advice).operations[0].signal_refs == (
        ctx.evidence["E1"].ref,
    )
    data["targets"]["T"]["address_pair"] = ["E1", "E2"]
    with pytest.raises(ValueError, match="both endpoints"):
        bind_operations(AdviceContext.model_validate(data), reply, advice)
