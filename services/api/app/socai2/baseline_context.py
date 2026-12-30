"""C1 source selection and frozen context. This is not a model prompt.

Mutable pointers and their rows are selected in ONE PostgreSQL statement. Raw
materials remain in their immutable versions, and are read by exact ID later.
"""
from typing import Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    Field,
    JsonValue,
    ValidationError,
    field_validator,
    model_serializer,
)
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy import text

from . import baseline_basis, case_incident_material, human_task_sources
from .baseline_contracts import Contract, Question, Scope
from .case_incident_scope import freeze as freeze_diagnosis_scope
from .stage_inputs import Freshness, same_material_triage_sql

SCHEMA = "socai2.baseline-context.v1"
PROJECTION = "socai2.baseline-manifest.v2"
GUIDANCE_VERSION = "socai2.case-evidence-guidance.v1"
GuidanceVersion = Literal["socai2.case-evidence-guidance.v1"]
STATEMENT_SUPPORT_KEY = "case_statement_support_version"
STATEMENT_SUPPORT_VERSION = "socai2.case-statement-support.v1"
StatementSupportVersion = Literal["socai2.case-statement-support.v1"]


def statement_support_binding(owner):
    """Only omission selects historical rules. Neither an explicit null nor a future version can."""
    if isinstance(owner, dict):
        if STATEMENT_SUPPORT_KEY not in owner:
            return {}
        version = owner[STATEMENT_SUPPORT_KEY]
    else:
        version = getattr(owner, STATEMENT_SUPPORT_KEY, None)
        if version is None and STATEMENT_SUPPORT_KEY not in getattr(owner, "model_fields_set", ()):
            return {}
    if version != STATEMENT_SUPPORT_VERSION:
        raise ValueError("unsupported case statement support protocol")
    return {STATEMENT_SUPPORT_KEY: version}


def feedback_validity(revision, member_ids, owners=None):
    """Keep historical scope literal; never expand 'whole_case' to new members."""
    reasons = []
    if revision["state"] != "completed" or not (revision.get("result_text") or "").strip():
        reasons.append("feedback_not_submitted")
    try:
        scope = Scope.model_validate(revision.get("result_scope"))
    except ValidationError:
        reasons.append("feedback_scope_not_provided_or_invalid")
    else:
        declared = set(map(str, scope.alert_ids))
        if not declared:
            reasons.append("feedback_scope_empty")
        if declared - set(map(str, member_ids)):
            reasons.append("feedback_scope_extends_beyond_case")
    reasons.extend(dict.fromkeys(human_task_sources.source_gaps(revision, owners or {}, member_ids)))
    return not reasons, reasons


class AlertInput(Contract):
    alert: dict[str, JsonValue]
    membership: dict[str, JsonValue]
    material: dict[str, JsonValue] | None
    source_refs: list[dict[str, JsonValue]]
    objects: list[dict[str, JsonValue]]
    triage: dict[str, JsonValue] | None
    feedback: dict[str, JsonValue] | None
    limitations: list[str]
    # Defaults preserve parsing of historical frozen v1 contexts.
    triage_freshness: Freshness = "unverified"
    triage_usable: bool | None = None
    triage_run_state: str | None = None
    queries: list[dict[str, JsonValue]] = Field(default_factory=list)


class IncidentInput(Contract):
    incident: dict[str, JsonValue]
    linked_from_case: bool
    member_ids: list[UUID]
    case_member_ids: list[UUID]
    member_links: list[dict[str, JsonValue]]
    diagnosis: dict[str, JsonValue] | None
    diagnosis_usable: bool
    limitations: list[str]
    diagnosis_freshness: Freshness = "unverified"
    diagnosis_scope: dict[str, JsonValue] | None = None
    analysis_material: dict[str, JsonValue] | None = None


class TaskInput(Contract):
    task_id: UUID
    revision: dict[str, JsonValue]
    usable_feedback: bool
    limitations: list[str]


class Omission(Contract):
    section: str
    source_id: UUID | None
    reason: str


