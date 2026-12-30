"""Actual I execution and bounded periodic material checks in the common dispatcher."""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import select, text, update

from .analysis_alert_executor import AlertTaskExecutor
from .analysis_dispatch_store import preparation_skip_reason
from .analysis_dispatch_types import Material, Outcome, PreparationSkipped
from .analysis_task_store import AnalysisTaskStore, S, T
from .baseline_store import StoreError, digest
from .incident_diagnosis_executor import IncidentDiagnosisExecutor
from .incident_inputs import MEASURED_CAPACITY_ERRORS, checked_view_sql, compare_views
from .runtime_policy import active_policy, execution_policy
from .stage_inputs import valid_original
from .stage_results import StageResultService, source_input

if TYPE_CHECKING:
    from .investigation_activity import ActivityPolicy

LOG = logging.getLogger(__name__)
CAPACITY_ERRORS = MEASURED_CAPACITY_ERRORS | {"incident_member_directory_too_large"}


@dataclass(frozen=True)
class IncidentTaskPolicy:
    max_alerts_per_diagnosis: int
    scan_batch_size: int
    activity: ActivityPolicy | None = None

    def __post_init__(self):
        if any(type(v) is not int or v < 1 for v in (self.max_alerts_per_diagnosis, self.scan_batch_size)):
            raise ValueError("invalid incident execution configuration")
        if self.activity is not None:
            from .investigation_activity import ActivityPolicy

            if not isinstance(self.activity, ActivityPolicy):
                raise ValueError("invalid incident activity policy")

    @classmethod
    def from_config(cls, config):
        if not isinstance(config, dict):
            raise TypeError("invalid incident execution configuration")
        values = dict(config)
        if "activity" in values:
            if not isinstance(values["activity"], dict) or not values["activity"]:
                raise ValueError("invalid incident activity policy")
            from .investigation_activity import ActivityPolicy

            try:
                values["activity"] = ActivityPolicy(**values["activity"])
            except TypeError:
                raise ValueError("invalid incident activity policy") from None
        return cls(**values)


def selected_business_view(source, view, profile):
    """Compare the actual I projection. Preserve the original v1/v2 digest for all existing consumers."""
    from .incident_model_boundary import project
    from .program_facts import query_result_text

    if not any(item["triage"] is not None or item["feedback"] is not None for item in view["members"]):
        return view
    # Project locally, with no model, fetch or new artifact. The same guard,
    # pairing checks, history omissions and container rules apply to both sides.
    _, refs, data, _ = project(source, source["parent"]["id"], profile)
    tools = {receipt["id"]: receipt["content_json"]["tool_name"]
             for rows in source.get("triage_queries", {}).values() for receipt in rows}
    selected = {row["alert_id"]: {**row, "triage": None, "feedback": None} for row in view["members"]}
    evidence = {}
    names = profile.config["render"]["query_names"]
    for item in data["items"]:
        ref = refs[item["id"]]["ref"]
        path, value = ref["source_path"] or "", item["value"]
        for aid in item["alert_ids"]:
            if path.startswith("$.members.") and path.endswith(".triage"):
                selected[aid]["triage"] = value
            elif path.startswith("$.members.") and path.endswith(".feedback"):
                # A timestamp or an operator identifier alone is not feedback.
                selected[aid]["feedback"] = {k: value[k] for k in ("verdict", "rationale", "recommendations")
                                              if k in value and value[k] is not None}
            elif ref["id"] in tools:
                if ref["role"] == "execution_receipt":
                    value = query_result_text(value, names)
                evidence.setdefault(aid, []).append(digest([tools[ref["id"]], ref["role"], value]))
    for aid, facts in evidence.items():
        selected[aid]["triage"] = {"judgment": selected[aid]["triage"], "evidence": sorted(facts)}
    return {"members": list(selected.values())}


