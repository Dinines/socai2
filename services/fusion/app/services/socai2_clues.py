"""Path-preserving search observations. Never added to the analysis projection."""
import re
from uuid import uuid5

from app.services.received_fields import nested, parse_received_time

CLUE_VERSION = "socai2.clue.v1"
# Supported subset of https://github.com/ocsf/ocsf-schema/blob/main/objects/fingerprint.json
_ALGORITHM_IDS = {1: "md5", 2: "sha1", 3: "sha256", 4: "sha512", 8: "sha224", 9: "sha384"}
_WIDTHS = {"md5": 32, "sha1": 40, "sha224": 56, "sha256": 64, "sha384": 96, "sha512": 128}
_NAMES = {name: name for name in _WIDTHS}
_NAMES.update({name.replace("sha", "sha-"): name for name in _WIDTHS if name.startswith("sha")})


def _hashes(file, path):
    for field in ("hashes", "fingerprints"):
        items = file.get(field)
        if not isinstance(items, list):
            continue
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            value = item.get("value")
            name, code = item.get("algorithm"), item.get("algorithm_id")
            named = _NAMES.get(name.lower()) if isinstance(name, str) else None
            coded = _ALGORITHM_IDS.get(code) if type(code) is int else None
            algorithm = named or coded
            if (not algorithm or (name is not None and named != algorithm)
                    or (code is not None and coded != algorithm)):
                continue
            if (not isinstance(value, str) or len(value) != _WIDTHS[algorithm]
                    or not re.fullmatch("[a-fA-F0-9]+", value)):
                continue
            container = f"{path}.{field}[{index}]"
            key = "algorithm" if named else "algorithm_id"
            yield container, value, {"algorithm": algorithm, "algorithm_path": f"{container}.{key}"}


def _context(root, path, material):
    attrs = {"clue_version": CLUE_VERSION}
    for key in ("uid", "hostname", "name"):
        device = nested(root, "device", key)
        if isinstance(device, str) and device.strip():
            attrs.update(device=device, device_path=f"{path}.device.{key}")
            break
    for value, source in ((root.get("time"), f"{path}.time"),
                          (nested(material, "raw_json", "event_time"), "$.raw_json.event_time")):
        if parse_received_time(value) is not None:
            attrs.update(observed_at=value, time_path=source)
            break
    return attrs


def extract_clues(material, mid, namespace, source):
    root, base = material.get("ocsf_json"), "$.ocsf_json"
    if not isinstance(root, dict):
        root, base = nested(material, "raw_json", "raw_event"), "$.raw_json.raw_event"
    if not isinstance(root, dict):
        return []
    context = _context(root, base, material)
    result = []

    def add(kind, container, field, value, **extra):
        if field == "pid":
            if type(value) is not int or value < 0:
                return
            value = str(value)
        if not isinstance(value, str) or not value.strip():
            return
        path = f"{container}.{field}"
        result.append({
            "object_type": kind, "object_role": "ioc" if kind == "hash" else "entity",
            "object_key": str(uuid5(mid, path)), "namespace": namespace,
            "raw_value": value, "normalized_value": value.lower() if kind == "hash" else value,
            "source_type": source, "source_path": path,
            "attributes": {**context, "original_path": path, "container_path": container,
                           "value_kind": "digest" if kind == "hash" else field, **extra},
        })

    def file_fields(file, path):
        if isinstance(file, dict):
            for field in ("uid", "path", "name"):
                add("file", path, field, file.get(field))
            for container, value, algorithm in _hashes(file, path):
                add("hash", container, "value", value, **algorithm)

    file_fields(root.get("file"), f"{base}.file")
    for key in ("process", "actor.process", "parent_process", "target_process",
                "process.parent_process", "actor.process.parent_process"):
        process = nested(root, *key.split("."))
        if isinstance(process, dict):
            path = f"{base}.{key}"
            for field in ("uid", "pid", "path", "name"):
                add("process", path, field, process.get(field))
            file_fields(process.get("file"), f"{path}.file")
    return result
