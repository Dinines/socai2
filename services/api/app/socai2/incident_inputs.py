"""Event selection and semantic update identity, separate from preserved raw inputs."""

from dataclasses import dataclass
from typing import Literal

CHANGE_VERSION = "socai2.incident-change.v2"
LEGACY_CHANGE_VERSION = "socai2.incident-change.v1"
SELECTION_VERSION = "socai2.incident-selection.v1"
PRIORITY_POLICY = "activity_priority"
BATCH_STAGE = "incident_batch_diagnosis"
PLAN_SCHEMA = "socai2.incident-batch-plan.v1"
# Only the mutable page columns. Material tags, detection labels, disposition
# and feedback stay in the comparison, including the original source tags.
BATCH_MANAGEMENT_FIELDS = ("owner_id", "assignment_state", "owner_source_value", "assigned_at", "tags")
BATCH_ALERT_MANAGEMENT_FIELDS = BATCH_MANAGEMENT_FIELDS + ("handling_status", "closed_at", "closed_by", "reopened_at")
MEASURED_CAPACITY_ERRORS = frozenset({"model_context_capacity_exceeded", "model_token_budget_insufficient"})


def batch_basis(source):
    """Compare frozen evidence independently of handling and execution metadata."""
    from .stage_inputs import RISK_OUTPUT_FIELDS

    view = {k: v for k, v in source.items() if k not in {
        "risk_input_version", "capacity_profile", "selection_priority"}}
    parent = {k: v for k, v in source["parent"].items() if k not in RISK_OUTPUT_FIELDS + BATCH_MANAGEMENT_FIELDS}
    # Assigning an open incident can move it into processing. Resolution
    # remains a separate barrier, as do alert disposition and actual evidence.
    if parent.get("handling_status") != "resolved":
        parent.pop("handling_status", None)
    view["parent"] = parent
    view["members"] = [{**member, "alert": {
        k: v for k, v in member["alert"].items() if k not in BATCH_ALERT_MANAGEMENT_FIELDS
    }} for member in source["members"]]
    if "input_selection" in source:
        view["input_selection"] = {k: v for k, v in source["input_selection"].items() if k != "captured_at"}
    return view


def frozen_priority(source):
    """Replay the frozen order, never the output of this diagnosis as its own input."""
    selection = source.get("input_selection", {})
    if selection.get("policy") == PRIORITY_POLICY:
        return selection["selected_alert_ids"]
    return None


def frozen_priority_sql(body):
    return f"""CASE WHEN {body}->'input_selection'->>'policy'='{PRIORITY_POLICY}'
          AND jsonb_typeof({body}->'input_selection'->'selected_alert_ids')='array'
          THEN {body}->'input_selection'->'selected_alert_ids' END"""


def selected_source_sql(source_sql, limit_sql, priority_sql=None):
    # Fragments are server-owned SQL, never caller supplied strings.
    source = source_sql.replace(
        "EXISTS\n   (SELECT 1 FROM socai2.incident_alerts l WHERE l.tenant_id=a.tenant_id AND l.alert_id=a.id AND l.incident_id=:id)",
        "a.id IN (SELECT alert_id FROM picked)")
    if priority_sql is None:
        # The default task path remains a bounded ordered scan with no JSON join.
        picked = f"""SELECT alert_id,linked_at FROM socai2.incident_alerts
        WHERE tenant_id=:tenant AND incident_id=:id
        ORDER BY linked_at DESC,alert_id ASC LIMIT ({limit_sql})"""
        policy, order = "'recently_linked'", "'linked_at_desc_alert_id_asc'"
        ordering = "linked_at DESC,alert_id ASC"
    else:
        # On history/C1 reads priority_sql is NULL for an older recent-order Run.
        picked = f"""SELECT l.alert_id,l.linked_at,p.rank FROM socai2.incident_alerts l
        LEFT JOIN jsonb_array_elements_text({priority_sql}) WITH ORDINALITY AS p(aid, rank)
          ON p.aid=l.alert_id::text
        WHERE l.tenant_id=:tenant AND l.incident_id=:id AND (({priority_sql}) IS NULL OR p.rank IS NOT NULL)
        ORDER BY p.rank,linked_at DESC,alert_id ASC LIMIT ({limit_sql})"""
        policy = f"CASE WHEN ({priority_sql}) IS NULL THEN 'recently_linked' ELSE '{PRIORITY_POLICY}' END"
        order = f"""CASE WHEN ({priority_sql}) IS NULL THEN 'linked_at_desc_alert_id_asc'
                    ELSE 'priority_severity_linked_at_desc_alert_id_asc' END"""
        ordering = "rank,linked_at DESC,alert_id ASC"
    return f"""WITH picked AS MATERIALIZED ({picked}),
      raw AS ({source})
      SELECT raw.jsonb_build_object || jsonb_build_object(
        'selection_version','{SELECTION_VERSION}',
        'input_selection',jsonb_build_object(
          'policy',{policy},'limit',({limit_sql}),'order',{order},
          'captured_at',statement_timestamp(),
          'total_member_count',(SELECT count(*) FROM socai2.incident_alerts WHERE tenant_id=:tenant AND incident_id=:id),
          'selected_count',(SELECT count(*) FROM picked),
          'omitted_count',(SELECT count(*) FROM socai2.incident_alerts WHERE tenant_id=:tenant AND incident_id=:id)-(SELECT count(*) FROM picked),
          'selected_alert_ids',coalesce((SELECT jsonb_agg(alert_id ORDER BY {ordering}) FROM picked),'[]'::jsonb)))
      FROM raw"""


