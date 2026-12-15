"""Locate an adopted assessment's basis in one saved Case snapshot."""
from datetime import datetime

REASONS = {
    "scope_changed": "成员范围发生变化",
    "member_versions_changed": "成员材料或分析已更新",
    "incident_context_changed": "事件诊断或成员已更新",
    "human_feedback_changed": "人工反馈已更新",
    "frozen_context_unavailable": "缺少可核对的冻结依据",
    "single_baseline_source_unavailable": "无法定位唯一的基础调查来源",
}
BASELINE_CONTEXT = "socai2.baseline-context.v1"


def same_case(row, case):
    return bool(case.get("tenant_id") and case.get("id") and row.get("tenant_id") == case["tenant_id"]
                and row.get("case_id") == case["id"])


def only(rows):
    rows = list(rows)
    return rows[0] if len(rows) == 1 else None


def source_run(data, case, current, sources):
    """Follow the same Result-first, system-only report fallback as the Case reader."""
    def linked(table, field):
        by_id = {row["id"]: row for row in data.get(table, ()) if same_case(row, case)}
        return [by_id.get(s[field]) for s in sources if s.get(field)]

    results = linked("results", "result_id")
    if None in results:
        return None
    candidates = [r.get("source_run_id") for r in results if r.get("kind") == "baseline"]
    runs = {r["id"]: r for r in data.get("runs", ()) if r.get("kind") == "baseline" and same_case(r, case)}
    if not candidates and current.get("origin") == "system" and current.get("validity") == "system_only":
        artifacts = linked("artifacts", "artifact_id")
        if None in artifacts:
            return None
        candidates = [a.get("run_id") for a in artifacts
                      if a.get("kind") == "report_json" and a.get("run_id") in runs]
    return runs.get(only(candidates))


def recorded_freshness(records, run):
    if run is None:
        return "unverified", ["single_baseline_source_unavailable"]
    if not isinstance(records, list):
        return "unverified", []
    match = only(r for r in records if isinstance(r, dict) and r.get("run_id") == run["id"])
    value = match.get("value") if match else None
    if isinstance(value, dict):
        state, reasons = value.get("state"), value.get("reasons")
        if (state in ("current", "stale", "unverified") and isinstance(reasons, list)
                and all(isinstance(reason, str) for reason in reasons)
                and (state != "current" or not reasons) and (state != "stale" or reasons)):
            return state, reasons
    return "unverified", []


def frozen_tasks(data, case, run):
    # baseline_input_freshness uses the first complete baseline context by capture time and ID.
    candidates = [a for a in data.get("artifacts", ()) if same_case(a, case) and a.get("run_id") == run["id"]
                  and a.get("kind") == "source_snapshot" and a.get("material_state") == "complete"
                  and a.get("schema_version") == BASELINE_CONTEXT]
    if not candidates:
        return None
    try:
        first = min(candidates, key=lambda a: (datetime.fromisoformat(a["captured_at"]), a["id"]))
    except (KeyError, TypeError, ValueError):
        return None
    body = first.get("content_json")
    if not (isinstance(body, dict) and body.get("schema_version") == BASELINE_CONTEXT
            and body.get("case_id") == case["id"] and isinstance(body.get("tasks"), dict)):
        return None
    return body["tasks"]


def feedback_signature(revision):
    """Match socai2.task_feedback_signature, including scope and completion provenance."""
    if not revision or revision.get("state") != "completed":
        return None
    text = revision.get("result_text")
    if isinstance(text, str) and text.strip(" "):
        return tuple(revision.get(k) for k in ("result_text", "result_scope", "source_refs", "completed_at", "completed_by"))
    return None


def feedback_versions(data, case, run, *, changed):
    """Return attributable (frozen, at export) pairs and whether any provenance is missing."""
    frozen = frozen_tasks(data, case, run)
    if frozen is None:
        return [], True
    tasks = {t["id"]: t for t in data.get("tasks", ()) if same_case(t, case)}
    revisions = {r["id"]: r for r in data.get("task_revisions", ()) if same_case(r, case)}
    pairs, missing = [], False
    task_ids = frozen.keys() | tasks.keys() if changed else frozen.keys()
    for task_id in sorted(task_ids):
        old = None
        if task_id in frozen:
            item = frozen[task_id]
            old = item.get("revision") if isinstance(item, dict) else None
            if not (isinstance(old, dict) and old.get("id") and old.get("task_id") == task_id
                    and item.get("task_id") == task_id and same_case(old, case)):
                missing = True
                continue
        if not changed:
            if feedback_signature(old) is not None:
                pairs.append((old, None))
            continue
        task = tasks.get(task_id)
        latest = revisions.get(task.get("current_revision_id")) if task else None
        if latest is None or latest.get("task_id") != task_id:
            missing = True
            continue
        if feedback_signature(old) != feedback_signature(latest):
            if old and old["id"] == latest["id"]:
                missing = True
            else:
                pairs.append((old, latest))
    return pairs, missing
