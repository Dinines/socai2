"""Deduplicate frozen knowledge and select whole optional cards for each task."""
import copy

from .baseline_store import digest, encoded


def input_exclusion(row):
    if row.get("input_exclusion"):
        return {"reason": row["input_exclusion"]}
    missing = [key for key in ("record_id", "content_sha256", "purpose")
               if not isinstance(row.get(key), str) or not row[key].strip()]
    if missing:
        return {"reason": "knowledge_metadata_incomplete", "missing_fields": missing}
    return None


def metadata(body, ref):
    parts = (ref.get("source_path") or "").split(".")
    if body.get("tool_name") != "knowledge" or len(parts) < 3 or parts[:2] != ["$", "rows"]:
        return {}
    row = body["rows"][int(parts[2])]
    exclusion = input_exclusion(row)
    if exclusion:
        return {"knowledge_exclusion": exclusion}
    history = row.get("record", {}).get("history")
    identity = {"document_id": row["record_id"], "content_sha256": row["content_sha256"]}
    if row.get("binding"):
        identity["source_version"] = row["binding"]["source_version"]
    if history:
        identity["historical_source"] = history["source"]
    args = body.get("actual_args") or {}
    members = row.get("query_alert_ids", args.get("scope", {}).get("alert_ids", []))
    paths = row.get("query_source_paths", [])
    if row.get("match_basis") == "english_full_text_current_runbook":
        selector = next((key for key in args.get("parameters", {}).get("selectors", [])
                         if (key["object_key"], key["namespace"]) == (row["object_key"], row["namespace"])), {})
        if not selector.get("alert_ids"):
            return {"knowledge_exclusion": {"reason": "knowledge_fulltext_selector_unavailable"}}
        members, paths = selector["alert_ids"], selector.get("source_paths", [])
    origin = {"ref": copy.deepcopy(ref), "purpose": row["purpose"], "purpose_label": row.get("purpose_label"),
              "use": row.get("use"), "source_paths": paths, "query_alert_ids": members}
    if row.get("binding"):
        origin["binding"] = row["binding"]
    applicability = row.get("applicability") or {}
    if "question_scopes" in applicability:
        origin["question_scopes"] = applicability["question_scopes"]
    return {"knowledge": {"identity": digest(identity), "part": ".".join(parts[3:]) or "card", "origins": [origin]}}


def coalesce(entries):
    result, seen, omissions = [], {}, []
    for entry in entries:
        if exclusion := entry.get("knowledge_exclusion"):
            omissions.append({"ref": entry["ref"], **exclusion})
            continue
        item = entry.get("knowledge")
        if not item:
            result.append(entry)
            continue
        key = item["identity"], item["part"], entry["ref"]["role"]
        if key not in seen:
            seen[key] = entry
            result.append(entry)
        else:
            canonical = seen[key]
            canonical["knowledge"]["origins"].extend(item["origins"])
            for field in ("alert_ids", "query_alert_ids"):
                canonical[field] = sorted(set(canonical.get(field, [])) | set(entry.get(field, [])))
            omissions.append({"ref": entry["ref"], "reason": "duplicate_knowledge_version",
                              "canonical_ref": canonical["ref"], "knowledge_identity": item["identity"]})
    for entry in seen.values():
        if entry["knowledge"]["part"] == "card":
            value = entry["value"]
            value["purposes"] = list({origin["purpose"]: {k: origin.get(k) for k in
                ("purpose", "purpose_label", "use")} for origin in entry["knowledge"]["origins"]}.values())
            if isinstance(value.get("applicability"), dict):
                value["applicability"] = {k: v for k, v in value["applicability"].items()
                                          if k not in ("declared_questions", "question_scopes")}
            for key in ("purpose", "purpose_label", "use", "query_alert_ids", "query_source_paths", "similarity", "content_sha256"):
                value.pop(key, None)
    return result, omissions


def matching_questions(origin, stage, policy, allowed, question_id, question_scopes):
    """Compare purpose, question and member scope on one frozen origin."""
    members = set(origin["query_alert_ids"]) & allowed
    authored = ({scope["question_id"]: scope["alert_ids"] for scope in origin["question_scopes"]}
                if "question_scopes" in origin else None)
    if stage == "Deep":
        scopes = {question_id: allowed}
        rules = policy.get("deep_question_purposes", {})
    elif stage == "C6":
        scopes = question_scopes
        rules = policy.get("final_question_purposes")
    else:
        scopes = question_scopes
        rules = policy.get("deep_question_purposes") if authored is not None else None
    if authored is None and (scopes is None or rules is None):
        return {None: members}
    matches = {}
    for qid, owners in (scopes or {}).items():
        if origin["purpose"] not in (rules or {}).get(qid, policy["stage_purposes"][stage]):
            continue
        if authored is not None and qid not in authored:
            continue
        shared = members.intersection(owners)
        matches[qid] = shared if authored is None else shared.intersection(authored[qid])
    return matches


