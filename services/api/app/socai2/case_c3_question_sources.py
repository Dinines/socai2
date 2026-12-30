"""Link a frozen C3 question to object observations visible on its first attempt."""
from collections import defaultdict

from .baseline_semantics import material_event, project
from .baseline_store import encoded
from .case_c3_input_selection import MISSING, material_path
from .exploration_matching import matching_value
from .material_model_boundary import same_json_value

# Named identity fields in the existing event semantics. These are observation
# positions an analyst can compare, never inferred edges or new Case objects.
PARTICIPANTS = {
    "src_hostname", "source_ip", "dst_hostname", "dest_ip", "user_name", "user_uid",
    "process_uid", "process_pid", "parent_uid", "parent_pid", "actor_process_pid",
    "actor_process_parent_pid", "actor_session_uid", "actor_session_uid_alt",
    "process_session_uid", "process_session_uid_alt",
}


def member_objects(member, aid, material, visible):
    """Resolve registered paths and typed participants on one material revision."""
    event, root = material_event(material)
    raw_event, _ = material_event({"raw_json": material.get("raw_json")})
    registered = defaultdict(set)
    for obj in member.get("objects", []):
        path = obj.get("source_path")
        if (obj.get("alert_id") != aid or obj.get("material_id") != material["id"]
                or not isinstance(path, str) or not path.startswith("$.") or not obj.get("object_key")):
            continue
        # Older rows used an event-relative path. Only qualify an existing
        # path on the primary event, with no competing raw event at that path.
        first_key = path.split(".", 2)[1]
        if first_key not in material and first_key not in {"raw_json", "ocsf_json", "raw_text"}:
            if (root == "$.ocsf_json" and material_path(raw_event, path) is not MISSING
                    and not same_json_value(raw_event, event)):
                continue
            path = root + path[1:]
        row = visible.get(path)
        if (row and same_json_value(obj.get("raw_value"), row["original_value"])
                and same_json_value(row["original_value"], material_path(material, path))):
            algorithm = None
            if obj.get("object_type") == "hash":
                if not obj.get("normalized_value"):
                    continue
                _, algorithm, rejection = matching_value(obj)
                if rejection:
                    continue
            identity = obj["object_key"], obj.get("object_type"), obj.get("namespace"), algorithm
            registered[identity].add(row["id"])

    participants = set()
    for field in project(event, root=root)["fields"]:
        row = visible.get(field["source_path"])
        if (row and field["name"] in PARTICIPANTS and field["transform"] == "identity"
                and same_json_value(row["original_value"], field["value"])):
            participants.add(row["id"])
    return registered, participants


def question_sources(questions, context, materials, rows, purposes):
    """Index only original observations, keeping member and object scopes literal."""
    by_material = defaultdict(dict)
    for row in rows:
        ref = row["ref"]
        if (ref["type"] == "alert_material" and ref["role"] == "observation"
                and len(row["alert_ids"]) == 1 and not ref.get("row_keys")):
            by_material[row["alert_ids"][0], ref["id"]][ref["source_path"]] = row

    case_members = set(context["scope"]["alert_ids"])
    case_keys = set(context["scope"]["object_keys"])
    members = {}
    for aid, member in context["alerts"].items():
        material = materials.get(aid)
        mid = (member.get("material") or {}).get("id")
        if (aid not in case_members or not material or not mid
                or material.get("id") != mid or material.get("alert_id") != aid
                or material.get("material_state") != "complete" or not (visible := by_material.get((aid, mid)))):
            continue
        registered, participants = member_objects(member, aid, material, visible)
        members[aid] = registered, participants, {encoded(r["ref"]): r["id"] for r in visible.values()}

    result = {}
    for question in questions:
        qid, scope = question["id"], question["scope"]
        kinds = purposes.get(qid, ())
        selected = set()
        declared = {encoded(ref) for ref in question.get("evidence_refs", [])}
        keys = set(scope["object_keys"])
        restricted = (scope["kind"] == "explicit_objects"
                      or bool(keys and (scope["kind"] != "whole_case" or keys != case_keys)))
        shared = defaultdict(list)
        scoped_members = scope["alert_ids"]
        if not scoped_members and scope["kind"] == "explicit_objects" and keys:
            scoped_members = members.keys()
        for aid in scoped_members:
            if aid not in members:
                continue
            registered, participants, references = members[aid]
            allowed = set()
            for identity, source_ids in registered.items():
                key, object_type, namespace, _ = identity
                if key in case_keys and (key in keys or (not keys and not restricted)):
                    allowed.update(source_ids)
                    if object_type and namespace:
                        shared[identity].append(source_ids)
            direct = {references[ref] for ref in declared & references.keys()}
            selected.update(direct & allowed if restricted else direct)
            if "registered_objects" in kinds:
                selected.update(allowed)
            if "record_participants" in kinds:
                selected.update(participants & allowed if restricted else participants)
        if "shared_objects" in kinds:
            for member_fields in shared.values():
                if len(member_fields) > 1:
                    selected.update(*member_fields)
        if selected:
            result[qid] = [r["id"] for r in rows if r["id"] in selected]
    return result