def assessment_sql(value):
    return f"""CASE WHEN {value} IS NULL OR {value}='null'::jsonb THEN NULL ELSE
      jsonb_build_object('verdict',{value}->'verdict','rationale',{value}->'rationale',
        'confidence',{value}->'confidence','score_state',{value}->'score_state',
        'recommendations',coalesce((SELECT jsonb_agg(CASE WHEN jsonb_typeof(rec)='object' THEN rec-ARRAY['id','source_refs','source_ids','actor','created_at','updated_at'] ELSE rec END ORDER BY ord)
          FROM jsonb_array_elements(CASE WHEN jsonb_typeof({value}->'recommendations')='array'
          THEN {value}->'recommendations' END) WITH ORDINALITY AS recommendations(rec,ord)), '[]'::jsonb)) END"""


def change_view_sql(body):
    """One business projection, for both live acquisition and frozen originals."""
    triage = assessment_sql("member->'triage'")
    feedback = assessment_sql("member->'feedback'")
    return f"""jsonb_build_object('version','{CHANGE_VERSION}','members',
      coalesce((SELECT jsonb_agg(jsonb_build_object('alert_id',member->'alert'->'id',
        'material_id',member->'material'->'id','revision',member->'material'->'revision',
        'triage',CASE WHEN {body}->'triage_validation'->(member->'alert'->>'id')->>'usable'='true'
        THEN {triage} ELSE NULL END,'feedback',{feedback}) ORDER BY member->'alert'->>'id')
        FROM jsonb_array_elements(CASE WHEN jsonb_typeof({body}->'members')='array'
          THEN {body}->'members' END) member),'[]'::jsonb))"""


