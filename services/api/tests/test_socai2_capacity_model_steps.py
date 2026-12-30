"""Exercise the current Case model wire, reservation and receipts without a provider."""
import json
from uuid import uuid4

import pytest
from app.models import socai2 as models
from app.socai2 import case_followup_input as inputs
from app.socai2 import case_followup_output as outputs
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_capacity import final_reservation
from app.socai2.baseline_contracts import FULL_EXECUTOR_VERSION
from app.socai2.baseline_reasoning import ModelSteps
from app.socai2.baseline_store import digest
from app.socai2.model_errors import ModelCallError
from app.socai2.model_protocol import prepare_request
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_delivery import VERSION
from socai2_test_model_view import synthetic_measure
from test_socai2_case_followup_boundary import configured, fixture, sample
from test_socai2_model_input_guard import Ledger

__all__ = ["configured", "sample"]


@pytest.mark.asyncio
@pytest.mark.parametrize("protocol", ["chat_completions", "deepseek_responses"])
@pytest.mark.parametrize("outcome", ["complete", "incomplete", "unknown_usage", "unknown_transport"])
async def test_shared_call_path_dispatches_two_deep_and_final_exact_wire_with_reserved_time(
        protocol, outcome, sample):
    # Use the same frozen materials as the C6 boundary tests. Replaying the old
    # November executor with no Case profile would fail before any model call.
    context, base, prior = fixture(sample)
    comparison = {"state": "initial", "result_id": None}
    prior_id = uuid4()
    final = inputs.build("C6", context, base, {}, previous=prior, prior_id=prior_id,
                         extra={"comparison": comparison})
    final_format = outputs.final_format(final, context, comparison)
    policy = active_policy()
    ledger = Ledger("case", FULL_EXECUTOR_VERSION)
    run = ledger.run
    run["limits"] = policy.case.limits(ledger.clock, FULL_EXECUTOR_VERSION).model_dump(mode="json")
    steps, artifacts = models.RunSteps.__table__, models.Artifacts.__table__

    def rows(kind):
        return [row["content_json"] for row in ledger.tables[artifacts.name] if row["kind"] == kind]

    def step(stage, **kwargs):
        return ledger.put(steps, {"id": uuid4(), "run_id": run["id"], "tenant_id": ledger.tenant_id,
            "seq": len(ledger.tables.get(steps.name, [])) + 1, "stage_code": stage, **kwargs})

    class Gateway:
        provider, model, schema_profile = protocol, "deepseek-flash", "standard"
        measure = staticmethod(synthetic_measure)

        async def configure(self, *_):
            return True

        async def complete(self, body, timeout):
            assert body == rows("model_request")[-1]["payload"]["body"]
            assert 0 < timeout <= policy.case.deadline_seconds - (
                0 if owner["stage_code"] == "C6" else policy.final_reserve_seconds)
            if outcome == "unknown_transport":
                raise ModelCallError({"http_status": None, "fields": {}, "body_state": "unavailable",
                                      "exception_type": "ReadTimeout"})
            incomplete = outcome == "incomplete"
            content = '{"synthetic":' if incomplete else '{"synthetic":true}'
            if protocol == "deepseek_responses":
                reply = {"object": "response", "id": "substitute", "error": None,
                    "status": "incomplete" if incomplete else "completed",
                    "output": [{"type": "message", "role": "assistant", "status": "completed",
                                "content": [{"type": "output_text", "text": content}]}],
                    "usage": {"input_tokens": 500, "output_tokens": 500, "total_tokens": 1000}}
            else:
                reply = {"choices": [{"finish_reason": "length" if incomplete else "stop",
                                      "message": {"content": content}}],
                         "usage": {"prompt_tokens": 500, "completion_tokens": 500, "total_tokens": 1000}}
            if outcome == "unknown_usage":
                reply.pop("usage")
            return reply

    class Calls(ModelSteps):
        async def locked(self, *_):
            return run

    gateway = Gateway()
    caller = Calls(ledger, "synthetic-model-step-test")
    plan = step("C1.executor", kind="stage", state="completed")
    plan["output_artifact_id"] = await caller.save(ledger, run, plan["id"],
        {"final_reservation": final_reservation(gateway, context)}, "source_snapshot")
    # A prior model charge must have a real request artifact for budget accounting.
    initial = step("C3", kind="model", state="completed", usage={"usage_state": "reported", "total_tokens": 1000})
    initial["input_artifact_id"] = await caller.save(ledger, run, initial["id"],
        {"payload": {"body": {"messages": base["messages"]}}}, "model_request")

    await ledger.save_input_artifact(run["case_id"], run["id"], prior_id, prior, kind="source_snapshot",
        schema=caller.schema, captured_at=ledger.clock, refs=[], actor_id=None, step_id=initial["id"])

    def parse(text):
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AnalysisRejected("model_response_not_complete") from exc

    calls = []
    if outcome == "complete":
        for question in context.questions[:2]:
            deep = inputs.build("Deep", context, base, {}, previous=prior, prior_id=prior_id, question_id=question.id)
            calls.append(("C4.deep", deep, outputs.deep_format(deep)))
    calls.append(("C6", final, final_format))
    for stage, prepared, output in calls:
        owner = step(stage, kind="stage", state="running")
        prepared["input_artifact_ids"] = [str(prior_id)]
        value, reason, model_id, response_id = await caller.call(
            ledger.tenant_id, run["case_id"], run["id"], owner["id"], stage, prepared, gateway,
            parse, output_format=output)
        owner["state"] = "completed"
        assert model_id and response_id
        if outcome == "complete":
            assert value == {"synthetic": True} and reason is None

    attempts = [s for s in ledger.tables[steps.name] if s["kind"] == "model"]
    requests = [r["payload"] for r in rows("model_request")[1:]]
    assert len(requests) == len(rows("model_response")) == len(calls)
    assert len(attempts) == 1 + len(calls)
    assert all(r["reserved_token_upper_bound"] == r["token_measurement"]["reserved_total_tokens"]
               and digest(r["body"]) == r["token_measurement"]["body_sha256"] for r in requests)
    assert requests[-1]["body"] == prepare_request(gateway, {"model": gateway.model, "messages": final["messages"],
        "max_tokens": policy.model.output_tokens["C6"], "temperature": 0, "response_format": final_format})
    if outcome == "complete":
        assert len(attempts) == 4 and [s["usage"]["total_tokens"] for s in attempts] == [1000] * 4
        assert [r["usage"]["total_tokens"] for r in rows("model_response")] == [1000] * 3
    elif outcome == "unknown_transport":
        assert value is None and reason == "call_timeout" and attempts[-1]["state"] == "unknown"
        receipt, = [row for row in rows("source_snapshot") if row.get("schema_version") == VERSION]
        assert receipt["execution"]["local_state"] == "ended" and not receipt["execution"]["retry_allowed"]
        assert not receipt["use"]["adoption_eligible"]
    elif outcome == "incomplete":
        assert value is None and reason == "model_response_not_complete"
    else:
        # Missing metering is independent of whether the visible body could be parsed.
        assert attempts[-1]["usage"]["total_tokens"] is None
        assert attempts[-1]["error"]["usage_issue"] == "model_usage_unknown_or_inconsistent"
        assert rows("model_response")[-1]["payload"]["usage_issue"] == "model_usage_unknown_or_inconsistent"