class Context(Contract):
    schema_version: Literal["socai2.baseline-context.v1"]
    case_id: UUID
    captured_at: AwareDatetime
    scope: Scope
    case: dict[str, JsonValue]
    alerts: dict[str, AlertInput]
    incidents: dict[str, IncidentInput]
    tasks: dict[str, TaskInput]
    current_assessment: dict[str, JsonValue] | None
    assessment_members: list[dict[str, JsonValue]]
    assessment_sources: list[dict[str, JsonValue]]
    prior_results: dict[str, dict[str, JsonValue]]
    adopted_task_revisions: dict[str, dict[str, JsonValue]]
    adopted_artifacts: dict[str, dict[str, JsonValue]]
    questions: list[Question]
    omissions: list[Omission]
    # Only these paths may be cited through this context artifact. A diagnosis
    # remains prior analysis; completing a human task never makes it observation.
    citation_roles: dict[str, Literal["source_label", "prior_analysis", "human_statement", "execution_receipt"]]
    basis: dict[str, JsonValue] | None = None
    query_receipts_version: str | None = None
    case_input_profile: dict[str, str] | None = None
    # Older immutable snapshots omit the key entirely. Explicit null is invalid.
    case_guidance_version: GuidanceVersion | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    case_statement_support_version: StatementSupportVersion | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    # Execution receipt only; business model views select their own fields.
    query_preparation: dict[str, JsonValue] | None = None
    update_context: dict[str, JsonValue] | None = None

    @model_serializer(mode="wrap")
    def serialize_context(self, handler):
        data = handler(self)
        if self.basis is None:
            data.pop("basis", None)
        if self.case_guidance_version is None:
            data.pop("case_guidance_version", None)
        if self.case_statement_support_version is None:
            data.pop(STATEMENT_SUPPORT_KEY, None)
        return data

    @field_validator("case_statement_support_version", mode="before")
    @classmethod
    def known_statement_support(cls, value):
        if value != STATEMENT_SUPPORT_VERSION:
            raise ValueError("unsupported case statement support protocol")
        return value

    @field_validator("case_guidance_version", mode="before")
    @classmethod
    def known_guidance(cls, value):
        if value != GUIDANCE_VERSION:
            raise ValueError("unsupported case guidance")
        return value


