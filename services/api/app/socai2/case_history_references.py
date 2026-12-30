"""Show a frozen history judgment once. Keep every original lookup position."""

from .baseline_context import reference
from .baseline_model_view import blocked_message
from .baseline_store import digest, encoded
from .case_c3_passages import visible_links
from .case_group_sources import _passages, _references
from .case_source_scope import query_scope
from .incident_model_boundary import query_record_identity
from .runtime_policy import draft_limit


def _lookup(ref):
    # A question can point at the matched object rather than its triage child.
    parts = (ref.get("source_path") or "").split(".")
    if parts[:2] == ["$", "rows"] and len(parts) >= 3:
        return ref["id"], tuple(parts[:3])
    if len(parts) >= 8 and parts[:2] == ["$", "alerts"] and parts[5:7] == ["content_json", "rows"]:
        return ref["id"], tuple(parts[:8])
    return None


def _identity(row, source, context, protected, verified):
    """Check the actual C1 child. A retrieval key does not own the returned record."""
    ref = row["ref"]
    if (row.get("business_block", row["block"]) != "query" or ref["type"] != "artifact"
            or ref["role"] != "prior_analysis" or ref.get("row_keys") or ref.get("external")
            or row.get("original_scope") or row.get("record_key") or row.get("knowledge")
            or not row.get("query_record_identity") or _lookup(ref) in protected
            or source["ref"] != ref or source["visible_value_sha256"] != digest(row["value"])):
        return None
    path = ref["source_path"]
    parts = (path or "").split(".")
    if (len(parts) != 10 or parts[:2] != ["$", "alerts"] or parts[3] != "queries"
            or parts[5:7] != ["content_json", "rows"] or parts[8:] != ["record", "triage"]
            or context.citation_roles.get(path) != ref["role"]):
        return None
    try:
        aid = parts[2]
        pos, index = int(parts[4]), int(parts[7])
        if [str(pos), str(index)] != [parts[4], parts[7]] or min(pos, index) < 0:
            return None
        query = context.alerts[aid].queries[pos]
        if (aid, pos) not in verified:
            if query["alert_id"] != aid or query["sha256"] != digest(query["content_json"]):
                return None
            verified.add((aid, pos))
        body = query["content_json"]
        local_path = ".".join(["$", *parts[6:]])
        original = reference("artifact", query["id"], ref["role"], local_path)
        if row.get("original_reference", original) != original or _lookup(original) in protected:
            return None
        identity = query_record_identity(body, local_path)
        scope = query_scope(body, local_path, [aid], context.alerts)
        value = body["rows"][index]["record"]["triage"]
        if (not identity or scope["membership_basis"] != "history_record_identity"
                or not isinstance(value, dict) or digest(row.get("original_value", value)) != digest(value)
                or any(tuple(entry.get("query_record_identity") or ()) != identity
                       or any(entry.get(k) != v for k, v in scope.items()
                              if k in entry or k not in {"proof_alert_ids", "record_material_id"}) for entry in (row, source))):
            return None
    except (KeyError, IndexError, AttributeError, TypeError, ValueError):
        return None
    return (ref["id"], identity, row["block"], tuple(scope["alert_ids"]), digest(value), digest(row["value"]))


def _pinned(prepared, pairs, rows, stage):
    pins = set()
    for part, _ in pairs:
        pins.update(part.get("requires", ()))
        if (part["kind"] != "source" or part.get("citing_questions")
                or part.get("gap_context") or part.get("counter_members")):
            pins.update(part.get("ids", ()))
    if stage == "C3":
        for ids in prepared["case_boundary"]["c3_passages"].get("question_sources", {}).values():
            pins.update(ids)
    for dependency in prepared.get("followup_boundary", {}).get("dependencies", ()):
        pins.add(dependency.get("visible_id"))
    for row in rows:
        pins.update(visible_links(row, {}, None))
        if row.get("business_block", row["block"]) in {"finding", "question", "triage"}:
            for _, ids in _references(row["value"]):
                pins.update(ids)
    return pins


def project_history(stage, prepared, context):
    """Project the selected stage only, before its output schema and token checks."""
    data = prepared.get("case_group_data")
    if not data or not any(r.get("query_record_identity") for r in data["records"]):
        return
    boundary, sources = prepared["case_boundary"], prepared["source_map"]
    pairs = list(_passages(stage, data, boundary))
    rows = {r["id"]: r for r in data["records"]}
    if len(rows) != len(data["records"]) or rows.keys() != sources.keys():
        return
    pins = _pinned(prepared, pairs, rows.values(), stage)
    requested = list(data.get("required", []))
    for dep in prepared.get("followup_boundary", {}).get("dependencies", ()):
        sid = dep.get("visible_id")
        if sid in sources:
            requested.append(sources[sid]["ref"])
    protected = {at for ref in requested if (at := _lookup(ref))}
    removed, origins, verified = set(), {}, set()
    for i, (part, line) in enumerate(pairs):
        ids = part.get("ids", ())
        if part["kind"] != "source" or len(ids) < 2 or pins.intersection(ids):
            continue
        prefix = "[" + ",".join(ids) + "] "
        if not line.startswith(prefix) or not rows[ids[0]].get("query_record_identity"):
            continue
        keys = {_identity(rows[s], sources[s], context, protected, verified) for s in ids}
        if None in keys or len(keys) != 1:
            continue
        # The original first row supplies both the rendered provenance and the
        # visible ID. The matching objects remain on the individual C1 paths.
        first = ids[0]
        text = f"[{first}] " + line[len(prefix):]
        pairs[i] = ({**part, "ids": [first], "length": len(text)}, text)
        origins[first] = [{"id": s, "source_path": rows[s]["ref"]["source_path"],
                           "query_alert_ids": rows[s]["query_alert_ids"]} for s in ids]
        removed.update(ids[1:])
    if not removed:
        return
    body = "\n".join(line for p, line in pairs if line or p["kind"] != "common")
    messages = list(data["messages"])
    messages[1] = {**messages[1], "content": body}
    projected = {s: ({**row, "history_positions": origins[s]} if s in origins else row)
                 for s, row in sources.items() if s not in removed}
    data = {**data, "messages": messages, "records": [r for s, r in rows.items() if s not in removed]}
    if stage == "C3":
        index = {**boundary["c3_passages"], "body_sha256": digest(body), "parts": [p for p, _ in pairs]}
        prepared["case_boundary"] = {**boundary, "c3_passages": index}
    else:
        data["passages"] = pairs
        followup = prepared["followup_boundary"]
        presentation = followup["presentation"]
        groups = [p["ids"] for p, _ in pairs if p["kind"] == "source"]
        prepared["followup_boundary"] = {**followup, "presentation": {**presentation, "groups": groups}}
    prepared.update(messages=messages, source_map=projected, case_group_data=data)
    if "coverage" in prepared:
        prepared["coverage"] = {aid: {**entry, "included": sum(aid in r["alert_ids"] for r in projected.values())}
                                for aid, entry in prepared["coverage"].items()}
    if "bytes" in prepared:
        prepared["bytes"] = len(encoded(messages))
    if (prepared.get("case_group_trigger") and len(encoded(messages)) <= draft_limit()
            and not any(blocked_message(m["content"]) for m in messages)):
        prepared.pop("case_group_trigger")
        prepared.update(ready=True, reason=None)
