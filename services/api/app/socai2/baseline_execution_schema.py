"""C3-only binding constraints and equivalent provider definition aliases."""
from collections import Counter
from copy import deepcopy
from string import ascii_letters


def execution_format(response_format, bindings):
    """Constrain query selectors without changing the canonical response DTO."""
    output = deepcopy(response_format)
    schema = output["json_schema"]["schema"]
    definitions = schema["$defs"]
    original = definitions["ExecutionFollowup"]

    def resolved(value):
        if "$ref" in value:
            value = definitions[value["$ref"].removeprefix("#/$defs/")]
        return deepcopy(value)

    groups = {}
    for alias, binding in bindings.items():
        members = tuple(sorted(set(binding["alert_ids"])))
        objects = tuple(sorted({obj["object_key"] for obj in binding["objects"]}))
        if not members:
            raise ValueError("execution_binding_members_empty")
        groups.setdefault((members, objects), []).append(alias)
    branches = []
    for (members, objects), aliases in sorted(groups.items()):
        query = deepcopy(original)
        props = query["properties"]
        props["mode"] = {"type": "string", "enum": ["query"]}
        props["binding_id"] = ({"$ref": "#/$defs/BindingId"} if set(aliases) == set(bindings)
            else {"type": "string", "enum": sorted(aliases)})
        members_shape = resolved(props["alert_ids"])
        if (not set(members) <= set(definitions["AlertId"]["enum"])
                or len(members) > members_shape["maxItems"]
                or not set(objects) <= set(definitions.get("ObjectKey", {}).get("enum", []))):
            raise ValueError("execution_binding_outside_canonical_scope")
        members_shape.update(minItems=len(members), maxItems=len(members), uniqueItems=True)
        members_shape["items"] = ({"$ref": "#/$defs/AlertId"}
            if set(members) == set(definitions["AlertId"]["enum"])
            else {"type": "string", "enum": list(members)})
        props["alert_ids"] = members_shape
        objects_shape = resolved(props["object_keys"])
        if objects:
            objects_shape["items"] = {"type": "string", "enum": list(objects)}
        else:
            objects_shape["maxItems"] = 0
        props["object_keys"] = objects_shape
        branches.append(query)
    other = deepcopy(original)
    other["properties"]["mode"]["enum"] = [m for m in other["properties"]["mode"]["enum"] if m != "query"]
    other["properties"]["binding_id"] = {"type": "null"}
    branches.append(other)
    if len(branches) > 1:
        # Share the identical enum, not field values or executable scopes.
        name = "ExecutionPriority"
        if name in definitions:
            raise ValueError("execution_priority_definition_collision")
        definitions[name] = deepcopy(original["properties"]["priority"])
        for branch in branches:
            branch["properties"]["priority"] = {"$ref": "#/$defs/" + name}
        definitions["ExecutionFollowup"] = {"anyOf": branches}
    else:
        definitions["ExecutionFollowup"] = other
    return output


def compact_definitions(schema, *, reachable_only=False):
    """Inline single-use definitions and give shared definitions short names.

    Call after provider transformations, which may need semantic definition
    names. Output fields, enum strings and all validation constraints are kept.
    A supplement can discard definitions unreachable from the requested fields.
    Recursive, missing and external references in the selected schema are errors.
    """
    definitions = schema.get("$defs", {})

    def ref_name(value):
        if not isinstance(value, str) or not value.startswith("#/$defs/"):
            raise ValueError("execution_schema_ref_not_local")
        raw = value.removeprefix("#/$defs/")
        if "/" in raw or "~" in raw.replace("~0", "").replace("~1", ""):
            raise ValueError("execution_schema_ref_not_definition")
        name = raw.replace("~1", "/").replace("~0", "~")
        if name not in definitions:
            raise ValueError("execution_schema_ref_missing")
        return name

    uses = Counter()
    keep = set()

    def references(node):
        found = set()
        if isinstance(node, dict):
            if "$ref" in node:
                target = ref_name(node["$ref"])
                found.add(target)
                uses[target] += 1
                if len(node) > 1:
                    # Preserve constraints alongside a reference as written.
                    keep.add(target)
            if "$defs" in node:
                raise ValueError("execution_schema_nested_definitions")
            for value in node.values():
                found.update(references(value))
        elif isinstance(node, list):
            for value in node:
                found.update(references(value))
        return found

    root = {key: value for key, value in schema.items() if key != "$defs"}
    roots = references(root)
    visited = set()

    def check(name, active):
        if name in active:
            raise ValueError("execution_schema_ref_cycle")
        if name in visited:
            return
        for child in references(definitions[name]):
            check(child, active | {name})
        visited.add(name)

    for name in (roots if reachable_only else definitions):
        check(name, set())

    aliases = {name: ascii_letters[i] if i < len(ascii_letters) else "d" + str(i)
        for i, name in enumerate(sorted(visited))}
    inline = {name for name, count in uses.items() if count == 1 and name not in keep}

    def rewrite(node):
        if isinstance(node, dict):
            if "$ref" in node:
                target = ref_name(node["$ref"])
                if target in inline:
                    return rewrite(definitions[target])
            return {key: "#/$defs/" + aliases[ref_name(value)] if key == "$ref" else rewrite(value)
                for key, value in node.items()}
        if isinstance(node, list):
            return [rewrite(value) for value in node]
        return node
    output = rewrite(root)
    shared = {
        aliases[name]: rewrite(value)
        for name, value in definitions.items()
        if name in visited and name not in inline
    }
    if shared:
        output["$defs"] = shared
    return output


def compact_execution_wire(body, *, reachable_only=False):
    """Apply only to a new C3 execution request, after prepare_request."""
    output = deepcopy(body)
    fmt = output["text"]["format"] if "text" in output else output["response_format"]["json_schema"]
    fmt["schema"] = compact_definitions(fmt["schema"], reachable_only=reachable_only)
    return output


def initial_source_wire(original, output_format, assemble):
    """Share only equivalent source sets, before provider-specific schema rewrites.

    Local refs in anyOf can be expanded again by a provider. Check both
    representations, keeping the original request if either does not shrink.
    The selected wire is the only one that proceeds to token accounting.
    """
    from .baseline_store import encoded
    from .case_group_contract import _share_sources

    candidate = deepcopy(output_format)
    try:
        schema = candidate["json_schema"]["schema"]
        _share_sources(schema)
        if len(encoded(schema)) >= len(encoded(output_format["json_schema"]["schema"])):
            return original
        wire = assemble(candidate)
    except (AttributeError, KeyError, TypeError, ValueError):
        # The ordinary wire already passed the canonical provider builder.
        # A non-applicable optional representation cannot weaken it.
        return original
    return wire if len(encoded(wire)) < len(encoded(original)) else original