def checked_view_sql(body, subject):
    """Decode only a self-consistent original. Never join live materials to repair v1."""
    from .stage_inputs import TRIAGE_VALIDATION_VERSION, VERSION, known_versions_sql

    uuid = "^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
    return f"""(WITH original AS MATERIALIZED (
      SELECT {body} AS doc, {body}->'input_selection' AS sel, {body}->'change_view' AS saved,
             {body}->'selection_priority' AS plan, {change_view_sql(body)} AS projected
    ), members AS (
      SELECT m->'alert' AS a,m->'material' AS v,m->'membership' AS link,m->'triage' AS t,m->'feedback' AS h,
             doc->'triage_validation'->(m->'alert'->>'id') AS validation,
             plan->'directory'->(m->'alert'->>'id') AS slot
        FROM original, jsonb_array_elements(CASE WHEN jsonb_typeof(doc->'members')='array' THEN doc->'members' END) m
    )
    SELECT projected FROM original
    WHERE doc->>'version'='{VERSION}' AND doc->>'kind'='incident_diagnosis'
      AND {known_versions_sql('doc')}
      AND doc->>'selection_version'='{SELECTION_VERSION}'
      AND doc->>'triage_validation_version'='{TRIAGE_VALIDATION_VERSION}'
      AND (NOT (doc ? 'query_receipts_version') OR jsonb_typeof(doc->'triage_queries')='object')
      AND (NOT (doc ? 'triage_citation_quality_version') OR jsonb_typeof(doc->'triage_citation_quality')='object')
      AND doc->'parent'->>'tenant_id'=CAST(CAST(:tenant AS uuid) AS text)
      AND doc->'parent'->>'id'=CAST(CAST({subject} AS uuid) AS text)
      AND jsonb_typeof(sel->'limit')='number' AND sel->>'limit' ~ '^[1-9][0-9]{{0,17}}$'
      AND jsonb_typeof(sel->'captured_at')='string'
      AND sel->>'captured_at' ~ '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T[0-9]{{2}}:[0-9]{{2}}:'
      AND jsonb_typeof(sel->'omitted_count')='number' AND sel->>'omitted_count' ~ '^[0-9]{{1,18}}$'
      AND sel->'total_member_count'=to_jsonb((SELECT count(*) FROM members) +
          CASE WHEN sel->>'omitted_count' ~ '^[0-9]{{1,18}}$' THEN CAST(sel->>'omitted_count' AS bigint) END)
      AND jsonb_typeof(sel->'selected_alert_ids')='array'
      AND sel->'selected_count'=least(sel->'limit',sel->'total_member_count')
      AND sel->'selected_count'=to_jsonb((SELECT count(*) FROM members))
      AND (SELECT count(*)=count(DISTINCT a->>'id') AND count(*)>0 FROM members)
      AND (SELECT jsonb_agg(ident.aid ORDER BY ident.aid) FROM jsonb_array_elements(
            CASE WHEN jsonb_typeof(sel->'selected_alert_ids')='array' THEN sel->'selected_alert_ids' END) ident(aid))
          =(SELECT jsonb_agg(a->'id' ORDER BY a->'id') FROM members)
      AND ((sel->>'policy'='recently_linked' AND sel->>'order'='linked_at_desc_alert_id_asc' AND plan IS NULL)
        OR (sel->>'policy'='{PRIORITY_POLICY}' AND sel->>'order'='priority_severity_linked_at_desc_alert_id_asc'
            AND plan->>'version'='socai2.incident-priority.v1'
            AND plan->'selected_alert_ids'=sel->'selected_alert_ids'))
      AND NOT EXISTS (SELECT 1 FROM members WHERE (
          a->>'tenant_id'=CAST(CAST(:tenant AS uuid) AS text) AND v->'tenant_id'=a->'tenant_id'
          AND link->'tenant_id'=a->'tenant_id' AND link->'incident_id'=doc->'parent'->'id'
          AND link->'alert_id'=a->'id' AND v->'alert_id'=a->'id'
          AND a->>'id' ~ '{uuid}' AND v->>'id' ~ '{uuid}'
          AND a->'latest_material_id'=v->'id' AND jsonb_typeof(v->'revision')='number'
          AND v->>'revision' ~ '^[1-9][0-9]*$'
          AND jsonb_typeof(validation->'usable')='boolean'
          AND ((t='null'::jsonb AND validation->'usable'='false'::jsonb AND validation->'triage_id'='null'::jsonb)
            OR (t->'alert_id'=a->'id' AND t->'tenant_id'=a->'tenant_id' AND t->>'kind'='triage'
              AND t->'id'=validation->'triage_id' AND t->'source_run_id'=validation->'source_run_id'
              AND t ?& ARRAY['verdict','rationale','confidence','score_state','recommendations']
              AND jsonb_typeof(t->'recommendations') IN ('null','array')
              AND (validation->'usable'='false'::jsonb OR (t->'input_material_id'=v->'id'
                AND validation->>'freshness'='current'))))
          AND ((h='null'::jsonb AND a->'latest_feedback_id'='null'::jsonb)
            OR (h->'alert_id'=a->'id' AND h->'tenant_id'=a->'tenant_id'
                AND h->>'kind'='human_feedback' AND h->'id'=a->'latest_feedback_id'
                AND h ?& ARRAY['verdict','rationale','confidence','score_state','recommendations']
                AND jsonb_typeof(h->'recommendations') IN ('null','array')))
          AND (plan IS NULL OR (slot->>'status'='selected' AND slot->'material_id'=v->'id'
              AND slot->'revision'=v->'revision'))
        ) IS NOT TRUE)
      AND saved=CASE saved->>'version'
        WHEN '{CHANGE_VERSION}' THEN projected
        WHEN '{LEGACY_CHANGE_VERSION}' THEN jsonb_build_object('version','{LEGACY_CHANGE_VERSION}',
          'members',CASE WHEN sel->>'policy'='{PRIORITY_POLICY}' THEN projected->'members' ELSE
            (SELECT jsonb_agg(item-ARRAY['material_id','revision'] ORDER BY item->>'alert_id')
             FROM jsonb_array_elements(projected->'members') item) END) END)"""