async def previous_input(store, state, source, *, stopped=False, current_view=None):
    """Use only the referenced attempt, never another Run from the same subject."""
    key = state["stopped_task_id" if stopped else "last_completed_attempt_id"]
    if not key:
        return None, None
    selector = "a.task_id" if stopped else "a.id"
    sql = f"""WITH attempt AS MATERIALIZED (
        SELECT a.* FROM socai2.analysis_attempts a
        WHERE a.tenant_id=:tenant AND a.subject_type='incident' AND a.subject_id=:subject
          AND a.kind='incident_diagnosis' AND {selector}=:key ORDER BY a.attempt_no DESC LIMIT 1
      )
      SELECT f.*, a.input_digest AS attempt_digest, a.outcome AS outcome,
          {checked_view_sql('f.content_json', 'a.subject_id')} AS verified
      FROM attempt a JOIN socai2.analysis_tasks t ON t.tenant_id=a.tenant_id AND t.id=a.task_id
        AND t.kind=a.kind AND t.subject_type=a.subject_type AND t.subject_id=a.subject_id
        AND (t.observed_input_digest IS NULL OR t.observed_input_digest=a.input_digest)
      JOIN socai2.runs r ON r.tenant_id=a.tenant_id AND r.id=a.run_id AND r.kind=a.kind
        AND r.incident_id=a.subject_id AND r.input_artifact_id=a.input_artifact_id
        AND (r.state=a.outcome OR (a.outcome='unknown' AND r.state IN ('completed','failed') AND r.ended_at IS NOT NULL))
      JOIN socai2.artifacts f ON f.tenant_id=r.tenant_id AND f.id=r.input_artifact_id AND f.run_id=r.id
        AND f.incident_id=r.incident_id AND f.kind='input_snapshot'
      JOIN socai2.incident_diagnoses d ON d.tenant_id=r.tenant_id AND d.incident_id=r.incident_id
        AND d.source_run_id=r.id AND d.input_artifact_id=f.id AND d.source_fingerprint=f.sha256
      WHERE (a.local_state='ended' OR (a.local_state='interrupted' AND r.ended_at IS NOT NULL))
        AND t.state=:terminal"""
    row = await store.one(text(sql).bindparams(tenant=store.tenant_id, subject=state["subject_id"],
        key=key, terminal="failed" if stopped else "completed"))
    verified = profile = None
    if (row and row["outcome"] in ({"failed", "unknown"} if stopped else {"completed"})
            and (not stopped or row["attempt_digest"] == state["stopped_input_digest"])
            and valid_original(row, row["attempt_digest"])):
        verified = row["verified"]
        if verified:
            profile = row["content_json"].get("capacity_profile")
    if verified:
        verified = selected_business_view(row["content_json"], verified, active_policy().incident_io)
    if current_view is None:
        current_view = selected_business_view(source, source["change_view"], active_policy().incident_io)
    return compare_views(verified, current_view), profile


