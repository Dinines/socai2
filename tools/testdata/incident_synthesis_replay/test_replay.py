"""Offline contract tests. No private snapshot, model, server or database required."""
import json
import sys
from contextlib import asynccontextmanager
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_incident_direct_plan as direct
from app.socai2.baseline_analysis_model import usage
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.incident_diagnosis_executor import VERSION
from app.socai2.model_protocol import prepare_request
from test_socai2_incident_batch_synthesis import envelope
from test_socai2_incident_synthesis_compact import inputs
from test_socai2_incident_synthesis_scoped import relation_packet

from . import __main__ as cli
from . import core, transport
from .__main__ import sent_count
from .core import check_answer, compare_body
from .runtime import ReplayError
from .snapshot import Frozen

run = direct.run


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [None, 2, 3])
async def test_direct_replay_binds_prompt_before_a_final_response(tmp_path, monkeypatch, run, version):
    policy = direct.configure(tmp_path, monkeypatch)
    run["limits"] = policy.incident_diagnosis.limits(run["now"], policy.identity)
    source = direct.selected(3)
    original = await core.planner.plan_incident(source, reason=direct.TRIGGER, replay_protocol=core.DIRECT_SYNTHESIS,
                                                 replay_prompt_version=version, **run)
    assert original["reason"] is None
    receipt = original["receipt"]
    if version is None:
        assert "synthesis_prompt_version" not in receipt
    else:
        assert receipt["synthesis_prompt_version"] == version
    plan_id = uuid4()
    gateway = run["gateway"]
    steps = []
    for i, item in enumerate(original["parts"], 1):
        request = core.execution._request(
            gateway, item["body"], item["prepared"], item["measurement"], plan_id, i, False)
        raw = with_usage({"members": [
            {"alert_ref": alias, "assessment": "unknown", "state": "unresolved",
             "support": original["context"]["fields"][alias][0]["source_id"], "counterevidence": [],
             "exception": False, "gap": "context", "cross_check": "none"}
            for alias in item["prepared"]["member_aliases"].values()
        ]})
        checked = core.contract.check_part(raw, item["prepared"], i, original["context"])
        steps.append({"kind": "model", "state": "completed", "usage": usage(raw), "request": request,
                      "signed": {"raw": raw, "checked_part": checked}})
    frozen = SimpleNamespace(
        baseline={"plan": receipt, "single_reason": direct.TRIGGER}, plan_id=plan_id, steps=steps,
        request=lambda step, n, phase: step["request"], signed=lambda step, request: (None, step["signed"]),
    )
    args = {k: v for k, v in run.items() if k != "steps"}
    plan, parts = await core.recheck_parts(frozen, source, args)
    item = core.contract.prepare_synthesis(source, plan["context"], parts)
    body = core.planner.request_body(gateway, item, synthesis=True)
    assert await core.compare_baseline(frozen, gateway, plan, source, item, body, False) == (None, False)

    # Even without a saved final request, flipping the version cannot reuse the old reservation.
    if version is None:
        receipt["synthesis_prompt_version"] = 2
    else:
        del receipt["synthesis_prompt_version"]
    wrong, _ = await core.recheck_parts(frozen, source, args)
    with pytest.raises(ReplayError, match="synthesis_reservation_mismatch"):
        await core.compare_baseline(frozen, gateway, wrong, source, item, body, False)


@pytest.mark.asyncio
@pytest.mark.parametrize(("protocol", "version"), [
    *((core.DIRECT_SYNTHESIS, value) for value in (None, True, "2", 2.0, 3.0, "3", 4)),
    (core.synthesis.SCOPED_SYNTHESIS, 2), (core.synthesis.SCOPED_SYNTHESIS, 3),
])
async def test_replay_rejects_invalid_or_misplaced_prompt_version(protocol, version):
    plan = {"synthesis_protocol": protocol, "synthesis_prompt_version": version}
    frozen = SimpleNamespace(baseline={"plan": plan, "single_reason": direct.TRIGGER})
    with pytest.raises(StoreError) as invalid:
        await core.recheck_parts(frozen, {}, {})
    assert invalid.value.code == core.synthesis.PROTOCOL_ERROR