CAPTURE_SQL = """
WITH c AS MATERIALIZED (
 SELECT * FROM socai2.cases WHERE tenant_id=:tenant AND id=:case
), a AS MATERIALIZED (
 SELECT a.* FROM socai2.alerts a JOIN socai2.case_alerts ca
 ON ca.tenant_id=a.tenant_id AND ca.alert_id=a.id
 WHERE ca.tenant_id=:tenant AND ca.case_id=:case
), current_judgment AS MATERIALIZED (
 SELECT j.* FROM socai2.case_assessments j JOIN c ON j.id=c.current_assessment_id
 WHERE j.tenant_id=:tenant AND j.case_id=:case
), judgment_sources AS MATERIALIZED (
 SELECT s.* FROM socai2.case_assessment_sources s JOIN current_judgment j ON j.id=s.assessment_id
 WHERE s.tenant_id=:tenant AND s.case_id=:case
), current_feedback AS MATERIALIZED (
 SELECT v.* FROM socai2.tasks t JOIN socai2.task_revisions v ON v.id=t.current_revision_id AND v.task_id=t.id
 AND v.tenant_id=t.tenant_id AND v.case_id=t.case_id WHERE t.tenant_id=:tenant AND t.case_id=:case
), adopted_feedback AS MATERIALIZED (
 SELECT v.* FROM socai2.task_revisions v WHERE v.tenant_id=:tenant AND v.case_id=:case
 AND v.id IN (SELECT task_revision_id FROM judgment_sources)
), relevant_incidents AS MATERIALIZED (
 SELECT incident_id FROM socai2.case_incidents WHERE tenant_id=:tenant AND case_id=:case
 UNION SELECT ia.incident_id FROM socai2.incident_alerts ia JOIN a ON a.id=ia.alert_id
 WHERE ia.tenant_id=:tenant
)
SELECT jsonb_build_object(
 'captured_at',clock_timestamp(), 'case',(SELECT to_jsonb(c) FROM c),
 'alerts',COALESCE((SELECT jsonb_object_agg(a.id::text,jsonb_build_object(
   'alert',to_jsonb(a), '_basis',socai2.baseline_member_basis(a.tenant_id,a.id),
   'membership',(SELECT to_jsonb(ca) || CASE WHEN ca.membership_source='incident_link' AND EXISTS (
       SELECT FROM socai2.activities op JOIN socai2.activity_targets tgt
         ON tgt.tenant_id=op.tenant_id AND tgt.activity_id=op.id AND tgt.case_id=op.subject_case_id
       WHERE op.tenant_id=ca.tenant_id AND op.action='case_event_followed'
         AND op.operation_id=ca.source_operation_id AND tgt.result_state='succeeded'
         AND tgt.after_value#>'{operation_receipt,outcome,allocations}' @>
           jsonb_build_array(jsonb_build_object('case_id',ca.case_id,'added_alert_ids',jsonb_build_array(ca.alert_id)))
     ) THEN jsonb_build_object('query_scope_pending',true) ELSE '{}'::jsonb END FROM socai2.case_alerts ca
      WHERE ca.tenant_id=:tenant AND ca.case_id=:case AND ca.alert_id=a.id),
   'material',(SELECT jsonb_build_object('id',m.id,'revision',m.revision,
      'received_at',m.received_at,'source_version',m.source_version,
      'detection',m.detection,'enrichment',m.enrichment,'source_scope',m.source_scope,
      'material_state',m.material_state,'sha256',m.sha256,'retention',m.retention,
      'has_raw',NULLIF(m.raw_text,'') IS NOT NULL
        OR (m.raw_json IS NOT NULL AND m.raw_json<>'null'::jsonb)
        OR (m.ocsf_json IS NOT NULL AND m.ocsf_json<>'null'::jsonb))
      FROM socai2.alert_materials m WHERE m.tenant_id=:tenant AND m.alert_id=a.id AND m.id=a.latest_material_id),
   'source_refs',COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.id) FROM socai2.alert_source_refs s
      WHERE s.tenant_id=:tenant AND s.alert_id=a.id AND s.material_id=a.latest_material_id),'[]'),
   'objects',COALESCE((SELECT jsonb_agg(to_jsonb(o) ORDER BY o.object_key,o.id) FROM socai2.alert_objects o
      WHERE o.tenant_id=:tenant AND o.alert_id=a.id AND o.material_id=a.latest_material_id),'[]'),
   'triage_freshness',__TRIAGE_FRESHNESS__,
   'triage',(SELECT to_jsonb(t) FROM socai2.alert_assessments t WHERE t.tenant_id=:tenant
      AND t.alert_id=a.id AND t.id=a.latest_triage_id AND t.kind='triage'),
   'feedback',(SELECT to_jsonb(t) FROM socai2.alert_assessments t WHERE t.tenant_id=:tenant
      AND t.alert_id=a.id AND t.id=a.latest_feedback_id AND t.kind='human_feedback')
 ) ORDER BY a.id) FROM a),'{}'),
 'incidents',COALESCE((SELECT jsonb_object_agg(i.id::text,jsonb_build_object(
   'incident',to_jsonb(i), '_generation',socai2.basis_generation(i.tenant_id,'incident',i.id),
   'linked_from_case',EXISTS(SELECT 1 FROM socai2.case_incidents ci
      WHERE ci.tenant_id=:tenant AND ci.case_id=:case AND ci.incident_id=i.id),
   'member_ids',COALESCE((SELECT jsonb_agg(ia.alert_id ORDER BY ia.alert_id) FROM socai2.incident_alerts ia
      WHERE ia.tenant_id=:tenant AND ia.incident_id=i.id),'[]'),
   'member_links',COALESCE((SELECT jsonb_agg(to_jsonb(ia) ORDER BY ia.alert_id)
      FROM socai2.incident_alerts ia JOIN a ON a.id=ia.alert_id
      WHERE ia.tenant_id=:tenant AND ia.incident_id=i.id),'[]'),
   '_terminal_material',__TERMINAL_MATERIAL__
 ) ORDER BY i.id) FROM socai2.incidents i JOIN relevant_incidents ri ON ri.incident_id=i.id
 WHERE i.tenant_id=:tenant),'{}'),
 'tasks',COALESCE((SELECT jsonb_object_agg(v.task_id::text,jsonb_build_object('task_id',v.task_id,'revision',to_jsonb(v),
   '_generation',socai2.basis_generation(v.tenant_id,'task',v.task_id))
   ORDER BY v.task_id) FROM current_feedback v),'{}'),
 '_feedback_owners',__FEEDBACK_OWNERS__,
 'current_assessment',(SELECT to_jsonb(j) FROM current_judgment j),
 'assessment_members',COALESCE((SELECT jsonb_agg(to_jsonb(m) ORDER BY m.alert_id)
   FROM socai2.case_assessment_members m JOIN current_judgment j ON j.id=m.assessment_id
   WHERE m.tenant_id=:tenant AND m.case_id=:case),'[]'),
 'assessment_sources',COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.id) FROM judgment_sources s),'[]'),
 'prior_results',COALESCE((SELECT jsonb_object_agg(r.id::text,
   to_jsonb(r)||jsonb_build_object('member_deliveries',COALESCE((SELECT jsonb_agg(to_jsonb(m) ORDER BY m.alert_id)
      FROM socai2.result_members m WHERE m.tenant_id=:tenant AND m.result_id=r.id),'[]')) ORDER BY r.id)
   FROM socai2.results r WHERE r.tenant_id=:tenant AND r.case_id=:case
   AND (r.id=CAST(:comparison AS uuid) OR r.id IN (SELECT result_id FROM judgment_sources))),'{}'),
 'adopted_task_revisions',COALESCE((SELECT jsonb_object_agg(v.id::text,to_jsonb(v) ORDER BY v.id)
   FROM adopted_feedback v),'{}'),
 'adopted_artifacts',COALESCE((SELECT jsonb_object_agg(f.id::text,
   to_jsonb(f)-ARRAY['content_json','content_text','blob_ref'] ORDER BY f.id)
   FROM socai2.artifacts f WHERE f.tenant_id=:tenant AND f.case_id=:case
   AND f.id IN (SELECT artifact_id FROM judgment_sources)),'{}')
)
"""


