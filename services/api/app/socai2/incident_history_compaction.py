"""One optional projection after a measured incident context overflow."""
from collections import Counter, defaultdict

from .baseline_enrichment import citation_roles
from .baseline_store import digest
from .incident_input_text import render
from .incident_model_boundary import query_record_identity
from .incident_query_receipts import receipts

NOTICE = (
    "\n历史参考中，同一成员按多个对象查到同一版历史记录时可共用一个来源编号。"
    "编号只适用于所列成员，不能据此推断唯一匹配，也不能把重复匹配当作多份独立证据。"
)


def _duplicates(source, prepared):
    """Match only within one rendered history cell and one verified receipt."""
    queries = {
        row["id"]: (aid, row["content_json"], citation_roles(row["content_json"]))
        for aid, row in receipts(source)
        if row["content_json"].get("tool_name") == "history"
    }
    required = {tuple(row) for row in prepared["data"]["required_history_rows"]}
    sources = prepared["source_map"]
    for record in prepared["records"]:
        if not record["history"] or len(record["source_ids"]) < 2:
            continue
        display = digest(record["value"])
        owners, role = record["header"]
        groups = defaultdict(list)
        for sid, path in zip(record["source_ids"], record["source_paths"], strict=True):
            entry = sources[sid]
            ref = entry["ref"]
            receipt = ref["id"]
            if receipt not in queries or not entry.get("query_record_identity"):
                continue
            aid, body, roles = queries[receipt]
            if (entry["alert_ids"] != [aid] or prepared["member_aliases"][aid] not in owners
                    or ref["type"] != "artifact" or ref["source_path"] != path
                    or ref["role"] != role or roles.get(path) != role
                    or entry["visible_value_sha256"] != display):
                continue
            parts = path.split(".")
            if (receipt, ".".join(parts[:3])) in required:
                continue
            identity = query_record_identity(body, path)
            if not identity or tuple(entry["query_record_identity"]) != identity:
                continue
            row = body["rows"][int(parts[2])]
            if not all(isinstance(row.get(k), str) and row[k] for k in ("object_key", "match_basis")):
                continue
            # The full typed envelope, including match_basis and any unknown
            # fields, must agree. Only a backend selector may differ.
            same_row = digest({k: v for k, v in row.items() if k != "object_key"})
            groups[receipt, aid, identity, role, same_row].append(sid)
        for group in groups.values():
            if len(group) > 1:
                yield group[0], {sid: sources[sid] for sid in group[1:]}


def compact(source, prepared, profile, measurement):
    """Retain every hidden reference next to the existing visible source map."""
    duplicates = dict(_duplicates(source, prepared))
    if not duplicates:
        return None
    hidden = {sid for matches in duplicates.values() for sid in matches}
    visible = {sid: entry for sid, entry in prepared["source_map"].items() if sid not in hidden}
    records = []
    for record in prepared["records"]:
        pairs = [(sid, path) for sid, path in zip(record["source_ids"], record["source_paths"], strict=True)
                 if sid in visible]
        records.append({**record, "source_ids": [s for s, _ in pairs], "source_paths": [p for _, p in pairs]})
    data = prepared["data"]
    counts = Counter(aid for entry in visible.values() for aid in entry["alert_ids"])
    data = {**data, "members": [{**m, "included": counts[m["alert_id"]]} for m in data["members"]],
            "items": [item for item in data["items"] if item["id"] in visible]}
    user = render(profile.config["render"]["task"] + NOTICE, prepared["role_labels"],
                  prepared["member_aliases"], prepared["material_notices"], records,
                  visible, prepared["program_context"])
    user += prepared.get("knowledge_suffix", "")
    boundary = {**prepared["boundary"], "history_compaction": {
        "version": "socai2.incident-history-compaction.v1",
        "original_measurement": measurement, "other_sources_by_representative": duplicates}}
    return {**prepared, "user": user, "data": data, "source_map": visible,
            "records": records, "boundary": boundary}


def share_enums(schema):
    """Factor the actual three string enums into disjoint, provably equal sets."""
    defs = schema.get("$defs", {})
    severity = schema.get("properties", {}).get("severity_opinion", {}).get("properties", {})
    nodes = [defs.get("SourceId"), defs.get("MemberSourceId"), severity.get("source_refs", {}).get("items")]
    allowed = []
    for node in nodes:
        if (not isinstance(node, dict) or set(node) != {"type", "enum"} or node["type"] != "string"
                or not isinstance(node["enum"], list) or not node["enum"]
                or not all(isinstance(value, str) for value in node["enum"])
                or len(set(node["enum"])) != len(node["enum"])):
            return
        allowed.append(set(node["enum"]))
    all_ids, members, opinions = allowed
    if members | opinions != all_ids:
        return
    groups = {"SharedSource": members & opinions, "MemberOnly": members - opinions,
              "OpinionOnly": opinions - members}
    if groups.keys() & defs.keys():
        return
    terms = []
    for ids in allowed:
        names = [name for name, values in groups.items() if values and values <= ids]
        if set().union(*(groups[name] for name in names)) != ids:
            return
        refs = [{"$ref": "#/$defs/" + name} for name in names]
        terms.append(refs[0] if len(refs) == 1 else {"anyOf": refs})
    for name, values in groups.items():
        if values:
            defs[name] = {"type": "string", "enum": sorted(values)}
    for node, term in zip(nodes, terms, strict=True):
        node.clear()
        node.update(term)
