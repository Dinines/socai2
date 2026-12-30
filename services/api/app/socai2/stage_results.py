"""Atomic A/I input and result storage; legacy consumers remain separate.

The producer must claim before executing and publish its validated output. This
module does not manufacture query receipts or infer that an engine was called.
Lock order: Alert/Incident -> Run. Incident reads never lock member Alerts.
"""
import json
from uuid import UUID, uuid4, uuid5

from sqlalchemy import func, insert, select, text, update

from app.models import socai2 as m

from .alert_attck import BEHAVIOR_ROLES, CATALOG_VERSION
from .baseline_contracts import Limits
from .baseline_service import BaselineService
from .baseline_store import StoreError, digest, encoded
from .incident_inputs import BATCH_STAGE, PLAN_SCHEMA, batch_basis, validate_selection
from .stage_inputs import (
    SOURCE_SQL,
    VERSION,
    comparison_source,
    incident_freshness,
    incident_source_sql,
)
from .stage_result_contracts import (
    ALERT_EXECUTOR_VERSION,
    INCIDENT_EXECUTOR_VERSION,
    AlertOutput,
    IncidentOutput,
)

A, I, R, F, D, AS = (x.__table__ for x in (m.Alerts, m.Incidents, m.Runs, m.Artifacts,
                                          m.IncidentDiagnoses, m.AlertAssessments))


async def source_input(store, kind, identity, *, validated_triage=False, with_queries=False, with_citation_quality=False,
                       incident_limit=None, priority_ids=None):
    sql = SOURCE_SQL
    if kind == "incident_diagnosis" and validated_triage:
        sql = incident_source_sql(with_queries=with_queries, with_citation_quality=with_citation_quality,
                                  selection_limit=":incident_limit" if incident_limit is not None else None,
                                  priority_sql="CAST(:priority_ids AS jsonb)" if priority_ids is not None else None)
    source = (await store.db.execute(text(sql), {"tenant": store.tenant_id,
        "id": identity, "kind": kind, "version": VERSION, "incident_limit": incident_limit,
        "priority_ids": json.dumps(priority_ids)})).scalar_one()
    if incident_limit is not None and source["members"]:
        validate_selection(source, store.tenant_id, identity)
    return source


async def input_current(store, run, source, *, batch=False):
    if run["kind"] == "incident_diagnosis" and any(k in source for k in (
            "selection_version", "input_selection", "change_view")):
        state, _ = await incident_freshness(store, run["incident_id"], run["id"])
        return state == "current"
    if run["kind"] == "incident_diagnosis" and await store.one(text("""
        SELECT 1 FROM socai2.membership_reviews WHERE tenant_id=:tenant
        AND (source_incident_id=:iid OR target_incident_id=:iid) AND decided_at>=:started LIMIT 1
    """).bindparams(tenant=store.tenant_id, iid=run["incident_id"], started=run["started_at"])):
        return False
    # Unselected direct Runs retain their original, full input contract.
    _, key = parent(run["kind"])
    live = await source_input(store, run["kind"], run[key],
        validated_triage="triage_validation_version" in source,
        with_queries="query_receipts_version" in source,
        with_citation_quality="triage_citation_quality_version" in source)
    if batch:
        return digest(batch_basis(source)) == digest(batch_basis(live))
    return digest(comparison_source(source)) == digest(comparison_source(live,
        risk_version=source.get("risk_input_version")))


def parent(kind):
    if kind == "alert_basic":
        return A, "alert_id"
    if kind == "incident_diagnosis":
        return I, "incident_id"
    raise StoreError("unsupported_stage_kind", 422)


async def artifact(store, run, identity, kind, value, now, refs, *, step_id=None, schema_version=VERSION):
    body = encoded(value)
    sha = digest(value)
    _, key = parent(run["kind"])
    await store.db.execute(insert(F).values(id=identity, tenant_id=store.tenant_id,
        **{key: run[key]}, run_id=run["id"], step_id=step_id, kind=kind, schema_version=schema_version,
        content_json=value, mime_type="application/json", sha256=sha, size_bytes=len(body),
        captured_at=now, material_state="complete", source_refs=refs,
        retention={"original_size_bytes": len(body), "retained_size_bytes": len(body),
            "original_sha256": sha, "retained_sha256": sha, "truncated": False,
            "reason": None, "omitted_paths": []}))