CAPTURE_SQL = CAPTURE_SQL.replace("__TRIAGE_FRESHNESS__", same_material_triage_sql("a.id", "a.latest_triage_id"))
CAPTURE_SQL = CAPTURE_SQL.replace("__FEEDBACK_OWNERS__", human_task_sources.SOURCE_SQL)
CAPTURE_SQL = CAPTURE_SQL.replace("__TERMINAL_MATERIAL__", case_incident_material.source_sql())


QUESTIONS = (
    ("detection_facts", "原始记录支持哪些行为和对象？", "原始材料和具体来源；检测标签本身不是攻击事实"),
    ("member_relationships", "成员告警之间有哪些已证实的行为联系？", "同对象、时间邻近与有证据的行为连接分开"),
    ("behavior_nature", "恶意、正常或误操作等解释分别有哪些依据和反证？", "可追溯行为证据与替代解释；不以单个标签或分数定性"),
    ("authorization", "谁确认了哪些行为、对象和时间的授权？", "明确授权材料或人工反馈及适用范围；未提供不等于不存在"),
    ("impact", "哪些影响已经观察到，哪些只是待核的可能影响？", "影响对象、行为与证据；图可达不等于受影响"),
    ("coverage", "还有哪些未处理成员、来源缺口、矛盾和后续事项？", "全部成员的读取/分析覆盖、工具状态与明确限制"),
)