@pytest.mark.parametrize("structural", [False, True])
def test_scoped_wire_needs_this_reviews_frozen_slots(structural):
    _, _, request, _ = relation_packet(1)
    body = request["body"]
    if structural:
        body = prepare_request(SimpleNamespace(schema_profile="vllm_grammar_v1"), body, max_structure_whitespace=2)
    review = request["batch"]["review"]
    policy = SimpleNamespace(single_model_timeout_seconds=1, model=SimpleNamespace(output_tokens={"I": 1}),
                             incident_diagnosis=SimpleNamespace(max_total_tokens=1))
    measured = {"context_fits": True, "body_sha256": digest(body), "reserved_total_tokens": 1}
    rt = SimpleNamespace(model=body["model"], live=True, policy=policy, last=measured, synthesis_review=review)
    transport._check_wire(rt, body, 1)
    for invalid in ({}, dict(review, synthesis_protocol="unknown"), dict(review, private_slots={})):
        rt.synthesis_review = invalid
        with pytest.raises(ReplayError, match="synthesis_wire_invalid"):
            transport._check_wire(rt, body, 1)
    rt.synthesis_review = review
    for target in ("findings", "open_questions", "required", "member_min", "member_max", "question", "finding"):
        changed = deepcopy(body)
        fmt = changed["response_format"]
        schema = fmt["format"]["json_schema"] if structural else fmt["json_schema"]["schema"]
        if target in {"findings", "open_questions"}:
            schema["properties"][target]["items"] = {}
        elif target == "required":
            schema["required"].remove("findings")
        elif target == "question":
            schema["$defs"]["Question"]["required"].remove("source_ids")
        elif target == "finding":
            schema["$defs"]["Finding"]["anyOf"][1]["required"].remove("alert_refs")
        else:
            limit = "minItems" if target == "member_min" else "maxItems"
            schema["properties"]["members"][limit] = 1
        measured["body_sha256"] = digest(changed)
        with pytest.raises(ReplayError, match="synthesis_wire_invalid"):
            transport._check_wire(rt, changed, 1)


def test_only_explicit_system_delta_is_allowed():
    old = inputs()[-1]["body"]
    new = deepcopy(old)
    assert not compare_body(old, new, False)
    new["messages"][0]["content"] += "\n"
    with pytest.raises(ReplayError, match="synthesis_request_changed"):
        compare_body(old, new, False)
    assert compare_body(old, new, True)
    for name in ("model", "max_tokens", "response_format"):
        altered = deepcopy(new)
        altered.pop(name)
        with pytest.raises(ReplayError, match="non_prompt_change"):
            compare_body(old, altered, True)
    new["messages"][1]["content"] += "\n"
    with pytest.raises(ReplayError, match="non_prompt_change"):
        compare_body(old, new, True)


def with_usage(reply):
    return {**envelope(reply), "usage": {"prompt_tokens": 1, "completion_tokens": 0, "total_tokens": 1}}


def test_signed_findings_keep_each_direction_and_original_index():
    _, new, _, short, request = inputs()
    raw = with_usage(short)
    result = check_answer(raw, new["prepared"], uuid4(), usage(raw), request)
    assert result["checked_members"] == 3 and result["checked_relations"] == 2
    saved, = result["analysis"]["findings"]
    original, = short["findings"]
    assert saved["counterevidence_ids"]
    for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
        assert saved[key] == original[key]


@pytest.mark.parametrize("mode", ["missing_end", "direction", "missing_check", "duplicate_member", "unknown_usage"])
def test_bad_cross_checks_and_unknown_usage_never_pass(mode):
    _, new, _, short, request = inputs()
    finding, = short["findings"]
    if mode == "missing_end":
        finding["alert_refs"].pop()
    elif mode == "direction":
        finding["source_ids"].extend(finding["counterevidence_ids"])
        finding["counterevidence_ids"].clear()
    elif mode == "missing_check":
        finding["check_ids"].pop()
    elif mode == "duplicate_member":
        short["members"][1] = short["members"][0]
    raw = envelope(short) if mode == "unknown_usage" else with_usage(short)
    with pytest.raises(ReplayError):
        check_answer(raw, new["prepared"], uuid4(), usage(raw), request)


def identifier():
    return str(uuid4())


