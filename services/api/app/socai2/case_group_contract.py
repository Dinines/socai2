"""Bounded reviews supplement the ordinary Case contract only for grouped calls."""

import copy
import json
from typing import Literal

from pydantic import Field

from .baseline_contracts import Contract
from .baseline_model_view import blocked
from .baseline_store import StoreError, digest, encoded
from .case_group_plan import LEGACY_VERSION, V2_VERSION, VERSION
from .case_group_sources import require
from .incident_batch_contract import LocalMember
from .structured_output import response_format


class Part(Contract):
    finding: str = Field(min_length=1, max_length=96)
    members: list[LocalMember] = Field(min_length=1)


class RelationCheck(Contract):
    id: str
    source_ids: list[str] = Field(min_length=2, max_length=2)
    counter_ids: list[str]
    decision: Literal["supported", "unresolved"]
    gap: Literal["none", "identity", "time", "context", "missing_source", "conflict"]
    reason: str = Field(min_length=1, max_length=96)


def _decode(content):
    def unique(items):
        require(len(dict(items)) == len(items), "case_group_duplicate_key")
        return dict(items)

    try:
        raw = json.loads(content, object_pairs_hook=unique)
        require(isinstance(raw, dict), "case_group_reply_invalid")
        # Check finite values and well-formed Unicode without replacing the original.
        encoded(raw)
        return raw
    except (ValueError, TypeError, RecursionError) as exc:
        raise StoreError("case_group_reply_invalid", 422) from exc


def _by_observation(member, aliases, owner):
    """Disjoint typed branches keep provider schemas small and locally checkable."""
    observed = set(owner.values())
    branches = []
    for available in (True, False):
        cohort = [a for a in aliases if (a in observed) == available]
        if not cohort:
            continue
        branch = copy.deepcopy(member)
        props = branch["properties"]
        props["alert_ref"]["enum"] = cohort
        if available:
            props["evidence_ids"]["minItems"] = 1
            props["gap"]["enum"] = ["none", "identity", "time", "context"]
        else:
            props["evidence_ids"].update(minItems=0, maxItems=0)
            props["assessment"]["enum"] = ["unknown"]
            props["state"]["enum"] = ["unresolved"]
            props["gap"]["enum"] = ["missing_source"]
        branches.append(branch)
    return branches[0] if len(branches) == 1 else {"anyOf": branches}


def require_visible(ctx, aliases, sources):
    # A dropped observation is a preparation error, never a missing-source member.
    members = set(aliases)
    require(all(sid in sources for sid, alias in ctx["owner"].items() if alias in members),
            "case_group_unseen_source")


def local_format(ctx, aliases, *, version):
    require(version in (LEGACY_VERSION, V2_VERSION, VERSION), "case_group_version_invalid")
    output = response_format(Part, ())
    schema = output["json_schema"]["schema"]
    schema["properties"]["members"].update(minItems=len(aliases), maxItems=len(aliases))
    member = schema["$defs"]["LocalMember"]
    props = member["properties"]
    if version != LEGACY_VERSION:
        # Adapt this Case schema only. The incident contract and the normalized
        # representation used for synthesis retain the two original fields.
        del props["support"], props["counterevidence"]
        props["evidence_ids"] = {"type": "array", "items": {"type": "string", "minLength": 1}, "maxItems": 2}
        member["required"] = list(props)
    props["alert_ref"]["enum"] = aliases
    maxima = {k: max(v["enum"], key=lambda item: len(encoded(item))) for k, v in props.items() if "enum" in v}
    if version == VERSION:
        # Keep the v2 upper bound before narrowing each cohort's permitted values.
        schema["$defs"]["LocalMember"] = _by_observation(member, aliases, ctx["owner"])
    longest = []
    for alias in aliases:
        ids = sorted((s for s, a in ctx["owner"].items() if a == alias), key=lambda s: -len(encoded(s)))
        sid = ids[0] if ids else ""
        evidence = ({"evidence_ids": ids[:2]} if version != LEGACY_VERSION else
                    {"support": sid, "counterevidence": [sid]})
        longest.append({**maxima, "alert_ref": alias, **evidence, "exception": False})
    # Maximum size of the compact normalized JSON, including escaped controls.
    limit = schema["properties"]["finding"]["maxLength"]
    return output, len(encoded({"finding": "\0" * limit, "members": longest}))


def validate_local(raw, ctx, aliases):
    try:
        result = Part.model_validate(raw, strict=True)
    except ValueError as exc:
        raise StoreError("case_group_part_invalid", 422) from exc
    require(bool(result.finding.strip()) and not blocked(raw), "case_group_part_invalid")
    require(len(result.members) == len(aliases) and {r.alert_ref for r in result.members} == set(aliases),
            "case_group_member_coverage_invalid")
    for row in result.members:
        if not row.support:
            require(row.alert_ref not in ctx["owner"].values() and row.gap == "missing_source"
                    and row.assessment == "unknown" and row.state == "unresolved" and not row.counterevidence,
                    "case_group_part_source_missing")
            continue
        refs = [row.support, *row.counterevidence]
        require(len(set(refs)) == len(refs) and all(ctx["owner"].get(s) == row.alert_ref for s in refs),
                "case_group_part_source_invalid")
        require(row.gap != "missing_source" and (row.assessment != "conflict" or row.counterevidence)
                and (row.assessment != "unknown" or row.gap != "none")
                and (row.state == "unresolved" or (
                    row.assessment == "observed" and row.gap == "none" and not row.counterevidence
                )), "case_group_part_state_invalid")
    return result.model_dump(mode="json")


