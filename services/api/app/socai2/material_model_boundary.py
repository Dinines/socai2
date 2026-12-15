"""Select platform-owned material fields using the original frozen material."""
import copy
import json
from decimal import Decimal, InvalidOperation

from . import material_json
from .baseline_store import digest

MATERIAL_BACKEND_REASON = "platform_material_metadata"
MISSING = object()


def _full_alert(raw, render):
    fields = render["raw_alert_envelope"]["required_fields"]
    return isinstance(raw, dict) and all(type(raw.get(key)).__name__ == kind for key, kind in fields.items())


def owned_raw_alert(material, render):
    if not isinstance(material.get("raw_json"), dict):
        return False
    enrichment = material.get("enrichment")
    version = render["enrichment_schema"]
    return (material.get("source_version") == version
            or isinstance(enrichment, dict) and enrichment.get("schema_version") == version
            or _full_alert(material["raw_json"], render))


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate_source_key")
    return result


def same_json_value(left, right):
    """Compare JSON scalar types, dictionary keys and array positions."""
    if isinstance(left, Decimal) or isinstance(right, Decimal):
        return (type(left) in (float, Decimal) and type(right) in (float, Decimal)
                and Decimal(str(left)) == Decimal(str(right)))
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            isinstance(key, str) and same_json_value(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_json_value(a, b) for a, b in zip(left, right, strict=True))
    return type(left) in {str, int, float, bool, type(None)} and left == right


def parse_structured(text, *, preserve_decimals=False):
    """Only return native fields when their eventual JSON encoding is lossless."""
    def number(token):
        exact = Decimal(token)
        native = float(token)
        if Decimal(str(native)) == exact:
            return native
        if preserve_decimals:
            return exact
        # Field renderers use native JSON. Keep the whole source text instead.
        raise ValueError("material_number_requires_exact_text")

    try:
        value = json.loads(text, object_pairs_hook=unique_object, parse_float=number)
        if isinstance(value, (dict, list)):
            material_json.dumps(value).encode()  # Reject non-finite numbers and invalid Unicode.
            return value
    except (ValueError, TypeError, InvalidOperation, RecursionError):
        pass
    return None