async def capture(db, tenant_id, case_id, request, *, incident_policy=None) -> Context:
    """Called with the Case and pending Run locked, before any Run input freezes."""
    from . import case_query_snapshot
    from .runtime_policy import execution_policy

    profile = execution_policy("case_io").case_io
    sql = case_query_snapshot.capture_sql(CAPTURE_SQL)
    raw = (await db.execute(text(sql), {"tenant": tenant_id, "case": case_id,
        "incident_limit": incident_policy.max_alerts_per_diagnosis if incident_policy is not None else None,
        "comparison": request.comparison_result_id})).scalar_one()
    raw["case_input_profile"] = profile.identity
    raw["case_guidance_version"] = GUIDANCE_VERSION
    raw[STATEMENT_SUPPORT_KEY] = STATEMENT_SUPPORT_VERSION
    omissions, roles = [], {"$.case": "source_label"}

    def omit(section, source_id, reason):
        omissions.append(Omission(section=section, source_id=source_id, reason=reason))

    member_ids = set(raw["alerts"])
    basis = {"version": baseline_basis.VERSION, "alerts": {}, "incidents": {}, "tasks": {}}
    raw["basis"] = basis
    from .evidence_qualification import assessment_matches
    for aid, item in raw["alerts"].items():
        basis["alerts"][aid] = baseline_basis.member_basis(item.pop("_basis", None))
        reasons = []
        material = item["material"]
        if material is None:
            reasons.append("source_material_not_available")
        elif material["material_state"] != "complete" or not material["has_raw"]:
            reasons.append("source_material_" + (material["material_state"] if material["has_raw"] else "no_raw"))
        for name, pointer in [("triage", "latest_triage_id"), ("feedback", "latest_feedback_id")]:
            value = item[name]
            if value:
                if not assessment_matches(value, item["alert"], material):
                    reasons.append(name + "_different_material_version")
                    continue
                roles[f"$.alerts.{aid}.{name}"] = "prior_analysis" if name == "triage" else "human_statement"
            elif item["alert"][pointer]:
                reasons.append(name + "_reference_invalid")
        item["triage_usable"] = bool(f"$.alerts.{aid}.triage" in roles and item["triage_freshness"] == "current")
        if profile:
            item["triage_usable"] = bool(item["triage_usable"] and item.get("triage_run_state") == "completed"
                and item["triage"]["input_material_id"] == item["alert"]["latest_material_id"])
        if item["triage"] and not item["triage_usable"]:
            if item["triage_freshness"] != "current":
                reasons.append("triage_input_" + item["triage_freshness"])
            elif profile and item.get("triage_run_state") != "completed":
                reasons.append("triage_run_not_completed")
            roles.pop(f"$.alerts.{aid}.triage", None)
        roles[f"$.alerts.{aid}.alert"] = "source_label"
        if item["alert"].get("event_time") is not None:
            roles[f"$.alerts.{aid}.alert.event_time"] = "source_label"
        roles[f"$.alerts.{aid}.membership"] = "execution_receipt"
        roles[f"$.alerts.{aid}.objects"] = "source_label"
        if material:
            roles[f"$.alerts.{aid}.material"] = "source_label"
        item["limitations"] = reasons
        for reason in reasons:
            omit("alerts", aid, reason)
    if not raw["case"].get("description"):
        omit("case", case_id, "description_not_provided")
    if not raw["incidents"]:
        omit("incidents", None, "no_linked_incident")
    from .baseline_store import BaselineStore

    store = BaselineStore(db, tenant_id)
    for iid, item in raw["incidents"].items():
        candidate = await case_incident_material.check_priority(store, item.pop("_terminal_material", None))
        item["analysis_material"], reasons = case_incident_material.freeze(iid, candidate, member_ids)
        material = item["analysis_material"]
        diagnosis = candidate.get("diagnosis") if candidate and material and material["receipt"]["use"]["conclusion_available"] else None
        item["diagnosis"] = diagnosis
        item["diagnosis_freshness"] = "current" if diagnosis else "unavailable"
        item["case_member_ids"] = sorted(set(item["member_ids"]) & member_ids)
        source = ({**candidate["input"], "source_run_id": candidate["run"]["id"],
                   "run_state": candidate["run"]["state"], "input_artifact_id": candidate["input"]["id"]}
                  if material else None)
        item["diagnosis_scope"], scope_reasons = freeze_diagnosis_scope(iid, diagnosis, source, member_ids)
        reasons.extend(scope_reasons)
        validity = (diagnosis.get("diagnosis") or {}).get("validation_state") if diagnosis else None
        item["diagnosis_usable"] = bool(diagnosis and diagnosis["state"] == "completed"
                                       and validity == "accepted" and item["diagnosis_scope"]
                                       and item["diagnosis_scope"]["case_covered_alert_ids"]
                                       and item["diagnosis_freshness"] == "current")
        bindings = case_incident_material.bindings(iid, item, member_ids)
        dependency = baseline_basis.incident_basis(item, candidate, bindings)
        if dependency:
            basis["incidents"][iid] = dependency
        item.pop("_generation", None)
        for path, binding in bindings.items():
            if binding.reason:
                if binding.reason not in reasons:
                    reasons.append(binding.reason)
            else:
                roles[path] = "prior_analysis"
        if set(item["member_ids"]) - member_ids:
            reasons.append("incident_scope_extends_beyond_case")
        if not item["case_member_ids"]:
            reasons.append("no_current_member_overlap")
        if not diagnosis:
            reasons.append("diagnosis_not_available")
        elif diagnosis["state"] != "completed":
            reasons.append("diagnosis_" + diagnosis["state"])
        elif validity != "accepted":
            reasons.append("diagnosis_not_validated")
        if diagnosis and item["diagnosis_freshness"] != "current":
            reasons.append("diagnosis_input_" + item["diagnosis_freshness"])
        if item["diagnosis_usable"]:
            roles[f"$.incidents.{iid}.diagnosis"] = "prior_analysis"
            if profile:
                base = f"$.incidents.{iid}.diagnosis"
                roles[base + ".summary"] = "prior_analysis"
                for key in ("conclusion", "limitations"):
                    if key in diagnosis["diagnosis"]:
                        roles[base + ".diagnosis." + key] = "prior_analysis"
                for index, _ in enumerate(diagnosis["diagnosis"].get("findings", [])):
                    roles[base + f".diagnosis.findings.{index}"] = "prior_analysis"
                for index, _ in enumerate(diagnosis.get("open_questions", [])):
                    roles[base + f".open_questions.{index}"] = "prior_analysis"
        roles[f"$.incidents.{iid}.incident"] = "source_label"
        roles[f"$.incidents.{iid}.member_links"] = "source_label"
        item["limitations"] = reasons
        for reason in reasons:
            omit("incidents", iid, reason)
    owners = raw.pop("_feedback_owners", {})
    for tid, item in raw["tasks"].items():
        revision = item["revision"]
        usable, reasons = feedback_validity(revision, member_ids, owners)
        generation = item.pop("_generation", None)
        if usable:
            basis["tasks"][tid] = generation
        item.update(usable_feedback=usable, limitations=reasons)
        roles[f"$.tasks.{tid}.revision"] = "human_statement" if usable else "execution_receipt"
        for reason in reasons:
            omit("tasks", revision["id"], reason)
    if not any(t["usable_feedback"] for t in raw["tasks"].values()):
        omit("tasks", None, "no_current_completed_feedback")
    judgment = raw["current_assessment"]
    if judgment:
        roles["$.current_assessment"] = "prior_analysis"
        if judgment["scope_revision"] != raw["case"]["scope_revision"]:
            omit("current_assessment", judgment["id"], "assessment_scope_outdated")
    for rid in raw["prior_results"]:
        roles[f"$.prior_results.{rid}"] = "prior_analysis"
    for vid in raw["adopted_task_revisions"]:
        revision = raw["adopted_task_revisions"][vid]
        usable, reasons = feedback_validity(revision, member_ids, owners)
        roles[f"$.adopted_task_revisions.{vid}"] = "human_statement" if usable else "execution_receipt"
        for reason in reasons:
            omit("adopted_task_revisions", vid, reason)
    for fid in raw["adopted_artifacts"]:
        roles[f"$.adopted_artifacts.{fid}"] = "execution_receipt"
    scope = Scope(kind="whole_case", alert_ids=sorted(member_ids), object_keys=sorted({
        obj["object_key"] for alert in raw["alerts"].values() for obj in alert["objects"]}),
        window_start=request.window_start, window_end=request.window_end, limitations=[])
    questions = [Question(id=key, text=question, scope=scope, evidence_requirements=[requirement],
        state="open", answer=None, evidence_refs=[], limitations=[]) for key, question, requirement in QUESTIONS]
    if profile:
        roles.update(case_query_snapshot.roles(raw))
    return Context(schema_version=SCHEMA, case_id=case_id, scope=scope,
                   questions=questions, omissions=omissions, citation_roles=roles, **raw)