def _bound_group(ctx, plan, plan_id, request):
    """Resolve protocol from the admitted request, never from the response shape."""
    require(isinstance(plan, dict) and isinstance(request, dict)
            and isinstance(request.get("case_group"), dict), "case_group_part_binding_invalid")
    group = request["case_group"]
    version = plan.get("version")
    legacy = version == LEGACY_VERSION
    require(version in (LEGACY_VERSION, V2_VERSION, VERSION)
            and (group.get("version") == version or legacy and "version" not in group), "case_group_version_invalid")
    invalid = "case_group_part_binding_invalid"
    number = group.get("index")
    require(plan.get("type") == "case_group_plan" and plan.get("state") == "ready"
            and plan.get("stage") == ctx["stage"] == group.get("stage", ctx["stage"] if legacy else None)
            and plan.get("source_binding") == ctx["source_binding"] == group.get("source_binding")
            and plan.get("members") == {row["alert_id"]: a for a, row in ctx["members"].items()}
            and isinstance(plan_id, str) and plan_id and group.get("plan_artifact_id") == plan_id
            and isinstance(request.get("input_artifact_ids"), list) and plan_id in request["input_artifact_ids"]
            and group.get("purpose") == "local_analysis" and type(number) is int
            and isinstance(plan.get("parts"), list) and 1 <= number <= len(plan["parts"]), invalid)
    part = plan["parts"][number - 1]
    require(isinstance(part, dict) and type(part.get("part_no")) is int and part["part_no"] == number
            and isinstance(part.get("measurement"), dict) and isinstance(request.get("body"), dict)
            and part["measurement"].get("body_sha256") == group.get("body_sha256") == digest(request["body"]), invalid)
    aliases = part.get("aliases")
    require(isinstance(aliases, list) and aliases and aliases == group.get("aliases")
            and all(isinstance(a, str) and a in ctx["members"] for a in aliases)
            and len(set(aliases)) == len(aliases), "case_group_members_invalid")
    sources = request.get("source_map")
    require(isinstance(sources, dict) and isinstance(part.get("source_ids"), list)
            and len(part["source_ids"]) == len(sources)
            and all(isinstance(s, str) for s in part["source_ids"]) and set(part["source_ids"]) == sources.keys()
            and all(s in ctx["source_map"] and row == ctx["source_map"][s] for s, row in sources.items()), invalid)
    if version == VERSION:
        require_visible(ctx, aliases, sources)
    return version, number, aliases


def _normalize_v2(raw, ctx, aliases):
    """Preserve the original answer and both directions. Never deduplicate a reply."""
    require(isinstance(raw.get("members"), list), "case_group_part_invalid")
    members = []
    for row in raw["members"]:
        require(isinstance(row, dict) and "support" not in row and "counterevidence" not in row
                and isinstance(row.get("evidence_ids"), list), "case_group_part_invalid")
        refs = row["evidence_ids"]
        alias = row.get("alert_ref")
        require(alias in aliases and len(refs) <= 2
                and all(isinstance(s, str) and s and ctx["owner"].get(s) == alias for s in refs)
                and len(set(refs)) == len(refs), "case_group_part_source_invalid")
        normalized = row.copy()
        del normalized["evidence_ids"]
        members.append({**normalized, "support": refs[0] if refs else "", "counterevidence": refs[1:]})
    return {**raw, "members": members}


def check_part(content, ctx, *, plan, plan_id, request):
    version, number, aliases = _bound_group(ctx, plan, plan_id, request)
    raw = _decode(content)
    if version != LEGACY_VERSION:
        raw = _normalize_v2(raw, ctx, aliases)
    local = validate_local(raw, ctx, aliases)
    for row in local["members"]:
        if row["support"]:
            require(all(s in request["source_map"] for s in [row["support"], *row["counterevidence"]]),
                    "case_group_unseen_source")
    return {"part_no": number, "source_binding": ctx["source_binding"], **local}


def cross_relations(ctx, parts):
    group = {alias: n for n, aliases in enumerate(parts, 1) for alias in aliases}
    require(len(parts) >= 2 and all(parts) and group.keys() == ctx["members"].keys()
            and sum(map(len, parts)) == len(group), "case_group_member_coverage_invalid")
    return [{**copy.deepcopy(edge), "groups": [group[edge["left"]], group[edge["right"]]]}
            for edge in ctx["relations"] if group[edge["left"]] != group[edge["right"]]]


