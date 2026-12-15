"""Choose frozen C2 topics within the configured number of vector searches."""
from .knowledge_config import business_question_scopes


def pending_scopes(context):
    questions = [q for q in getattr(context, "questions", ()) if getattr(q, "state", "open") != "answered"]
    scopes = business_question_scopes(questions)
    pending = {q.id: set(scopes[q.id]) for q in questions
               if q.id in scopes and getattr(q, "state", "open") in {"unresolved", "not_attempted"}}
    update = getattr(context, "update_context", None) or {}
    for unit in (update.get("previous_analysis_material") or {}).get("units", []):
        if unit["kind"] in {"questions", "answer"} and unit["value"].get("state") == "unresolved":
            qid = unit["identity"]
            if qid in scopes:
                pending.setdefault(qid, set()).update(scopes[qid].intersection(unit["applicable_alert_ids"]))
    continuation = update.get("question_continuation") or {}
    target = continuation.get("target_question_id")
    if target in scopes:
        pending.setdefault(target, set()).update(scopes[target].intersection(continuation["source_scope"]["alert_ids"]))
    return {qid: members for qid, members in pending.items() if members}


def select_queries(keys, maximum, *, priority_members, pending):
    """Prefer missing priority categories, then distinct goals and as-yet unserved members."""
    candidates = []
    for key in keys:
        members = set(key["alert_ids"])
        goals = {("member", aid) for aid in members & priority_members}
        for scope in key.get("question_scopes", []):
            qid = scope["question_id"]
            if pending.get(qid, set()).intersection(scope["alert_ids"]):
                goals.add(("question", qid))
        candidates.append((key, members, goals))
    covered, categories, served = set(), set(), set()

    def priority(candidate):
        _, members, goals = candidate
        kinds = {kind for kind, _ in goals}
        return (len(kinds - categories), len(goals - covered), len(members - served),
                "member" in kinds, "question" in kinds)

    selected = []
    while candidates and len(selected) < maximum:
        index = max(range(len(candidates)), key=lambda i: priority(candidates[i]))
        key, members, goals = candidates.pop(index)
        selected.append(key)
        covered.update(goals)
        categories.update(kind for kind, _ in goals)
        served.update(members)
    deferred = [{**{field: key[field] for field in ("object_key", "purpose", "alert_ids", "source_paths")},
                 "question_scopes": key.get("question_scopes", []), "reason": "knowledge_query_budget"}
                for key, _, _ in candidates]
    return selected, deferred