def displayed_questions(row, origin, questions):
    """Use a prior card only as it was shown, including frozen views that kept just the purpose label."""
    purposes = row.get("value", {}).get("purposes", [])
    for use in purposes:
        if "purpose" in use:
            matches = use["purpose"] == origin["purpose"]
        else:
            codes = {o["purpose"] for o in row["knowledge"]["origins"] if o.get("purpose_label") == use.get("purpose_label")}
            matches = codes == {origin["purpose"]}
        if matches:
            shown = use.get("question_ids", [] if "question_scopes" in origin else questions)
            return {qid: members for qid, members in questions.items() if qid in shown}
    return {}


def final_citation_scopes(rows, policy, open_questions, all_questions):
    """Freeze the eligible question/member pairs for each authored card actually sent."""
    scopes = {}
    for row in rows:
        origins = row.get("knowledge", {}).get("origins", [])
        if not any("question_scopes" in origin for origin in origins):
            continue
        members = {}
        for origin in origins:
            if origin["purpose"] not in policy["stage_purposes"]["C6"]:
                continue
            questions = (displayed_questions(row, origin, all_questions)
                         if row["block"] == "dependency" else open_questions)
            allowed = set().union(*questions.values())
            matches = matching_questions(origin, "C6", policy, allowed, None, questions)
            for qid, owners in questions.items():
                shared = matches.get(qid, matches.get(None, set())).intersection(owners)
                if shared:
                    members.setdefault(qid, set()).update(shared)
        scopes[row["id"]] = [{"question_id": qid, "alert_ids": sorted(ids)} for qid, ids in members.items()]
    return scopes


def recorded_citation_scopes(prepared):
    """Read a frozen C6 scope table, or the explicit guide bindings visible in older requests."""
    boundary = prepared.get("followup_boundary", {})
    if "knowledge_citation_scopes" in boundary:
        return boundary["knowledge_citation_scopes"]
    records = {row["id"]: row for row in boundary.get("records", [])}
    scopes = {}
    for sid, source in prepared["source_map"].items():
        origins = source.get("knowledge", {}).get("origins", [])
        authored = [origin for origin in origins if "question_scopes" in origin]
        if authored:
            row = {"value": records.get(sid, {}).get("value", {}), "knowledge": source["knowledge"]}
            scopes[sid] = []
            for origin in authored:
                declared = {scope["question_id"]: scope["alert_ids"] for scope in origin["question_scopes"]}
                for qid, members in displayed_questions(row, origin, declared).items():
                    scopes[sid].append({"question_id": qid, "alert_ids": sorted(set(members) & set(origin["query_alert_ids"]))})
    return scopes


def show_task_purposes(row, matches):
    """Project the admitted uses; keep all frozen origins on the backing ledger entry."""
    if row["knowledge"]["part"] != "card" or "purposes" not in row["value"]:
        return row
    visible = {key for item in row["value"]["purposes"] for key in item}
    purposes = {}
    for origin, questions in matches:
        if not any(questions.values()):
            continue
        purpose = purposes.setdefault(origin["purpose"], {k: origin.get(k) for k in ("purpose", "purpose_label", "use")
                                                          if k in visible})
        if "question_scopes" in origin:
            admitted = {qid for qid, shared in questions.items() if shared}
            purpose["question_ids"] = sorted(admitted.union(purpose.get("question_ids", [])))
    return {**row, "value": {**row["value"], "purposes": list(purposes.values())}}


def choose(entries, stage, allowed, policy, *, dependencies=(), excluded=(), question_id=None, question_scopes=None):
    groups, retained, omissions = {}, [], []
    for entry in entries:
        item = entry.get("knowledge")
        if not item:
            retained.append(entry)
        else:
            groups.setdefault(item["identity"], []).append(entry)
    budget = policy["stage_max_characters"][stage]
    used = sum(len(encoded(r["value"]).decode()) for r in entries
               if r.get("knowledge", {}).get("identity") in dependencies)
    allowed = set(allowed)
    for identity, rows in groups.items():
        if identity in dependencies:
            retained.extend(rows)
            continue
        origins = [o for r in rows for o in r["knowledge"]["origins"]]
        stage_origins = [o for o in origins if o["purpose"] in policy["stage_purposes"][stage]]
        purpose_allowed = bool(stage_origins)
        matches = [(o, matching_questions(o, stage, policy, allowed, question_id, question_scopes))
                   for o in stage_origins]
        if any("question_scopes" in o for o in origins):
            rows = [show_task_purposes(r, matches) for r in rows]
        size = sum(len(encoded(r["value"]).decode()) for r in rows)
        reason = ("knowledge_input_capacity" if identity in excluded else
                  "knowledge_purpose_not_for_stage" if not purpose_allowed else
                  "knowledge_purpose_not_for_question" if not any(q for _, q in matches) else
                  "knowledge_outside_task_scope" if not any(any(q.values()) for _, q in matches) else
                  "knowledge_optional_budget" if used + size > budget else None)
        if reason:
            omissions.extend({"ref": r["ref"], "reason": reason, "knowledge_identity": identity} for r in rows)
        else:
            used += size
            retained.extend(rows)
    return retained, omissions