def validate_refs(payload, source, input_id, tool_refs=None):
    """Only frozen local sources and verified same-Run query response fields.

    A whole mixed input is an execution receipt, not an observation. Exact JSON
    fields may be cited for material; arbitrary JSONPath/query syntax is refused.
    """
    from .alert_basic_contract import raw_field_role
    from .evidence_qualification import assessment_matches
    materials = {x["material"]["id"]: x["material"] for x in source["members"] if x["material"]}
    members = {x["alert"]["id"] for x in source["members"]}
    objects = {o["object_key"] for x in source["members"] for o in x["objects"]}

    material_owners = {x["material"]["id"]: x["alert"]["id"] for x in source["members"] if x["material"]}

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if "type" in value and "source_path" in value:
                mid = value["id"]
                if value["row_keys"]:
                    raise StoreError("stage_reference_rows_not_supported", 422)
                if value["type"] == "alert_material" and mid in materials:
                    material = materials[mid]
                    if material["material_state"] != "complete" or value["role"] not in {"observation", "source_label"}:
                        raise StoreError("stage_material_role_invalid", 422)
                    path = value["source_path"]
                    # Detection/score labels cannot become observations.
                    if value["role"] == "observation" and (not path or raw_field_role(path) != "observation"
                            or not (path == "$.raw_text" or path.startswith(("$.raw_json.", "$.ocsf_json.")))):
                        raise StoreError("stage_observation_path_required", 422)
                    if path:
                        if not path.startswith("$."):
                            raise StoreError("stage_reference_path_invalid", 422)
                        cursor = material
                        for part in path[2:].split("."):
                            if isinstance(cursor, dict) and part in cursor:
                                cursor = cursor[part]
                            elif isinstance(cursor, list) and part.isdigit() and int(part) < len(cursor):
                                cursor = cursor[int(part)]
                            else:
                                raise StoreError("stage_reference_path_invalid", 422)
                        if cursor is None:
                            raise StoreError("stage_reference_value_unavailable", 422)
                elif value["type"] == "artifact" and mid in (tool_refs or {}):
                    if tool_refs[mid].get(value["source_path"]) != value["role"]:
                        raise StoreError("stage_query_reference_role_or_path_invalid", 422)
                elif value["type"] == "artifact" and mid == str(input_id):
                    path = value["source_path"]
                    roles = {"alert": "source_label", "membership": "source_label", "objects": "source_label",
                             "triage": "prior_analysis", "feedback": "human_statement"}
                    parts = path.split(".") if path else []
                    if not path and value["role"] == "execution_receipt":  # noqa: SIM114 -- whole receipt and typed field are distinct policies
                        pass
                    elif path == "$.parent" and value["role"] == "source_label" and source["parent"]:
                        pass
                    elif (len(parts) == 4 and parts[:2] == ["$", "members"] and parts[2].isdigit()
                          and int(parts[2]) < len(source["members"]) and parts[3] in roles
                          and roles[parts[3]] == value["role"] and source["members"][int(parts[2])][parts[3]]):
                        member = source["members"][int(parts[2])]
                        if parts[3] in {"triage", "feedback"} and not assessment_matches(
                                member[parts[3]], member["alert"], member["material"]):
                            raise StoreError("stage_assessment_material_mismatch", 422)
                    elif (len(parts) == 5 and parts[:2] == ["$", "members"] and parts[2].isdigit()
                          and int(parts[2]) < len(source["members"]) and parts[3:] == ["alert", "event_time"]
                          and value["role"] == "source_label"
                          and source["members"][int(parts[2])]["alert"].get("event_time") is not None):
                        pass
                    else:
                        raise StoreError("stage_input_reference_role_or_path_invalid", 422)
                else:
                    raise StoreError("stage_reference_outside_frozen_input", 422)
            if "alert_ids" in value and "object_keys" in value and (
                not set(value["alert_ids"]) <= members or not set(value["object_keys"]) <= objects
            ):
                raise StoreError("stage_output_scope_invalid", 422)
            for item in value.values():
                visit(item)
    visit(payload)

    def direct(refs):
        return {material_owners[r["id"]] for r in refs
                if r["type"] == "alert_material" and r["role"] == "observation"}

    if ((payload.get("verdict") or payload.get("business_verdict")) not in (None, "needs_review")
            and not direct(payload.get("source_refs", []))):
        raise StoreError("stage_direct_observation_required", 422)
    for finding in payload.get("findings", []):
        owners = set(finding["scope"]["alert_ids"])
        support = direct(finding["support"])
        if finding["state"] in {"observed", "inferred"} and any(
                ref["type"] == "artifact" and ref["id"] in (tool_refs or {})
                for ref in finding["support"]):
            raise StoreError("stage_finding_query_context_only", 422)
        if (not support <= owners or not direct(finding.get("counterevidence", [])) <= owners
                or (finding["state"] in {"inferred", "observed"} and support != owners)):
            raise StoreError("stage_finding_observation_scope_invalid", 422)


