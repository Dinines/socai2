"""Structured observations remain separate from the existing alert projection."""
from copy import deepcopy
from uuid import uuid4

from app.services import socai2_projection as p

from .test_membership_ingress import incoming, prepared


def structured_alert(tenant):
    raw = incoming(tenant)
    doc = raw.raw_event["ocsf_event"]
    doc.update({
        "device": {"hostname": str(uuid4())},
        "time": raw.event_time.isoformat(),
        "actor": {"process": {
            "uid": str(uuid4()), "pid": 27, "name": "worker",
            "file": {"path": "/opt/bin/worker", "name": "worker", "hashes": [
                {"algorithm": "SHA-256", "value": "AB" * 32},
                {"algorithm": "MD5", "value": "cd" * 16},
                {"value": "ee" * 32},
                {"algorithm": "MD5", "value": "ab" * 32},
            ]},
        }},
        "file": {"path": "/opt/bin/worker"},
    })
    raw.id = raw.deterministic_id()
    return raw


def test_clue_extraction_is_repeatable_and_does_not_change_projection():
    raw = structured_alert(uuid4())
    projected = p.project(prepared(raw), raw, p.snapshot_id(raw.id))
    before = deepcopy(projected)
    mid = p.material_id(raw)
    rows = list(p.clue_objects(raw, projected[1], mid))
    assert rows and rows == list(p.clue_objects(raw, projected[1], mid))
    assert projected == before and p.material_id(raw) == mid
    assert {obj["object_type"] for obj in projected[3]} == {"host"}


def test_unsupported_structure_and_invalid_fields_do_not_hide_valid_file():
    raw = incoming(uuid4())
    raw.event_time = None
    raw.raw_event["ocsf_event"].update({
        "unmapped": {"process": {"name": "worker"}},
        "message": "file.path=/opt/bin/worker",
        "actor": {"process": {"pid": True, "uid": [], "name": {}}},
        "file": {"name": "worker", "path": " ", "hashes": [
            None, {"value": "a" * 64}, {"algorithm": "SHA-256", "value": "g" * 64},
            {"algorithm": "unknown", "value": "a" * 64},
        ]},
    })
    raw.id = raw.deterministic_id()
    material = p.project(prepared(raw), raw, p.snapshot_id(raw.id))[1]
    rows = list(p.clue_objects(raw, material, p.material_id(raw)))
    assert [r["source_path"] for r in rows] == ["$.ocsf_json.file.name"]
    for key in ("device", "device_path", "observed_at", "time_path"):
        assert rows[0]["attributes"].get(key) is None