class IncidentTaskExecutor:
    def __init__(self, service, task_service, policy, *, gateway_factory=None):
        self.service, self.task_service, self.policy = service, task_service, policy
        self.gateway_factory = gateway_factory

    def capacity_profile(self):
        policy = active_policy()
        return {"max_alerts_per_diagnosis": self.policy.max_alerts_per_diagnosis,
                "max_total_tokens": policy.incident_diagnosis.max_total_tokens,
                "context_tokens": policy.model.context_tokens, "output_tokens": policy.model.output_tokens["I"],
                "tokenizer": dict(policy.model.tokenizer)}

    async def load_in_store(self, store, subject_id):
        execution_policy("incident_io")
        state = await store.one(select(S).where(*store.where(S, S.c.subject_type == "incident", S.c.subject_id == subject_id)))
        activity = priority = None
        if getattr(self.policy, "activity", None) is not None:
            from .incident_priority import bind_priority, priority_plan
            from .investigation_activity_store import capture_activity
            from .investigation_activity_trigger import ActivityInput, incident_signals

            rows = {}
            snapshot = await capture_activity(store, "incident", subject_id, self.policy.activity,
                                              incident_directory=rows)
            priority = await priority_plan(store, snapshot, state, rows, self.policy.max_alerts_per_diagnosis)
        source = await source_input(store, "incident_diagnosis", subject_id, validated_triage=True,
            with_queries=True, with_citation_quality=True,
            incident_limit=self.policy.max_alerts_per_diagnosis,
            priority_ids=priority["selected_alert_ids"] if priority else None)
        if not source or not source.get("members"):
            raise StoreError("stage_members_required", 422)
        source["capacity_profile"] = self.capacity_profile()
        business = selected_business_view(source, source["change_view"], active_policy().incident_io)
        completed = stopped = None
        changed = False
        if state:
            completed, _ = await previous_input(store, state, source, current_view=business)
            stopped, profile = await previous_input(store, state, source, stopped=True, current_view=business)
            changed = (state["automatic_stop_reason"] == "capacity_exceeded" and profile is not None
                       and profile != source["capacity_profile"])
        if getattr(self.policy, "activity", None) is not None:
            bind_priority(source, priority, rows)
            activity = ActivityInput(snapshot, incident_signals(business))
        return Material(digest(source["change_view"]), source, changed,
            state["last_completed_attempt_id"] if completed and completed.state == "same" else None,
            state["stopped_task_id"] if stopped and stopped.state == "same" else None,
            activity, completed, stopped)

    async def load(self, task):
        async with self.service.transaction(task["tenant_id"], readonly=True) as store:
            return await self.load_in_store(store, task["subject_id"])

    async def freeze_input(self, store, context):
        """Final check under the incident lock, in the transaction that binds the Run."""
        task = context.task
        tasks = AnalysisTaskStore(store.db, store.tenant_id, self.task_service.policy)
        if await tasks.obsolete_attempt(context.attempt):
            await tasks.skip_preparation(context.attempt["id"], "membership_changed")
            return PreparationSkipped("membership_changed")
        material = await self.load_in_store(tasks, task["subject_id"])
        state = await tasks.one(select(S).where(*tasks.where(S,
            S.c.subject_type == "incident", S.c.subject_id == task["subject_id"])))
        record = None
        if material.activity:
            from .investigation_activity_trigger_store import (
                prepare_activity,
                save_preparation,
            )

            record = await prepare_activity(tasks, task, context.attempt["id"], state, material)
            context.attempt["_activity_trigger"] = record
        if task["intent"] in {"initial", "check"}:
            periodic = (task["source"], task["intent"]) == ("periodic", "check")
            reason = await preparation_skip_reason(tasks, state, material,
                activity_record=record if periodic else None)
            if reason:
                if record and periodic:
                    await save_preparation(tasks, state, material, record)
                await tasks.skip_preparation(context.attempt["id"], reason)
                return PreparationSkipped(reason)
        await tasks.db.execute(update(T).where(*tasks.where(T, T.c.id == task["id"])).values(
            observed_input_digest=material.digest))
        return material.value

    async def execute(self, context, material):
        task = context.task
        gateway = self.gateway_factory() if self.gateway_factory else None
        result = await IncidentDiagnosisExecutor(self.service, gateway=gateway).execute(
            task["tenant_id"], task["subject_id"], context.operation_key, requested_by=task["submitted_by"],
            dispatch_context=context, frozen_source=material.value, freeze_input=self.freeze_input)
        if isinstance(result, PreparationSkipped):
            return result
        if result["state"] == "completed":
            return Outcome("completed")
        reason = result.get("stop_reason") or "incident_execution_failed"
        return Outcome("unknown" if result["state"] in {"running", "unknown"} else "failed",
            "capacity_exceeded" if reason in CAPACITY_ERRORS else reason, "incident")

    async def check_updates(self, tenant_id, now):
        from .change_stream import scan_updates

        counts = await scan_updates(self, tenant_id, now, "incident", self.policy.scan_batch_size, _check_incident)
        LOG.info("incident_periodic_check", extra=counts)
        return counts


async def _check_incident(executor, store, subject, now):
    identity = subject["id"]
    material = await executor.load_in_store(store, identity)
    state = await store.one(select(S).where(*store.where(S,
        S.c.subject_type == "incident", S.c.subject_id == identity)))
    if getattr(material, "activity", None) is not None:
        from .investigation_activity_trigger_store import scan_activity

        submitted = await scan_activity(store, state, material, now=now, operation_key=uuid4())
        return submitted, "queued" if submitted else "activity_policy"
    reason = await preparation_skip_reason(store, state, material)
    if reason:
        return False, reason
    await store.accept(kind="incident_diagnosis", subject_id=identity,
        intent="check", source="periodic", operation_key=uuid4(), observed_input_digest=material.digest)
    return True, "queued"


def executors(config, task_service):
    if set(config) != {"investigation_policy_file", "incident"}:
        raise ValueError("invalid A/I executor configuration")
    active_policy().require_execution_profiles("alert_io", "incident_io")
    path = Path(config["investigation_policy_file"])
    if not path.is_absolute() or hashlib.sha256(path.read_bytes()).hexdigest() != active_policy().sha256:
        raise ValueError("A/I executor policy differs from selected runtime policy")
    stage = StageResultService(task_service.sessions)
    return {"alert_triage": AlertTaskExecutor(stage),
            "incident_diagnosis": IncidentTaskExecutor(stage, task_service, IncidentTaskPolicy.from_config(config["incident"]))}
