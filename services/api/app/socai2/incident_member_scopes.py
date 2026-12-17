"""Resolve V5 member judgments against the frozen request, without inventing raw units."""
from dataclasses import dataclass

from pydantic import ValidationError

from .baseline_store import StoreError, digest, encoded
from .incident_output_adapter import BoundaryMember, decode
from .runtime_policy import DIRECT_SYNTHESIS

TOP = {"diagnosis", "members", "findings", "open_questions", "business_verdict", "severity_opinion"}
GROUP = {"kind", "group_ref", "applies_to", "assessment", "limitations"}
RETAIN = {"kind", "alert_ref", "assessment", "limitations"}
SINGLE = {"kind", "alert_ref", "reason", "assessment", "limitations",
          "state", "source_ids", "counterevidence_ids"}


@dataclass(frozen=True)
class ScopeResolution:
    members: list[dict]
    bindings: dict[str, list[dict]]
    answer_bytes: int
    projection_bytes: int
    expanded: dict


class ScopeError(StoreError):
    def __init__(self, code, path="$", **metrics):
        super().__init__("incident_batch_" + code, 422)
        self.path = path
        self.metrics = metrics


def _check(valid, code="synthesis_protocol_invalid", path="$"):
    if not valid:
        raise ScopeError(code, path)


def decode_answer(content):
    """Duplicate and non-finite fields are invalid even in unselected subtrees."""
    try:
        return decode(content)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ScopeError("synthesis_invalid") from exc


def _strings(values):
    return isinstance(values, list) and all(isinstance(s, str) and s for s in values)


def pick_retain_aliases(review, observations):
    """Reserve the full enum before dispatch, then restrict it to signed local observations."""
    selected, rows = review["selected_aliases"], review["rows"]
    if not rows:
        return list(selected)
    ordinary = {s["alert_ref"] for s in review["required_singles"] if s["reasons"] == ["ungrouped"]}
    ends = {c[k] for c in review["checks"] for k in ("left", "right")}
    return [a for a in selected if a in ordinary and a not in ends
            and rows[a]["support"] in observations[a] and rows[a]["assessment"] != "conflict"
            and not rows[a]["exception"] and not rows[a]["counterevidence"] and rows[a]["cross_check"] == "none"]


def retain_schema(schema, review):
    """The short form binds one explicitly eligible member, not a group or text index."""
    names = review.get("retain_aliases")
    if names:
        branches = schema["$defs"]["Member"]["anyOf"]
        text = next(b["properties"] for b in branches if b["properties"]["kind"]["enum"] == ["single"])
        fields = {"kind": {"type": "string", "enum": ["retain"]},
                  "alert_ref": {"type": "string", "enum": list(names)},
                  "assessment": text["assessment"], "limitations": text["limitations"]}
        branches.insert(0, {"type": "object", "additionalProperties": False,
                            "properties": fields, "required": list(fields)})


def retain_rule(review):
    if not review.get("retain_aliases"):
        return ""
    return ("仅标U且本条原始观察支持和状态不变、无新增依据、反证或例外时，可用kind=retain，"
            "只另写alert_ref、本条判断assessment和limitations，未决须说明缺口。"
            "本条新增依据用完整single，改判、新例外或新反证用single且reason=revised。")


def _partition(review, owners):
    """The frozen candidate groups and mandatory singles must partition the same selection."""
    selected, rows = review["selected_aliases"], review["rows"]
    _check(_strings(selected) and selected and len(set(selected)) == len(selected)
           and len(owners) == len(review["member_aliases"]) and set(selected) == set(owners) == set(rows))
    singles = [item["alert_ref"] for item in review["required_singles"]]
    _check(_strings(singles) and len(set(singles)) == len(singles))
    required = set(singles)
    endpoints = {c[k] for c in review["checks"] for k in ("left", "right")}
    _check(endpoints <= required)
    for alias, row in rows.items():
        _check(row["alert_ref"] == alias and row["state"] in ("summarized", "unresolved"))
        if (row["exception"] or row["counterevidence"] or row["assessment"] == "conflict"
                or row["cross_check"] != "none"):
            _check(alias in required, "mandatory_member_grouped")
    covered, groups = required.copy(), {}
    for item in review["candidate_groups"]:
        key, names = item["group_ref"], item["alert_refs"]
        _check(isinstance(key, str) and key and key not in groups and _strings(names)
               and len(names) >= 2 and len(set(names)) == len(names) and not covered.intersection(names))
        _check(len({(rows[n]["state"], rows[n]["assessment"], rows[n]["gap"]) for n in names}) == 1)
        groups[key] = names
        covered.update(names)
    _check(covered == set(selected))
    return required, groups


def _verified_retain_aliases(review, owners, sources):
    if "synthesis_prompt_version" not in review:
        _check("retain_aliases" not in review)
        return set()
    version = review["synthesis_prompt_version"]
    _check(type(version) is int and version == 3)
    observations = {a: set() for a in owners}
    for alias, row in review["rows"].items():
        entry = sources[row["support"]]
        if (entry["alert_ids"] == [owners[alias]] and entry["ref"]["role"] == "observation"
                and entry["ref"]["type"] == "alert_material"):
            observations[alias].add(row["support"])
    eligible = pick_retain_aliases(review, observations)
    _check(eligible == review["retain_aliases"], "retain_scope_invalid")
    return set(eligible)