def select_material(material, render, omissions):
    """Keep source addressing intact, including string-typed serialized sources."""
    raw, ocsf = material.get("raw_json"), material.get("ocsf_json")
    owned = owned_raw_alert(material, render)
    event = raw.get("raw_event") if owned else None
    wrapped = event.get("ocsf_event") if isinstance(event, dict) else None
    paths = render.get("known_metadata_paths", render.get("metadata_paths", []))
    event_root = "$.raw_json.raw_event."
    event_keys = [p[len(event_root):] for p in paths if p.startswith(event_root) and "." not in p[len(event_root):]]
    row_root = event_root + "telemetry.*."
    row_keys = [p[len(row_root):] for p in paths if p.startswith(row_root)]
    ocsf_keys = [p.removeprefix("$.ocsf_json.") for p in paths if p.startswith("$.ocsf_json.")]
    alert_keys = [*render["raw_alert_envelope"]["backend_fields"],
                  *render.get("incident_only", {}).get("raw_alert_backend_fields", [])]

    def ledger(path, value):
        omissions.append({"material_id": material["id"], "path": path,
                          "reason": MATERIAL_BACKEND_REASON, "value_sha256": digest(value)})

    def flat_transport(value):
        # Legacy raw_data may serialize a received source event directly.
        return (owned and isinstance(value, dict) and isinstance(value.get("event_id"), str)
                and isinstance(raw.get("source_event_ids"), list) and value["event_id"] in raw["source_event_ids"]
                and isinstance(raw.get("tenant_id"), str) and value.get("tenant_id") == raw["tenant_id"]
                and isinstance(raw.get("connector_id"), str) and value.get("connector_id") == raw["connector_id"])

    def connector_scope(value):
        return all(isinstance(value.get(key), str) for key in ("source", "tenant_id", "connector_id", "connector_type"))

    def transport(value, *, alert_event=False):
        doc = value.get("ocsf_event")
        if not isinstance(doc, dict):
            return flat_transport(value)
        return (value.get("schema_version") == "v1" and isinstance(value.get("tenant_id"), str)
                and isinstance(value.get("connector_type"), str)
                or alert_event and connector_scope(value)
                or owned and same_json_value(value, event)
                and (isinstance(raw.get("tenant_id"), str) and value.get("tenant_id") == raw["tenant_id"]
                     or isinstance(value.get("source_ocsf_json"), str)
                     and same_json_value(parse_structured(value["source_ocsf_json"], preserve_decimals=True), doc)))

    def role(value):
        if not isinstance(value, dict):
            return None
        if (owned and same_json_value(value, raw)) or _full_alert(value, render):
            return "alert"
        if same_json_value(value, ocsf) or owned and same_json_value(value, wrapped):
            return "ocsf"
        if transport(value):
            return "transport"
        return None

    def clean_text(text, path, *, audit):
        if not isinstance(text, str):
            return text

        def project(value):
            if isinstance(value, list):
                return [project(child) for child in value]
            kind = role(value)
            return clean(value, kind, path, audit=False) if kind else value

        parsed = parse_structured(text, preserve_decimals=True)
        if parsed is None:
            return text
        selected = project(parsed)
        if same_json_value(selected, parsed):
            return text
        if audit:
            ledger(path, text)
        return material_json.dumps(selected) if selected else MISSING

    def clean(value, kind, path, *, audit):
        result = copy.deepcopy(value)
        keys = {"alert": alert_keys, "ocsf": ocsf_keys, "transport": event_keys, "row": row_keys, "wrapper": ()}[kind]
        for key in keys:
            parent = result
            *ancestors, leaf = key.split(".")
            for segment in ancestors:
                parent = parent.get(segment) if isinstance(parent, dict) else None
            if isinstance(parent, dict) and leaf in parent:
                original = parent.pop(leaf)
                if audit:
                    ledger(path + "." + key, original)
        if kind == "alert" and isinstance(result.get("raw_event"), dict):
            body = result["raw_event"]
            if type(body.get("class_uid")) is int or same_json_value(body, ocsf):
                nested = "ocsf"
            else:
                nested = "transport" if transport(body, alert_event=True) else "wrapper"
            result["raw_event"] = clean(body, nested, path + ".raw_event", audit=audit)
        elif kind in {"transport", "wrapper"}:
            if isinstance(result.get("ocsf_event"), dict):
                result["ocsf_event"] = clean(result["ocsf_event"], "ocsf", path + ".ocsf_event", audit=audit)
            if isinstance(result.get("telemetry"), list):
                result["telemetry"] = clean_rows(result["telemetry"], path + ".telemetry", audit, kind == "transport")
        for key in {"ocsf": ("raw_data",), "transport": ("source_ocsf_json",), "wrapper": ("source_ocsf_json",)}.get(kind, ()):
            if key in result:
                projected = clean_text(result[key], path + "." + key, audit=audit)
                if projected is MISSING:
                    result.pop(key)
                else:
                    result[key] = projected
        return result

    def clean_rows(rows, path, audit, owned_transport):
        return [clean(row, "transport" if isinstance(row.get("ocsf_event"), dict) else "row",
                      f"{path}.{index}", audit=audit) if isinstance(row, dict)
                and (transport(row) or owned_transport and connector_scope(row)) else row
                for index, row in enumerate(rows)]

    view = dict(material)
    raw_role = "alert" if owned else role(raw)
    if raw_role:
        view["raw_json"] = clean(raw, raw_role, "$.raw_json", audit=True)
    if isinstance(ocsf, dict):
        view["ocsf_json"] = clean(ocsf, "ocsf", "$.ocsf_json", audit=True)
    if isinstance(material.get("raw_text"), str):
        text = clean_text(material["raw_text"], "$.raw_text", audit=True)
        if text is MISSING:
            view.pop("raw_text")
        else:
            view["raw_text"] = text
    return view


def visible_material_items(items, source_map, materials):
    """Project after the original guards, preserving the original reference paths."""
    visible = []
    for item in items:
        ref = source_map[item["id"]]["ref"]
        path = ref["source_path"] or ""
        if (ref["type"] != "alert_material" or ref["id"] not in materials
                or path.removeprefix("$.").partition(".")[0] not in {"raw_text", "raw_json", "ocsf_json"}):
            visible.append(item)
            continue
        value = materials[ref["id"]]
        for key in path.removeprefix("$.").split("."):
            if isinstance(value, list) and key.isdecimal() and int(key) < len(value):
                value = value[int(key)]
            elif isinstance(value, dict) and key in value:
                value = value[key]
            else:
                value = MISSING
                break
        if value is not MISSING:
            visible.append({**item, "value": value})
    return visible
