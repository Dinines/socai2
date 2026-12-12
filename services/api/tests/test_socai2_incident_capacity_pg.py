"""Run each I preflight scenario once in an isolated PostgreSQL tenant.

The caller provisions a fresh incident with members, an isolated Redis adapter
and dispatch policy, and the selected investigation profile. No model is used.
"""
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from app.models import socai2 as m
from app.socai2.analysis_dispatch_redis import AnalysisQueues
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.analysis_incident_executor import IncidentTaskExecutor
from app.socai2.baseline_analysis import budget_reason
from app.socai2.baseline_store import digest, encoded
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_delivery import validate_sources
from app.socai2.stage_results import StageResultService
from app.socai2.token_budget import BackendTokenMeter
from sqlalchemy import select

CAPACITY = {"context": "model_context_capacity_exceeded", "budget": "model_token_budget_insufficient"}
CONTROLS = {"before_meter": "model_not_configured", "meter_error": "token_meter_capacity_or_response_mismatch",
            "deadline": "deadline_reached"}


class CountingGateway:
    def __init__(self, scenario):
        self.scenario = scenario
        self.policy = active_policy().model
        self.model = self.policy.alias
        self.provider = self.policy.protocol
        self.schema_profile = self.policy.schema_profile
        self.calls = self.counts = 0
        self.measurement = None

    async def configure(self, *_):
        return self.scenario != "before_meter"

    def count(self, request):
        self.counts += 1
        if self.scenario == "meter_error":
            return httpx.Response(200, json={})
        # The grammar profile counts the wire envelope in the Run budget
        # but excludes it from the context window. Exercise both decisions.
        chat = "messages" in json.loads(request.content)
        count = 1
        if self.scenario == "context" and chat:
            count = self.policy.context_tokens
        if self.scenario == "budget" and not chat:
            count = active_policy().incident_diagnosis.max_total_tokens
        return httpx.Response(200, json={"count": count, "max_model_len": self.policy.context_tokens})

    async def measure(self, body, stage):
        assert stage == "I"
        meter = BackendTokenMeter(self.policy, transport=httpx.MockTransport(self.count))
        self.measurement = await meter.measure(body, stage)
        return self.measurement

    async def complete(self, *_):
        self.calls += 1
        raise AssertionError("preflight should prevent dispatch")


def check_preflight(scenario, gateway, run, step, artifacts):
    assert gateway.calls == 0 and not step["usage"]
    assert not any(row["kind"] == "model_response" for row in artifacts)
    requests = [row for row in artifacts if row["kind"] == "model_request"]
    receipts = [row for row in artifacts if (row["content_json"] or {}).get("type") == "stage_delivery"]
    if scenario in {"before_meter", "meter_error"}:
        assert gateway.counts == int(scenario == "meter_error")
        assert gateway.measurement is None and not requests and not receipts
        return

    [request] = requests
    payload = request["content_json"]
    measurement = payload["token_measurement"]
    assert gateway.counts == 2 and measurement == gateway.measurement
    assert measurement["body_sha256"] == digest(payload["body"])
    assert measurement["wire_bytes"] == len(encoded(payload["body"]))
    assert not payload["preflight_passed"] and payload["preflight_error"] == run["stop_reason"]
    assert step["input_artifact_id"] == request["id"] and request["step_id"] == step["id"]
    if scenario == "deadline":
        assert not receipts
        return

    assert measurement["context_fits"] == (scenario != "context")
    if scenario == "budget":
        assert measurement["reserved_total_tokens"] > run["limits"]["max_tokens"]
    [delivery] = receipts
    assert delivery["step_id"] == step["id"] and step["output_artifact_id"] == delivery["id"]
    receipt = validate_sources(delivery["content_json"], {str(request["id"]): payload})
    [original] = receipt.originals
    assert original.kind == "request" and original.artifact_id == request["id"]
    assert receipt.input_artifact_id == run["input_artifact_id"] and receipt.run_id == run["id"]
    assert receipt.stage == "I" and receipt.step_id == step["id"]
    call = receipt.execution
    assert (call.kind, call.call_state, call.local_state) == ("program", "skipped", "ended")
    assert call.request_dispatched is False and not call.retry_allowed
    assert receipt.parse.state == "no_response" and receipt.delivery.state == run["delivery_state"] == "none"
    assert any(g.reason_code == run["stop_reason"] for g in receipt.missing_units)
    assert not (receipt.retained_units or receipt.use.material_paths or receipt.use.dispatch_paths)
    assert not (receipt.use.conclusion_available or receipt.use.adoption_eligible or receipt.use.comparison_eligible)