def _bind(items, review, owners, sources):
    required, groups = _partition(review, owners)
    eligible = _verified_retain_aliases(review, owners, sources)
    rows, bound = review["rows"], {}
    _check(isinstance(items, list) and items, "member_missing", "$.members")
    for i, item in enumerate(items):
        path = f"$.members[{i}]"
        _check(isinstance(item, dict), "member_shape_invalid", path)
        if item.get("kind") == "group":
            _check(item.keys() == GROUP, "member_shape_invalid", path)
            group = groups.get(item["group_ref"])
            _check(group, "member_group_unknown", path)
            names = group if item["applies_to"] == "all" else item["applies_to"]
            _check(_strings(names) and len(names) >= 2, "member_group_invalid", path)
            _check(not required.intersection(names), "mandatory_member_grouped", path)
            _check(set(names) <= set(group), "member_group_invalid", path)
        elif item.get("kind") == "retain":
            _check(item.keys() == RETAIN, "member_shape_invalid", path)
            _check(item["alert_ref"] in eligible, "retain_ineligible", path)
            names = [item["alert_ref"]]
        else:
            _check(item.keys() == SINGLE and item["kind"] == "single" and item["alert_ref"] in rows
                   and item["state"] in ("summarized", "unresolved") and _strings(item["source_ids"])
                   and _strings(item["counterevidence_ids"]), "member_shape_invalid", path)
            names = [item["alert_ref"]]
        for alias in names:
            _check(alias not in bound, "member_duplicate", path)
            bound[alias] = path, item
    _check(set(bound) == set(owners), "member_missing", "$.members")
    return bound, required


def _member(alias, item, row):
    inherit = item["kind"] in ("group", "retain")
    return {"alert_ref": alias, "state": row["state"] if inherit else item["state"],
            "source_ids": [row["support"]] if inherit else item["source_ids"],
            "assessment": item["assessment"], "limitations": item["limitations"]}


def _validate_member(member, item, row, owners, sources, required, path):
    alias, positive = member["alert_ref"], member["source_ids"]
    negative = item.get("counterevidence_ids", [])
    try:
        BoundaryMember.model_validate(member, strict=True)
    except ValidationError as exc:
        raise ScopeError("member_shape_invalid", path) from exc
    _check(member["state"] != "unresolved" or member["limitations"], "member_gap_missing", path)
    refs = [*positive, *negative]
    _check(row["support"] in positive and len(refs) == len(set(refs)) <= 40
           and all(s in sources and sources[s]["alert_ids"] == [owners[alias]] for s in refs),
           "member_source_invalid", path)
    _check(set(row["counterevidence"]) <= set(negative), "counterevidence_missing", path)
    if item["kind"] == "group":
        _check(sources[row["support"]]["ref"]["role"] == "observation", "mandatory_member_grouped", path)
    elif item["kind"] == "single" and item["reason"] != "revised":
        _check(item["reason"] == ("required" if alias in required else "distinct")
               and member["state"] == row["state"] and set(negative) == set(row["counterevidence"]),
               "member_revision_required", path)


def _check_new_opposition(findings, bound, rows, owners, sources):
    """An event finding may add observations, but new counterevidence belongs to its own member."""
    aliases = {owner: name for name, owner in owners.items()}
    for finding in findings:
        for sid in finding["counterevidence_ids"]:
            for owner in sources[sid]["alert_ids"]:
                alias = aliases[owner]
                if sid not in rows[alias]["counterevidence"]:
                    path, item = bound[alias]
                    _check(item["kind"] == "single" and item["reason"] == "revised"
                           and sid in item["counterevidence_ids"], "member_revision_required", path)


def resolve_member_scopes(body, review, source_map):
    """Check both byte limits before allocating the per-member projection.

    Input order is the explicit selection list, never the order of a JSONB map
    or the sequence the model chose for its groups.
    """
    measured = {}
    try:
        _check(review["synthesis_protocol"] == DIRECT_SYNTHESIS)
        _check(review["source_binding"] == digest(source_map)
               and len(review["source_mapping"]) == len(source_map)
               and set(review["source_mapping"].values()) == set(source_map), "original_changed")
        answer_limit, projection_limit = review["max_answer_bytes"], review["max_projection_bytes"]
        _check(type(answer_limit) is type(projection_limit) is int and min(answer_limit, projection_limit) > 0
               and review["output_limit"] == answer_limit)
        _check(isinstance(body, dict) and body.keys() == TOP, "synthesis_incomplete")
        size = len(encoded(body))
        measured["answer_bytes"] = size
        if size > answer_limit:
            raise ScopeError("output_too_large", answer_bytes=size, max_answer_bytes=answer_limit)
        owners = {name: aid for aid, name in review["member_aliases"].items()}
        bound, required = _bind(body["members"], review, owners, source_map)
        rows, order = review["rows"], review["selected_aliases"]
        expanded = body
        if "synthesis_prompt_version" in review:
            from .incident_synthesis_refs import expand_references

            expanded = expand_references(body, review, source_map)
            _check_new_opposition(expanded["findings"], bound, rows, owners, source_map)
        # This empty array already counts the key and brackets. Only inter-item commas remain.
        total = len(encoded({**expanded, "members": []})) + len(order) - 1
        for alias in order:
            path, item = bound[alias]
            total += len(encoded(_member(alias, item, rows[alias])))
            if total > projection_limit:
                raise ScopeError("projection_too_large", path, answer_bytes=size,
                                 projection_bytes_at_least=total, max_projection_bytes=projection_limit)
        measured["projection_bytes"] = total
        members, bindings = [], {}
        for alias in order:
            path, item = bound[alias]
            member = _member(alias, item, rows[alias])
            _validate_member(member, item, rows[alias], owners, source_map, required, path)
            members.append(member)
            bindings.setdefault(path, []).append(member)
        return ScopeResolution(members, bindings, size, total, expanded)
    except ScopeError as exc:
        exc.metrics.update(measured)
        raise
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError) as exc:
        raise ScopeError("synthesis_protocol_invalid", **measured) from exc