@pytest.fixture
def signed_pair():
    run = {"id": identifier(), "incident_id": identifier(), "tenant_id": identifier()}
    step_id, req_id, reply_id, check_id = (identifier() for _ in range(4))
    raw = with_usage({})
    step = {"id": step_id, "input_artifact_id": req_id, "output_artifact_id": check_id, "state": "completed",
            "error": None, "usage": usage(raw), "ended_at": True}
    request = {"batch": {"index": 1, "phase": "part"}, "reserved_token_upper_bound": 1}
    frozen = Frozen(run, {}, None, identifier(), {}, [step], {})

    def save(key, kind, **fields):
        body = {"schema_version": VERSION, "usage": usage(raw), "raw": deepcopy(raw), **fields}
        frozen.artifacts[key] = {
            "id": key, "run_id": run["id"], "tenant_id": run["tenant_id"], "incident_id": run["incident_id"],
            "kind": kind, "step_id": step_id, "material_state": "complete", "schema_version": VERSION,
            "content_json": body, "sha256": digest(body), "size_bytes": len(encoded(body)),
        }

    save(reply_id, "source_snapshot", attempt=1, artifact_role="model_original_response", request_artifact_id=req_id)
    save(check_id, "model_response", original_response_artifact_id=reply_id, checked_part={}, validation_error=None)
    return frozen, step, request, reply_id


@pytest.mark.parametrize("mode", ["wrong_run", "wrong_tenant", "wrong_step", "changed_request", "not_signed", "digest"])
def test_acknowledgement_is_bound_to_exact_previous_step(signed_pair, mode):
    frozen, step, request, reply_id = signed_pair
    assert str(frozen.signed(step, request)[0]) == reply_id
    row = frozen.artifacts[reply_id]
    if mode in {"wrong_run", "wrong_tenant", "wrong_step"}:
        row[mode.removeprefix("wrong_") + "_id"] = identifier()
    elif mode == "changed_request":
        row["content_json"]["request_artifact_id"] = identifier()
        row["sha256"] = digest(row["content_json"])
    elif mode == "not_signed":
        step["state"] = "failed"
    else:
        row["sha256"] = "0" * 64
    with pytest.raises(ReplayError):
        frozen.signed(step, request)


def test_cli_counts_only_this_invocation_and_never_guesses_on_interruption(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    assert sent_count(run) == 0
    claim = tmp_path / "live-claim.json"
    claim.write_text(json.dumps({"directory": "older"}))
    assert sent_count(run) == 0
    claim.write_text(json.dumps({"directory": run.name}))
    assert sent_count(run) is None
    transport = run / "transport.json"
    transport.write_text(json.dumps({"request_dispatched": None}))
    assert sent_count(run) is None
    transport.write_text(json.dumps({"request_dispatched": True}))
    assert sent_count(run) == 1


@pytest.mark.parametrize(("receipt", "count", "stage", "outcome"), [
    (None, 0, "unknown", "unknown"),
    ({"request_dispatched": True}, 1, "unknown", "unknown"),
    ({"request_dispatched": None, "timing": {"last_stage": "waiting_headers", "outcome": "timeout"}},
     None, "waiting_headers", "timeout"),
    ({"request_dispatched": True, "timing": {"last_stage": "body_received", "outcome": "completed"}},
     1, "body_received", "completed"),
    ({"request_dispatched": True, "timing": {"last_stage": "/private/path", "outcome": ["untrusted"]}},
     1, "unknown", "unknown"),
])
def test_failure_summary_only_projects_known_transport_enums(tmp_path, monkeypatch, capsys,
                                                             receipt, count, stage, outcome):
    run = tmp_path / "attempt"
    run.mkdir()
    if receipt:
        (run / "transport.json").write_text(json.dumps({**receipt, "details": "private"}))
    code = "gateway_timeout" if count is None else "synthesis_rejected" if count else "already_claimed"

    @asynccontextmanager
    async def session(*args, **kwargs):
        yield SimpleNamespace(directory=run)

    async def fail(*args, **kwargs):
        raise ReplayError(code)

    monkeypatch.setattr(sys, "argv", ["replay", "--live", "--profile", "/private/path"])
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(cli.os, "umask", lambda _: None)
    monkeypatch.setattr(cli.runtime, "load_profile", lambda *args, **kwargs: {})
    monkeypatch.setattr(cli.runtime, "session", session)
    monkeypatch.setattr(core, "replay", fail)
    with pytest.raises(SystemExit) as exit_result:
        cli.main()
    printed = capsys.readouterr()
    assert exit_result.value.code == 1 and not printed.out
    failure = json.loads(printed.err)
    assert failure.pop("elapsed_seconds") >= 0
    assert failure == {"status": "failed", "code": code, "receipt": run.name,
                       "new_model_requests": count, "last_stage": stage, "outcome": outcome}