@dataclass(frozen=True)
class Comparison:
    state: Literal["same", "changed", "unverifiable"]
    changes: tuple[dict, ...] = ()
    reason: str | None = None


def compare_views(original, current):
    """Inputs are verified SQL projections. Keep only change coordinates in the decision."""
    if original is None or current is None:
        return Comparison("unverifiable", reason="incident_selection_snapshot_invalid")
    old, new = ({m["alert_id"]: m for m in view["members"]} for view in (original, current))
    changes = []
    for aid in sorted(old.keys() | new.keys()):
        before, after = old.get(aid, {}), new.get(aid, {})
        fields = [key for key in ("material_id", "revision", "triage", "feedback")
                  if before.get(key) != after.get(key)
                  and (key not in {"triage", "feedback"} or after.get(key) is not None)] if before and after else ["selection"]
        if fields:
            changes.append({"alert_id": aid, "fields": fields,
                "before": (before.get("material_id"), before.get("revision")),
                "after": (after.get("material_id"), after.get("revision"))})
    return Comparison("changed" if changes else "same", tuple(changes))


def validate_selection(source, tenant, incident):
    """Reject incomplete, duplicated or cross-scope selections before writing a Run."""
    from .baseline_store import StoreError

    try:
        selection = source["input_selection"]
        ids = selection["selected_alert_ids"]
        rows = source["members"]
        view = source["change_view"]
        keys = sorted(ids)
        if (source["selection_version"] != SELECTION_VERSION or view["version"] != CHANGE_VERSION
                or source["parent"]["id"] != str(incident) or source["parent"]["tenant_id"] != str(tenant)
                or not ids or len(set(ids)) != len(ids) or len(ids) != selection["selected_count"]
                or len(ids) != min(selection["total_member_count"], selection["limit"])
                or keys != sorted(m["alert"]["id"] for m in rows)
                or keys != [item["alert_id"] for item in view["members"]]):
            raise ValueError
        projected = {item["alert_id"]: item for item in view["members"]}
        for row in rows:
            alert, material = row["alert"], row["material"]
            item = projected[alert["id"]]
            if (not material or not material["id"] or alert["tenant_id"] != str(tenant)
                    or alert["latest_material_id"] != material["id"] or material["tenant_id"] != str(tenant)
                    or material["alert_id"] != alert["id"] or type(material["revision"]) is not int
                    or material["revision"] <= 0 or item["material_id"] != material["id"]
                    or item["revision"] != material["revision"]):
                raise ValueError
    except (KeyError, ValueError, TypeError):
        raise StoreError("incident_selection_snapshot_invalid", 422) from None


def coverage(source, diagnosis):
    """Only saved validated member decisions establish actual analysis coverage."""
    selection = source.get("input_selection")
    if source.get("selection_version") != SELECTION_VERSION or not isinstance(selection, dict):
        return None
    assessment = (diagnosis or {}).get("delivery_assessment")
    unknown = {"state": "unknown", "analyzed_count": None, "unresolved_count": None,
               "not_analyzed_count": None, "covered_alert_ids": None, "limitations": ["analysis_coverage_unavailable"]}
    if not isinstance(assessment, dict):
        return unknown
    members = assessment.get("member_coverage", {})
    selected = set(selection["selected_alert_ids"])
    expected = members.get("expected_ids", [])
    covered = set(members.get("analyzed_ids", []))
    unresolved = set(assessment.get("review_items", {}).get("unresolved_member_ids", []))
    if set(expected) != selected or len(expected) != len(selected) or not unresolved <= covered <= selected:
        return unknown
    missing = selected - covered
    state = "none" if not covered else "partial" if missing or selection["omitted_count"] else "complete"
    limitations = list(assessment.get("reasons", []))
    if selection["omitted_count"]:
        limitations.append("incident_members_not_selected")
    return {"state": state, "analyzed_count": len(covered - unresolved), "unresolved_count": len(unresolved),
            "not_analyzed_count": len(missing), "covered_alert_ids": sorted(covered), "limitations": limitations}
