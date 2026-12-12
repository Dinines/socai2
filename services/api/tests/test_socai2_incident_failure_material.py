"""C1 reads real I error receipts without making an analysis out of a failed call."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
import test_socai2_d4b_independent as saved
from app.socai2 import (
    ai_delivery_store,
    baseline_context,
    case_incident_material,
    case_update_inputs,
)
from app.socai2.analysis_dispatch_types import ExecutionFailure
from app.socai2.baseline_enrichment import error
from app.socai2.baseline_store import BaselineStore, StoreError, digest, encoded
from app.socai2.model_errors import INPUT_CONTRACT_REJECTED, ModelCallError

source = saved.source
current_policy = saved.current_policy


def receipt_store(request, clock):
    artifacts = {request["id"]: request}

    async def write(store, run, key, kind, body, now, refs, *, step_id, schema_version):
        item = {"id": str(key), "tenant_id": run["tenant_id"], "incident_id": run["incident_id"], "run_id": run["id"],
                "kind": kind, "content_json": body, "material_state": "complete", "step_id": step_id,
                "source_refs": refs, "schema_version": schema_version}
        saved.rehash(item)
        artifacts[key] = item

    class Store:
        db = SimpleNamespace(execute=AsyncMock())

        async def now(self):
            return clock

        def where(self, table, *clauses):
            return clauses

        async def one(self, stmt):
            return artifacts[next(iter(stmt.compile().params.values()))]

    return Store(), artifacts, patch.object(ai_delivery_store, "artifact", write)


async def failed_call(source, failure):
    row = saved.candidate(source, "none")
    run, stage, model = row["run"], row["stage_step"], row["model_step"]
    request = next(a for a in row["originals"] if a["kind"] == "model_request")
    clock = datetime.now(UTC)
    store, artifacts, writer = receipt_store(request, clock)
    with writer:
        key, receipt = await ai_delivery_store.save_call_failure(
            store, run, stage["id"], model["id"], request["id"], run["executor_version"], failure)
    response = next(a for a in artifacts.values() if a["kind"] == "model_response")
    row.update(receipt=artifacts[key], response=response, originals=[request, response])
    execution = receipt["execution"]
    state, code = execution["call_state"], execution["error"]["code"]
    end = clock.isoformat() if state == "failed" else None
    run.update(state=state, stop_reason=code, ended_at=end, delivery_state="none")
    row["attempt"].update(outcome=state, error_code=code)
    row["diagnosis"].update(state=state, error={"code": code})
    stage.update(state=state, ended_at=end, output_artifact_id=str(key), error=error(code, clock))
    model.update(state=state, ended_at=end, output_artifact_id=response["id"],
                 error=dict(error(code, clock), request_dispatched=execution["request_dispatched"]))
    return row


async def capacity_rejection(source):
    row = saved.candidate(source, "none")
    run, stage = row["run"], row["stage_step"]
    request = next(a for a in row["originals"] if a["kind"] == "model_request")
    code = "model_context_capacity_exceeded"
    request["step_id"] = stage["id"]
    body = request["content_json"]["body"]
    required = body["max_tokens"] + 10
    measurement = {"schema_version": "socai2.token-measurement.v1", "body_sha256": digest(body),
                   "wire_bytes": len(encoded(body)), "context_tokens": required - 1, "context_fits": False,
                   "context_input_tokens": 10, "context_required_tokens": required,
                   "reserved_input_tokens": 10, "output_tokens": body["max_tokens"], "reserved_total_tokens": required}
    request["content_json"].update(preflight_error=code, preflight_passed=False, token_measurement=measurement,
                                   reserved_token_upper_bound=required)
    saved.rehash(request)
    clock = datetime.now(UTC)
    store, artifacts, writer = receipt_store(request, clock)
    with writer:
        key, _ = await ai_delivery_store.save_capacity_rejection(store, run, stage["id"], request["id"], code)
    row.update(receipt=artifacts[key], model_step=None, response=None, originals=[request], has_call=False)
    stage.update(input_artifact_id=request["id"], output_artifact_id=str(key), error=error(code, clock))
    run.update(stop_reason=code, delivery_state="none")
    row["diagnosis"]["error"] = {"code": code}
    row["attempt"]["error_code"] = "capacity_exceeded"
    return row


@pytest.mark.asyncio
async def test_capacity_gap_keeps_request_only(source, current_policy):
    row = await capacity_rejection(source)
    context, _ = await saved.captured(source, row)
    incident = context.incidents[row["run"]["incident_id"]]
    material = incident.analysis_material
    assert material["response"] is None and not material["units"] and not incident.diagnosis_usable
    assert material["business_view"]["content"] == []
    assert [item["kind"] for item in material["originals"]] == ["model_request"]
    refs = baseline_context.selected_refs(context)
    assert {r["id"] for r in refs if r["type"] == "artifact"} == {
        a["id"] for a in (row["input"], row["receipt"], *row["originals"])}


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda r: r.update(has_call=True),
    lambda r: r["stage_step"].update(input_artifact_id=str(uuid4())),
    lambda r: r["receipt"]["content_json"]["execution"].update(request_dispatched=None),
    lambda r: r["receipt"]["content_json"]["execution"].update(call_state="failed"),
    lambda r: r["originals"][0]["content_json"].update(preflight_passed=True),
    lambda r: r["originals"][0]["content_json"]["token_measurement"].update(context_fits=True),
    lambda r: r["originals"][0]["content_json"].pop("token_measurement"),
    lambda r: r["originals"][0]["content_json"]["token_measurement"].update(body_sha256="0" * 64),
    lambda r: r["diagnosis"].update(state="running"),
])
async def test_unproven_preflight_cannot_signal(source, change):
    row = await capacity_rejection(source)
    change(row)
    request = row["originals"][0]
    saved.rehash(request)
    row["receipt"]["content_json"]["originals"][0]["sha256"] = request["sha256"]
    saved.rehash(row["receipt"])
    assert saved.frozen(row) == (None, ["incident_terminal_material_invalid"])


@pytest.mark.asyncio
@pytest.mark.parametrize(("failure", "state", "sent"), [
    (ExecutionFailure(INPUT_CONTRACT_REJECTED, stage="execute", not_executed=True), "failed", False),
    (ModelCallError({"failure_phase": "response_envelope", "http_status": 200, "response_received": True}), "failed", True),
    (ConnectionRefusedError(), "failed", False),
    (ModelCallError({"http_status": 403}), "failed", True),
    (TimeoutError(), "unknown", None),
    (ModelCallError({"http_status": 503}), "unknown", True),
])
async def test_local_end_is_a_gap_with_real_sources(source, current_policy, failure, state, sent):
    row = await failed_call(source, failure)
    context, _ = await saved.captured(source, row)
    iid = row["run"]["incident_id"]
    incident = context.incidents[iid]
    material = incident.analysis_material
    assert material and not material["units"]
    assert material["receipt"]["execution"]["call_state"] == state
    assert material["receipt"]["execution"]["request_dispatched"] is sent
    assert material["response"]["id"] == row["response"]["id"]
    assert not incident.diagnosis and not incident.diagnosis_usable and incident.diagnosis_freshness == "unavailable"
    assert not any(path.startswith(f"$.incidents.{iid}.analysis_material") for path in context.citation_roles)
    refs = [r for r in baseline_context.selected_refs(context) if r["type"] == "artifact"]
    assert {r["id"] for r in refs} == {a["id"] for a in (row["input"], row["receipt"], *row["originals"])}
    assert len(refs) == 4 and all(r["role"] == "execution_receipt" for r in refs)
    assert case_update_inputs.diagnosis(incident) == {
        "input_digest": row["attempt"]["input_digest"], "conclusion_available": False, "content": [],
        "member_ids": sorted(row["input"]["content_json"]["input_selection"]["selected_alert_ids"])}


@pytest.mark.asyncio
async def test_error_noise_and_retries_do_not_create_new_analysis(source):
    row = await failed_call(source, ConnectionRefusedError())
    row["task"]["reason_code"] = "retry_exhausted"
    row["attempt"]["retryable"] = True
    previous, _ = saved.frozen(row)
    current, _ = saved.frozen(await failed_call(source, TimeoutError()))
    assert previous and current and previous["business_view"] == current["business_view"]
    old = saved.context_for_compare(previous)
    old.update_context = {"business_view": case_update_inputs.business_view(old)}
    assert case_update_inputs.unchanged(old, case_update_inputs.business_view(saved.context_for_compare(current)))


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda r: r.update(response=None),
    lambda r: r["attempt"].update(local_state="interrupted"),
    lambda r: r["task"].update(state="waiting", next_retry_at=r["attempt"]["local_ended_at"]),
    lambda r: r["response"].update(source_refs=[]),
    lambda r: r["model_step"].update(output_artifact_id=str(uuid4())),
    lambda r: r["model_step"].update(run_id=str(uuid4())),
    lambda r: r["stage_step"].update(output_artifact_id=str(uuid4())),
    lambda r: r["model_step"]["error"].update(request_dispatched=False),
    lambda r: r["receipt"]["content_json"]["execution"].update(kind="program"),
    lambda r: r["receipt"]["content_json"]["use"].update(conclusion_available=True),
    lambda r: r["receipt"]["content_json"]["parse"].update(state="unusable"),
    lambda r: r["receipt"]["content_json"].update(missing_units=[]),
    lambda r: r["receipt"]["content_json"]["parse"].update(truncated=True),
    lambda r: r["run"].update(stop_reason="other"),
    lambda r: r["diagnosis"].update(source_run_id=str(uuid4())),
    lambda r: r["originals"][0].update(step_id=str(uuid4())),
    lambda r: r["originals"][0].update(sha256="0" * 64),
])
async def test_inconsistent_or_open_errors_are_ineligible(source, change):
    row = await failed_call(source, TimeoutError())
    change(row)
    saved.rehash(row["receipt"])
    assert saved.frozen(row) == (None, ["incident_terminal_material_invalid"])


@pytest.mark.parametrize("change", [
    lambda r: r["response"]["content_json"].pop("received_analysis"),
    lambda r: r["response"]["content_json"].pop("citation_review"),
    lambda r: r["response"]["content_json"]["citation_review"].update(request_artifact_id=str(uuid4())),
    lambda r: r["response"]["content_json"]["citation_review"].update(
        original_response_artifact_id=r["model_step"]["input_artifact_id"]),
    lambda r: r["model_step"].update(parent_step_id=str(uuid4())),
    lambda r: r["model_step"].update(tenant_id=str(uuid4())),
    lambda r: r["response"].update(schema_version="wrong"),
])
def test_damaged_parsed_response_cannot_become_an_empty_success(source, change):
    row = saved.candidate(source, "none")
    change(row)
    saved.rehash(row["response"])
    assert saved.frozen(row) == (None, ["incident_terminal_material_invalid"])


def test_empty_model_response_cannot_advertise_conclusion(source):
    row = saved.candidate(source, "none")
    row["receipt"]["content_json"]["use"]["conclusion_available"] = True
    saved.rehash(row["receipt"])
    assert saved.frozen(row) == (None, ["incident_terminal_material_invalid"])


def test_parsed_member_index_must_match_saved_answer(source):
    row = saved.candidate(source, "complete")
    row["response"]["content_json"]["received_analysis"]["members"][0]["assessment"] += "!"
    saved.rehash(row["response"])
    assert saved.frozen(row) == (None, ["incident_terminal_material_invalid"])


@pytest.mark.parametrize("change", [
    lambda r: r.update(diagnosis=None),
    lambda r: r["diagnosis"].update(diagnosis=None),
    lambda r: r["diagnosis"].update(state="failed"),
    lambda r: r["diagnosis"].update(source_run_id=str(uuid4())),
    lambda r: r["diagnosis"]["diagnosis"]["delivery_assessment"]["member_coverage"].update(analyzed_ids=[]),
])
def test_unavailable_publication_keeps_independent_content(source, change):
    row = saved.candidate(source, "complete")
    change(row)
    material, _ = saved.frozen(row)
    assert material["receipt"]["use"]["conclusion_available"]
    assert not material["business_view"]["conclusion_available"]
    assert any(unit["kind"] == "incident" for unit in material["units"])
    content = material["business_view"]["content"]
    assert content and all(item["kind"] in {"members", "findings", "open_questions"} for item in content)


def test_partial_status_without_usable_units_compares_as_gap(source):
    row = saved.candidate(source, "partial")
    material, _ = saved.frozen(row)
    view = material["business_view"]
    retained = [{"kind": "diagnosis.summary", "value": "summary"},
                {"kind": "members", "value": {"state": "not_reviewed"}},
                {"kind": "open_questions", "value": []}, {"kind": "findings", "value": []}]
    for content in (retained, *([item] for item in retained)):
        signal = case_incident_material.business_signal(row, material["receipt"], view["member_ids"], content)
        assert signal == {**view, "content": []}
    assert view["content"] and retained[1]["value"]["state"] == "not_reviewed"


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda r: r["originals"][0]["content_json"].update(preflight_passed=False),
    lambda r: r["originals"][0]["content_json"]["incident_boundary"]["full_source"].update(id=str(uuid4())),
    lambda r: r["response"]["content_json"].pop("transport_error"),
    lambda r: r["response"]["content_json"]["transport_error"].update(http_status=403),
])
async def test_inconsistent_request_or_transport_facts_rejected_even_with_valid_hashes(source, change):
    row = await failed_call(source, TimeoutError())
    change(row)
    for artifact in row["originals"]:
        saved.rehash(artifact)
        entry = next(e for e in row["receipt"]["content_json"]["originals"] if e["artifact_id"] == artifact["id"])
        entry["sha256"] = artifact["sha256"]
    saved.rehash(row["receipt"])
    assert saved.frozen(row) == (None, ["incident_terminal_material_invalid"])


@pytest.mark.asyncio
async def test_publication_cannot_use_failure_receipt_as_analysis(source, current_policy):
    row = await failed_call(source, TimeoutError())
    context, _ = await saved.captured(source, row)
    refs = baseline_context.selected_refs(context)
    snapshot = {"source_materials": refs, "prior_results": {}, "task_revisions": {}}
    frozen = {"id": uuid4(), "content_json": context.model_dump(mode="json")}
    run = {"id": uuid4(), "case_id": uuid4(), "input_artifact_id": uuid4()}

    def results(rows):
        return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

    async def validate(ref):
        execute = AsyncMock(side_effect=[SimpleNamespace(scalars=list), results([frozen]), results([])])
        store = BaselineStore(SimpleNamespace(execute=execute), uuid4())
        store.one = AsyncMock(return_value={"content_json": snapshot})
        publication = SimpleNamespace(model_dump=lambda **kw: {"source_refs": [ref]},
                                      graph_artifact_id=None, report_artifact_id=None)
        await store.validate_result_refs(run, [], publication)

    for ref in refs:
        if ref["type"] == "artifact":
            await validate(ref)
            for change in ({"role": "prior_analysis"}, {"source_path": "$.validation_error"}):
                with pytest.raises(StoreError, match="context_citation_path_or_role_invalid"):
                    await validate({**ref, **change})
