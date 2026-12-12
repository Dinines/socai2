"""Source ownership for both re-attestation and the C1 membership snapshot."""


def source_role(kind, row, case_id, members):
    """Use IDs of one type per caller (UUIDs on write, JSON strings on capture)."""
    if kind == "alert_material":
        return "observation" if row["alert_id"] in members else None
    if kind == "artifact":
        if row["case_id"] == case_id or (row["case_id"] is None and row["alert_id"] in members):
            return "execution_receipt"
    elif kind == "result" and row["case_id"] == case_id:
        return "prior_analysis"
    elif kind == "task_revision" and row["case_id"] == case_id:
        return "human_statement" if row["state"] == "completed" else "execution_receipt"
    return None


def source_gaps(revision, owners, members):
    """A broken link disqualifies the statement, never silently trim its sources."""
    for ref in revision.get("source_refs", []):
        if not isinstance(ref, dict):
            yield "task_source_reference_not_found"
            continue
        kind = ref.get("type")
        owner = owners.get(f"{kind}:{ref.get('id')}")
        if owner is None:
            yield "task_source_reference_not_found"
        elif source_role(kind, owner, revision["case_id"], members) is None:
            yield "task_source_reference_outside_case"


# This directory is transient. Only lookup keys and ownership cross the SQL
# boundary, and a malformed historical ID cannot abort the whole C1 snapshot.
SOURCE_SQL = """
 (WITH refs AS (
    SELECT DISTINCT ref->>'type' AS kind,
      CASE WHEN ref->>'id' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
           THEN CAST(ref->>'id' AS uuid) END AS id
    FROM (SELECT source_refs FROM current_feedback UNION ALL SELECT source_refs FROM adopted_feedback) v
    CROSS JOIN LATERAL jsonb_array_elements(v.source_refs) ref
 )
 SELECT COALESCE(jsonb_object_agg(k.kind || ':' || k.id::text, jsonb_build_object(
     'alert_id',COALESCE(m.alert_id,f.alert_id),'case_id',COALESCE(f.case_id,r.case_id,v.case_id),
     'state',v.state)), '{}')
 FROM refs k
 LEFT JOIN socai2.alert_materials m ON k.kind='alert_material' AND m.id=k.id AND m.tenant_id=:tenant
 LEFT JOIN socai2.artifacts f ON k.kind='artifact' AND f.id=k.id AND f.tenant_id=:tenant
 LEFT JOIN socai2.results r ON k.kind='result' AND r.id=k.id AND r.tenant_id=:tenant
 LEFT JOIN socai2.task_revisions v ON k.kind='task_revision' AND v.id=k.id AND v.tenant_id=:tenant
 WHERE COALESCE(m.id,f.id,r.id,v.id) IS NOT NULL)
"""