def _source_enum(node):
    """Only literal string allowlists can be factored without changing other constraints."""
    if isinstance(node, dict) and node.keys() == {"type", "enum"} and node["type"] == "string":
        values = node["enum"]
        if isinstance(values, list) and all(isinstance(s, str) for s in values) and len(set(values)) == len(values):
            return set(values)
    return set()


def _share_sources(schema):
    defs = schema.get("$defs", {})
    if not isinstance(defs, dict) or "DirectObservationId" in defs or "OtherEvidenceId" in defs:
        return

    def ref(name):
        return {"$ref": "#/$defs/" + name}

    def source_array(obj, field):
        if isinstance(obj, dict) and isinstance(obj.get("properties"), dict):
            node = obj["properties"].get(field)
            if isinstance(node, dict) and node.get("type") == "array" and _source_enum(node.get("items")):
                return node
        return {}

    # Keep the array bounds, direction and role at the original call site.
    severity = source_array(schema.get("properties", {}).get("severity_opinion", {}), "source_refs")
    if severity and severity["items"] == defs.get("EvidenceSourceId"):
        severity["items"] = ref("EvidenceSourceId")
    conflict = source_array(defs.get("Conflict", {}), "evidence_ids")
    for variant in defs.get("Finding", {}).get("anyOf", []):
        support = source_array(variant, "support_ids")
        if conflict and support and support["items"] == conflict["items"]:
            defs["DirectObservationId"] = conflict["items"]
            conflict["items"] = support["items"] = ref("DirectObservationId")
            break

    # The observed, evidence and visible sets need not be nested. Reuse only
    # proven subsets. Flat alternatives keep every resolved anyOf branch typed.
    smaller, previous, terms = set(), None, []
    for name in ("DirectObservationId", "EvidenceSourceId", "SourceId"):
        values = _source_enum(defs.get(name))
        if not values:
            continue
        if smaller == values:
            defs[name] = ref(previous)
        elif smaller and smaller < values:
            rest = {"type": "string", "enum": [s for s in defs[name]["enum"] if s not in smaller]}
            if name == "EvidenceSourceId" and values < _source_enum(defs.get("SourceId")):
                defs["OtherEvidenceId"] = rest
                rest = ref("OtherEvidenceId")
            terms = [*terms, rest]
            defs[name] = {"anyOf": terms}
        else:
            terms = [ref(name)]
        smaller, previous = values, name


def relation_array(edges):
    check = RelationCheck.model_json_schema()
    check["properties"]["id"]["enum"] = [edge["id"] for edge in edges]
    return {"type": "array", "items": check, "minItems": len(edges), "maxItems": len(edges)}


def synthesis_format(output_format, ctx, parts, *, segmented=False):
    edges = [] if segmented else cross_relations(ctx, parts)
    result = copy.deepcopy(output_format)
    schema = result["json_schema"]["schema"]
    _share_sources(schema)
    if len(encoded(schema)) >= len(encoded(output_format["json_schema"]["schema"])):
        if not edges:
            return output_format
        result = copy.deepcopy(output_format)
        schema = result["json_schema"]["schema"]
    if not edges:
        return result
    schema["properties"]["group_checks"] = relation_array(edges)
    schema["required"].append("group_checks")
    return result


def _without_checks(content, raw):
    """Hide just the internal top-level pair. Unit offsets refer to the real answer."""
    decoder = json.JSONDecoder()
    pos = content.index("{") + 1
    comma = None
    for name in raw:
        start = content.index('"', pos)
        _, end = decoder.raw_decode(content, start)
        pos = content.index(":", end) + 1
        while content[pos].isspace():
            pos += 1
        _, end = decoder.raw_decode(content, pos)
        if name == "group_checks":
            if comma is not None:
                start = comma
            elif len(raw) > 1:
                end = content.index(",", end) + 1
            return content[:start] + " " * (end - start) + content[end:]
        comma = content.index(",", end)
        pos = comma + 1


def checked_content(content, edges):
    raw = _decode(content)
    if not edges:
        require("group_checks" not in raw, "case_group_relation_unplanned")
        return content
    validate_relations(raw.get("group_checks"), edges)
    return _without_checks(content, raw)


def validate_relations(checks, edges):
    require(isinstance(checks, list) and len(checks) == len(edges), "case_group_relation_missing")
    require(not blocked(checks), "case_group_relation_invalid")
    expected = {e["id"]: e for e in edges}
    for item in checks:
        try:
            result = RelationCheck.model_validate(item, strict=True)
        except ValueError as exc:
            raise StoreError("case_group_relation_invalid", 422) from exc
        edge = expected.pop(result.id, None)
        require(edge and result.reason.strip() and result.source_ids == edge["source_ids"]
                and sorted(result.counter_ids) == sorted(edge["counter_ids"]), "case_group_relation_source_invalid")
        require((result.decision == "unresolved" and result.gap != "none") or (
            result.decision == "supported" and result.gap == "none" and edge["strength"] == "strong"
            and not edge["counter_ids"] and not edge.get("pending")
        ), "case_group_relation_direction_invalid")
    require(not expected, "case_group_relation_missing")