async def run_checks(tasks, tenant_id, incident_id, redis, dispatch_policy, incident_policy, scenario):
    """Use the real queue, PG lifecycle and I executor. Never start over an existing task."""
    reason = (CAPACITY | CONTROLS)[scenario]
    async with tasks.transaction(tenant_id, readonly=True) as store:
        assert not await store.one(select(m.AnalysisTasks.id).where(m.AnalysisTasks.tenant_id == tenant_id).limit(1))
    assert not Path(dispatch_policy.receipt_directory).exists()
    gateway = CountingGateway(scenario)
    executor = IncidentTaskExecutor(StageResultService(tasks.sessions), tasks, incident_policy,
                                    gateway_factory=lambda: gateway)
    queues = AnalysisQueues(redis, dispatch_policy.namespace, tenant_id)
    repo = DispatchRepository(tasks, tenant_id)
    dispatcher = AnalysisDispatcher(repo, queues, dispatch_policy, {"incident_diagnosis": executor})
    await dispatcher.start()
    admission = await tasks.submit(tenant_id, kind="incident_diagnosis", subject_id=incident_id, intent="initial",
                                   source="ingress", operation_key=uuid4())
    task_id = admission["task_id"]

    def check_at_deadline(steps, limits, size, now, **kwargs):
        # Advance only the budget check's clock, after the real meter finished.
        return budget_reason(steps, limits, size, limits.deadline_at, **kwargs)

    with patch("app.socai2.incident_diagnosis_executor.budget_reason",
               check_at_deadline if scenario == "deadline" else budget_reason):
        await dispatcher.tick()
        await dispatcher.active[task_id][1]
        await dispatcher.tick()
    assert not dispatcher.active and not dispatcher.receipts
    task = await repo.task(task_id)
    assert task["first_enqueued_at"] and task["state"] == "failed" and task["ended_at"]
    assert not task["retry_count"] and task["next_retry_at"] is None
    async with tasks.transaction(tenant_id, readonly=True) as store:
        status = await store.automatic_status("incident", incident_id)
    if scenario in CAPACITY:
        assert status["ineligible_reason"] == "capacity_exceeded"
    assert await executor.check_updates(tenant_id, status["next_check_at"]) == {"checked": 1, "submitted": 0}
    async with tasks.transaction(tenant_id, readonly=True) as store:
        async def rows(model):
            return (await store.db.execute(select(model.__table__).where(model.tenant_id == tenant_id))).mappings().all()

        [only_task] = await rows(m.AnalysisTasks)
        [attempt] = await rows(m.AnalysisAttempts)
        [run] = await rows(m.Runs)
        [diagnosis] = await rows(m.IncidentDiagnoses)
        [step] = await rows(m.RunSteps)
        artifacts = await rows(m.Artifacts)
        assert only_task["id"] == attempt["task_id"] == task_id
        assert attempt["local_state"] == "ended" and attempt["local_ended_at"] and not attempt["retryable"]
        assert attempt["outcome"] == run["state"] == diagnosis["state"] == step["state"] == "failed"
        assert attempt["run_id"] == run["id"] == diagnosis["source_run_id"] == step["run_id"]
        assert run["ended_at"] and step["ended_at"] and step["kind"] == "stage" and step["stage_code"] == "I"
        assert run["stop_reason"] == diagnosis["error"]["code"] == step["error"]["code"] == reason
        assert not diagnosis["diagnosis"] and not diagnosis["business_verdict"]
        check_preflight(scenario, gateway, run, step, artifacts)
    return run["id"]
