"""V5 revision 3. Recover scopes from this unit's ordered, frozen sources only."""

from .incident_member_scopes import ScopeError


def reference_schema(schema):
    definitions = schema["$defs"]
    for branch in (*definitions["Finding"]["anyOf"], definitions["Question"]):
        del branch["properties"]["alert_refs"]
        branch["required"].remove("alert_refs")
    opinion = schema["properties"]["severity_opinion"]["properties"]
    opinion["source_refs"] = {"anyOf": [opinion["source_refs"], {"type": "string", "enum": ["diagnosis"]}]}


def _owners(ids, aliases, selected, sources, path):
    if not ids or not all(isinstance(s, str) and s in sources for s in ids) or len(set(ids)) != len(ids):
        raise ScopeError("source_invalid", path)
    ordered = {}
    for sid in ids:
        owners = sources[sid]["alert_ids"]
        if not isinstance(owners, list) or len(owners) != 1 or aliases.get(owners[0]) not in selected:
            raise ScopeError("source_scope_invalid", path)
        ordered[aliases[owners[0]]] = None
    return list(ordered)


def expand_references(body, review, source_map):
    """Expand a separate view for validation and projection. Never change the scanned JSON."""
    aliases = review["member_aliases"]
    selected = set(review["selected_aliases"])
    result = dict(body)
    for section in ("findings", "open_questions"):
        if not isinstance(body[section], list):
            raise ScopeError("synthesis_incomplete", f"$.{section}")
        question = section == "open_questions"
        projected = []
        for i, item in enumerate(body[section]):
            path = f"$.{section}[{i}]"
            if not isinstance(item, dict) or "alert_refs" in item or (question and "counterevidence_ids" in item):
                raise ScopeError("source_scope_invalid", path)
            support = item.get("source_ids")
            against = [] if question else item.get("counterevidence_ids")
            if not isinstance(support, list) or not support or not isinstance(against, list):
                raise ScopeError("source_invalid", path)
            if len(support) + len(against) > (30 if question else 40):
                raise ScopeError("source_scope_invalid", path)
            owners = _owners(support + against, aliases, selected, source_map, path)
            if item.get("determination") == "unresolved" and len(owners) > 30:
                raise ScopeError("source_scope_invalid", path)
            projected.append({**item, "alert_refs": owners})
        result[section] = projected
    opinion = body["severity_opinion"]
    refs = opinion["source_refs"]
    if refs == "diagnosis":
        refs = body["diagnosis"]["source_ids"]
    if not isinstance(refs, list) or len(refs) > 60:
        raise ScopeError("source_invalid", "$.severity_opinion")
    _owners(refs, aliases, selected, source_map, "$.severity_opinion")
    result["severity_opinion"] = {**opinion, "source_refs": list(refs)}
    return result


def reference_units(expanded):
    """Index only derived values. Original unit paths, spans and short values stay immutable."""
    return {
        "$.severity_opinion": expanded["severity_opinion"],
        **{f"$.{key}[{i}]": item for key in ("findings", "open_questions")
           for i, item in enumerate(expanded[key])},
    }