def reference(kind, identity, role, path=None):
    return {"type": kind, "id": str(identity), "external": None, "source_path": path,
            "row_keys": [], "role": role}


def incident_artifacts(material):
    yield material["input"]
    if material["response"] is not None:
        yield material["response"]
    yield material["receipt_source"]
    yield from material["originals"]


def selected_refs(context):
    refs = [reference("alert_material", a.material["id"], "observation")
            for a in context.alerts.values() if a.material]
    task_ids = {t.revision["id"] for t in context.tasks.values() if t.usable_feedback}
    task_ids.update(vid for vid in context.adopted_task_revisions
                    if context.citation_roles[f"$.adopted_task_revisions.{vid}"] == "human_statement")
    refs += [reference("task_revision", tid, "human_statement") for tid in sorted(task_ids)]
    refs += [reference("result", rid, "prior_analysis") for rid in sorted(context.prior_results)]
    refs += [reference("artifact", fid, "prior_analysis") for fid in sorted(context.adopted_artifacts)]
    previous = (context.update_context or {}).get("previous_analysis_material")
    if previous:
        refs.append(reference("artifact", previous["artifact_id"], "execution_receipt"))
    for incident in context.incidents.values():
        material = incident.analysis_material
        if material:
            refs.extend(reference("artifact", row["id"], "execution_receipt") for row in incident_artifacts(material))
    return list({(ref["type"], ref["id"]): ref for ref in refs}.values())