class StageResultService(BaselineService):
    """Server-internal persistence boundary. A/I calls do not start Case runs."""

    on_alert_published = None
    on_incident_published = None

    async def begin(self, tenant_id, kind, identity, operation_key: UUID, *, producer: str, limits: Limits | None,
                    requested_by: UUID | None = None, dispatch_context=None, frozen_source=None, freeze_input=None):
        table, key = parent(kind)
        if dispatch_context is not None:
            task = dispatch_context.task
            if (task["kind"] != {"alert_basic": "alert_triage", "incident_diagnosis": "incident_diagnosis"}.get(kind) or task["tenant_id"] != tenant_id
                    or task["subject_id"] != identity or not isinstance(frozen_source, dict)
                    or operation_key != dispatch_context.operation_key):
                raise StoreError("analysis_attempt_subject_mismatch", 422)
        elif frozen_source is not None or freeze_input is not None:
            raise StoreError("analysis_attempt_required", 422)
        if not producer.strip():
            raise StoreError("stage_producer_required", 422)
        expected = {"alert_basic": ALERT_EXECUTOR_VERSION, "incident_diagnosis": INCIDENT_EXECUTOR_VERSION}
        if limits is None and producer != expected[kind]:
            raise StoreError("stage_limits_required", 422)
        body = {"kind": kind, "identity": str(identity), "producer": producer,
                "limits": limits.model_dump(mode="json") if limits else kind + "_server_policy_v1"}
        if requested_by is not None:
            body["requested_by"] = str(requested_by)
        intent = digest(body)
        rid = uuid5(tenant_id, "socai2.stage:" + str(operation_key))
        async with self.transaction(tenant_id) as store:
            if requested_by is not None:
                user = (await store.db.execute(text("SELECT id FROM public.users WHERE tenant_id=CAST(:tenant AS uuid) AND id=CAST(:actor AS uuid)"),
                    {"tenant": str(tenant_id), "actor": str(requested_by)})).scalar_one_or_none()
                if user is None:
                    raise StoreError("stage_actor_not_in_tenant", 403)
            target = await store.one(select(table).where(*store.where(table, table.c.id == identity)).with_for_update())
            if not target:
                raise StoreError("stage_subject_not_found", 404)
            old = await store.one(select(R).where(*store.where(R, R.c.id == rid)))
            if old:
                if old["request_hash"] != intent:
                    raise StoreError("operation_key_conflict")
                return {"run_id": rid, "input_artifact_id": old["input_artifact_id"], "newly_claimed": False}
            if kind == "incident_diagnosis" and dispatch_context is not None and target["handling_status"] == "resolved":
                from .analysis_dispatch_types import PreparationSkipped
                from .analysis_task_store import AnalysisTaskStore

                tasks = AnalysisTaskStore(store.db, tenant_id, dispatch_context.repository.service.policy)
                await tasks.skip_preparation(dispatch_context.attempt["id"], "closed_before_start")
                return PreparationSkipped("closed_before_start")
            from .runtime_policy import active_policy
            if kind == "incident_diagnosis" and producer == INCIDENT_EXECUTOR_VERSION:
                from .subject_risk_opinions import initialize_for_analysis
                await initialize_for_analysis(store, "incident", identity)
            with_queries = kind == "incident_diagnosis" and producer == INCIDENT_EXECUTOR_VERSION
            source = frozen_source if dispatch_context is not None else await source_input(
                store, kind, identity, validated_triage=producer == INCIDENT_EXECUTOR_VERSION,
                with_queries=with_queries, with_citation_quality=producer == INCIDENT_EXECUTOR_VERSION)
            if kind == "incident_diagnosis" and dispatch_context is not None:
                if freeze_input is not None:
                    from .analysis_dispatch_types import PreparationSkipped

                    source = await freeze_input(store, dispatch_context)
                    if isinstance(source, PreparationSkipped):
                        return source
                validate_selection(source, store.tenant_id, identity)
            if kind == "incident_diagnosis" and producer == INCIDENT_EXECUTOR_VERSION:
                from .stage_inputs import RISK_INPUT_VERSION
                source = {**source, "risk_input_version": RISK_INPUT_VERSION}
            if not source["members"]:
                raise StoreError("stage_members_required", 422)
            now, input_id = await store.now(), uuid4()
            if limits is None:
                from .runtime_policy import active_policy
                policy = active_policy()
                limits = getattr(policy, kind).limits(now, policy.identity)
            run = {"id": rid, "kind": kind, key: identity}
            policy_id = uuid5(rid, "runtime-policy")
            from .baseline_context import reference
            await artifact(store, run, policy_id, "source_snapshot", active_policy().snapshot(), now, [],
                schema_version="socai2.runtime-policy.v1")
            await artifact(store, run, input_id, "input_snapshot", source, now,
                [reference("artifact", policy_id, "execution_receipt")])
            await store.db.execute(insert(R).values(**run, tenant_id=tenant_id,
                title="告警基本分析" if kind == "alert_basic" else "事件诊断", purpose="source-scoped analysis",
                trigger="refresh", state="running", operation_key=str(operation_key), request_hash=intent,
                input_artifact_id=input_id, executor_version=producer, requested_at=now, started_at=now,
                limits=limits.model_dump(mode="json"), requested_by=requested_by))
            if dispatch_context is not None:
                await dispatch_context.bind_in_transaction(store, rid, input_digest=digest(source.get("change_view", source)), policy_artifact_id=policy_id)
            if kind == "incident_diagnosis":
                rev = (await store.db.execute(select(func.coalesce(func.max(D.c.revision), 0)).where(
                    *store.where(D, D.c.incident_id == identity)))).scalar_one() + 1
                await store.db.execute(insert(D).values(id=uuid5(rid, "diagnosis"), tenant_id=tenant_id,
                    incident_id=identity, source_run_id=rid, revision=rev, state="running",
                    input_artifact_id=input_id, source_fingerprint=digest(source), producer=producer, requested_at=now))
                if producer == INCIDENT_EXECUTOR_VERSION:
                    from .subject_risk_opinions import freeze
                    claimed = await store.one(select(R).where(*store.where(R, R.c.id == rid)))
                    await freeze(store, claimed, selected_members={m["alert"]["id"]:
                        m["material"]["id"] if m["material"] else None for m in source["members"]})
        return {"run_id": rid, "input_artifact_id": input_id, "newly_claimed": True}

    async def locked(self, store, run_id):
        run = await store.one(select(R).where(*store.where(R, R.c.id == run_id)))
        if not run or run["kind"] not in {"alert_basic", "incident_diagnosis"}:
            raise StoreError("stage_run_not_found", 404)
        table, key = parent(run["kind"])
        target = await store.one(select(table).where(*store.where(table, table.c.id == run[key])).with_for_update())
        run = await store.one(select(R).where(*store.where(R, R.c.id == run_id)).with_for_update())
        source = (await store.db.execute(select(F.c.content_json).where(*store.where(F, F.c.id == run["input_artifact_id"])))).scalar_one()
        return run, target, source

    async def finish(self, tenant_id, run_id, output: AlertOutput | IncidentOutput, *, execution_step_id=None,
                     validated_members=None, alert_delivery_state=None, incident_delivery_state=None,
                     alert_answer_complete=False):
        payload = output.model_dump(mode="json")
        if isinstance(output, AlertOutput) and output.attck_mappings is None:
            payload.pop("attck_mappings")  # Preserve the publication hash for old replies.
        if isinstance(output, IncidentOutput) and output.business_verdict is None:
            # Preserve the publication hash used by saved pre-verdict replies.
            payload.pop("business_verdict")
        async with self.transaction(tenant_id) as store:
            run, target, source = await self.locked(store, run_id)
            is_alert = run["kind"] == "alert_basic"
            if alert_delivery_state is not None and (not is_alert or alert_delivery_state not in {"complete", "partial"}):
                raise StoreError("alert_delivery_state_invalid", 422)
            if incident_delivery_state is not None and (is_alert or incident_delivery_state not in {"complete", "partial"}):
                raise StoreError("incident_delivery_state_invalid", 422)
            if is_alert != isinstance(output, AlertOutput):
                raise StoreError("stage_output_kind_mismatch", 422)
            receipt_id = uuid5(run_id, "publication")
            old = await store.one(select(F.c.content_json).where(*store.where(F, F.c.id == receipt_id)))
            if old:
                if old["content_json"]["output_hash"] != digest(payload):
                    raise StoreError("stage_publication_conflict")
                return old["content_json"]["outcome"]
            if run["state"] != "running":
                raise StoreError("stage_run_not_running")
            tool_refs, query_receipts = {}, []
            steps = m.RunSteps.__table__
            if run["executor_version"] == ALERT_EXECUTOR_VERSION:
                from .baseline_enrichment import citation_roles
                rows = (await store.db.execute(select(F).join(steps,
                    (steps.c.tenant_id == F.c.tenant_id) & (steps.c.run_id == F.c.run_id)
                    & (steps.c.id == F.c.step_id) & (steps.c.output_artifact_id == F.c.id)).where(
                    *store.where(F, F.c.run_id == run_id, F.c.alert_id == run["alert_id"],
                        F.c.kind == "tool_response", F.c.schema_version == ALERT_EXECUTOR_VERSION),
                    steps.c.kind == "tool").order_by(steps.c.seq))).mappings().all()
                for row in rows:
                    body = row["content_json"]
                    if row["material_state"] != "complete" or digest(body) != row["sha256"] or len(encoded(body)) != row["size_bytes"]:
                        raise StoreError("stage_query_receipt_invalid", 422)
                    query_receipts.append((row["id"], body))
                    if body.get("state") == "completed":
                        tool_refs[str(row["id"])] = citation_roles(body)
            if not is_alert and "query_receipts_version" in source:
                from .incident_query_receipts import reference_roles
                tool_refs = reference_roles(source)
            if "attck_mappings" in payload:
                core = {k: v for k, v in payload.items() if k != "attck_mappings"}
                validate_refs(core, source, run["input_artifact_id"], tool_refs)
                attck_mappings = []
                for mapping in payload["attck_mappings"]:
                    if any(ref["role"] not in BEHAVIOR_ROLES for ref in mapping["source_refs"]):
                        continue
                    try:
                        validate_refs(mapping, source, run["input_artifact_id"], tool_refs)
                    except StoreError:
                        continue
                    attck_mappings.append(mapping)
            else:
                validate_refs(payload, source, run["input_artifact_id"], tool_refs)
                attck_mappings = None
            if execution_step_id is not None:
                step = await store.one(select(steps).where(*store.where(steps, steps.c.run_id == run_id,
                    steps.c.id == execution_step_id, steps.c.kind == "stage", steps.c.state == "running")))
                active = await store.one(select(steps.c.id).where(*store.where(steps, steps.c.run_id == run_id,
                    steps.c.id != execution_step_id, steps.c.state.in_(["planned", "running", "unknown"]))).limit(1))
                if not step or active:
                    raise StoreError("stage_execution_not_ready")
            table, key = parent(run["kind"])
            batch = not is_alert and execution_step_id is not None and step["name"] == BATCH_STAGE
            if is_alert:
                fresh = await input_current(store, run, source)
            pointer = "latest_triage_id" if is_alert else "latest_diagnosis_id"
            result_table = AS if is_alert else D
            newer = False
            if target[pointer]:
                prior = await store.one(select(R.c.started_at).join(result_table, result_table.c.source_run_id == R.c.id).where(
                    *store.where(result_table, result_table.c.id == target[pointer]), R.c.tenant_id == tenant_id))
                newer = bool(prior and prior["started_at"] > run["started_at"])
            now, result_id = await store.now(), uuid5(run_id, "assessment" if is_alert else "diagnosis")
            refs = payload["source_refs"]
            from .program_facts import stage_facts
            facts = stage_facts(source, run["input_artifact_id"], run["started_at"].isoformat(),
                queries=query_receipts if run["executor_version"] == ALERT_EXECUTOR_VERSION else None)
            if is_alert:
                explanation = {"schema_version": VERSION, "body": output.explanation,
                    "generation_method": output.generation_method, "generated_at": now.isoformat(),
                    "source_refs": refs, "recommendations": payload["recommendations"], "limitations": output.limitations,
                    "program_facts": facts}
                if attck_mappings or payload.get("attck_mappings") == []:
                    explanation.update(attck_mappings=attck_mappings, attck_catalog_version=CATALOG_VERSION)
                explain_id = uuid5(run_id, "explanation")
                await artifact(store, run, explain_id, "alert_explanation", explanation, now, refs)
                await store.db.execute(insert(AS).values(id=result_id, tenant_id=tenant_id, alert_id=run[key], kind="triage",
                    input_material_id=UUID(source["members"][0]["material"]["id"]) if source["members"][0]["material"] else None,
                    source_run_id=run_id, verdict=output.verdict, rationale=output.rationale, confidence=output.confidence,
                    score_state=output.score_state, recommendations=payload["recommendations"], producer=run["executor_version"],
                    actor={"type": "service", "user_id": None, "name_snapshot": None, "service_name": run["executor_version"],
                        "service_version": VERSION}, assessed_at=now, operation_key=str(run_id)))
            else:
                from .incident_delivery import assess
                delivery = assess(source, output=payload, members=validated_members)
                if incident_delivery_state == "partial":
                    delivery["state"] = "partial"
                    delivery["reasons"].append("stage_output_incomplete_see_stage_delivery")
                diagnosis = {"conclusion": output.conclusion, "validation_state": "accepted", "findings": payload["findings"],
                             "source_refs": refs, "limitations": output.limitations, "program_facts": facts,
                             "delivery_assessment": delivery}
                await store.db.execute(update(D).where(*store.where(D, D.c.id == result_id)).values(state="completed",
                    summary=output.summary, diagnosis=diagnosis, open_questions=payload["open_questions"], generated_at=now,
                    business_verdict=output.business_verdict))
                # Recheck after saving the answer, before advancing the pointer.
                fresh = (target["handling_status"] != "resolved"
                         and await input_current(store, run, source, batch=batch))
            adopted = fresh and not newer
            escalation_decision = None
            if (is_alert and adopted and run["executor_version"] == ALERT_EXECUTOR_VERSION
                    and run["requested_by"] is None and execution_step_id is not None
                    and alert_delivery_state == "complete" and alert_answer_complete
                    and output.verdict in {"benign", "false_positive"} and not output.recommendations):
                from .runtime_policy import execution_policy
                threshold = execution_policy("alert_io").alert_io.config.get("no_escalation_min_confidence")
                if threshold is not None and output.confidence is not None and output.confidence >= threshold:
                    escalation_decision = "not_escalated"
            if adopted:
                values = {pointer: result_id}
                if is_alert:
                    values["latest_explanation_id"] = explain_id
                    values["business_updated_at"] = func.greatest(A.c.business_updated_at, now)
                    values["row_version"] = A.c.row_version + 1
                await store.db.execute(update(table).where(*store.where(table, table.c.id == run[key])).values(**values))
                if is_alert:
                    # Same Alert -> Incident order as Fusion. Serializes member
                    # analysis changes with an incident publication's fingerprint.
                    await store.db.execute(text("""UPDATE socai2.incidents SET business_updated_at=greatest(business_updated_at,:now),
                        row_version=row_version+1 WHERE tenant_id=:tenant AND id IN
                        (SELECT incident_id FROM socai2.incident_alerts WHERE tenant_id=:tenant AND alert_id=:alert)"""),
                        {"now": now, "tenant": tenant_id, "alert": run[key]})
            outcome = {"result_id": str(result_id), "adopted": adopted,
                "reason": "current" if adopted else "input_changed" if not fresh else "newer_result_exists"}
            if batch:
                outcome["current_at_commit"] = fresh
            await artifact(store, run, receipt_id, "source_snapshot", {"output_hash": digest(payload),
                "output": payload, "outcome": outcome, **({"delivery_assessment": delivery} if not is_alert else {})}, now, refs)
            await store.db.execute(update(R).where(*store.where(R, R.c.id == run_id)).values(state="completed", ended_at=now,
                escalation_decision=escalation_decision,
                stop_reason="stage_output_saved", delivery_state=(alert_delivery_state or "partial") if is_alert else delivery["state"], row_version=R.c.row_version + 1))
            if execution_step_id is not None:
                await store.db.execute(update(steps).where(*store.where(steps, steps.c.id == execution_step_id)).values(
                    state="completed", ended_at=now, output_artifact_id=receipt_id))
            if is_alert and adopted and self.on_alert_published is not None:
                await self.on_alert_published(store, run[key], run_id, result_id)
            if not is_alert:
                from .subject_risk_opinions import apply_saved
                await apply_saved(store, run, incident_current=adopted)
                if adopted and self.on_incident_published is not None:
                    await self.on_incident_published(store, run[key], run_id, result_id)
        # The publication has committed. Knowledge maintenance cannot alter it.
        from .knowledge_sync import after_triage
        await after_triage(self, tenant_id, run, outcome)
        return outcome

    async def execute_alert(self, tenant_id, alert_id, operation_key: UUID, *, gateway=None, query=None, requested_by=None):
        """Trusted server entry: frozen A only; no Case run or legacy side effects."""
        from .alert_basic_executor import AlertBasicExecutor
        return await AlertBasicExecutor(self, gateway=gateway, query=query).execute(tenant_id, alert_id, operation_key, requested_by=requested_by)

    async def execute_incident(self, tenant_id, incident_id, operation_key: UUID, *, gateway=None, requested_by=None):
        """Trusted I entry: aggregate frozen members; no A query or Case start."""
        from .incident_diagnosis_executor import IncidentDiagnosisExecutor
        return await IncidentDiagnosisExecutor(self, gateway=gateway).execute(tenant_id, incident_id, operation_key, requested_by=requested_by)

    async def stop(self, tenant_id, run_id, *, state, code):
        if state not in {"failed", "cancelled", "unknown"} or not code.strip():
            raise StoreError("stage_stop_invalid", 422)
        async with self.transaction(tenant_id) as store:
            run, _, _ = await self.locked(store, run_id)
            if run["state"] == state and run["stop_reason"] == code:
                return
            if run["state"] not in {"running", "unknown"}:
                raise StoreError("stage_run_terminal")
            now = await store.now()
            await store.db.execute(update(R).where(*store.where(R, R.c.id == run_id)).values(state=state,
                ended_at=None if state == "unknown" else now, stop_reason=code, row_version=R.c.row_version + 1))
            if run["kind"] == "incident_diagnosis":
                await store.db.execute(update(D).where(*store.where(D, D.c.source_run_id == run_id)).values(
                    state=state, error={"code": code}))

    async def freshness(self, tenant_id, run_id):
        async with self.transaction(tenant_id, readonly=True) as store:
            run = await store.one(select(R).where(*store.where(R, R.c.id == run_id)))
            if not run:
                raise StoreError("stage_run_not_found", 404)
            parent(run["kind"])
            art = await store.one(select(F.c.content_json).where(*store.where(F,
                F.c.id == run["input_artifact_id"], F.c.run_id == run_id, F.c.kind == "input_snapshot")))
            if not art or not isinstance(art["content_json"], dict):
                return False
            plan = run["kind"] == "incident_diagnosis" and await store.one(select(F.c.id).where(*store.where(
                F, F.c.run_id == run_id, F.c.id == uuid5(run_id, PLAN_SCHEMA), F.c.schema_version == PLAN_SCHEMA)))
            return await input_current(store, run, art["content_json"], batch=bool(plan))
