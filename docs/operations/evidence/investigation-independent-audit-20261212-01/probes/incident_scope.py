"""Offline structural regression probe. A successful exit reproduces two mismatches."""

import json
from uuid import uuid4

import jsonschema
from app.socai2 import (
    ai_stage_delivery as stage,
)
from app.socai2 import (
    case_c3_input_selection as select,
)
from app.socai2 import (
    case_incident_material as mat,
)
from app.socai2 import case_input_text as cit
from app.socai2 import (
    incident_delivery,
    incident_inputs,
    stage_results,
)
from app.socai2.baseline_context import reference
from app.socai2.incident_output_adapter import candidate_schema
from app.socai2.runtime_policy import load_case_profile

a, b, i, r = [str(uuid4()) for _ in range(4)]
ref = reference("artifact", i, "source_label", "$.members.0.alert")
prep = {
    "member_aliases": {a: "A", b: "B"},
    "source_map": {
        "S1": {"alert_ids": [a], "ref": ref},
        "S2": {
            "alert_ids": [b],
            "ref": reference("artifact", i, "source_label", "$.members.1.alert"),
        },
    },
    "data": {
        "members": [{"alert_id": x, "included": 1, "triage_eligible": True} for x in [a, b]],
        "omissions": {},
    },
}
sample = {
    "diagnosis": {
        "summary": "_",
        "conclusion": "_",
        "limitations": [],
        "source_ids": ["S1"],
    },
    "members": [
        {
            "alert_ref": alias,
            "state": state,
            "assessment": "_",
            "source_ids": ids,
            "limitations": [],
        }
        for alias, state, ids in [
            ("A", "unresolved", ["S1"]),
            ("B", "not_reviewed", []),
        ]
    ],
    "findings": [],
    "open_questions": [],
}
source = {
    "input_selection": {"selected_alert_ids": [a, b], "omitted_count": 0},
    "selection_version": incident_inputs.SELECTION_VERSION,
    "members": [{"alert": {"id": x}, "material": None, "objects": []} for x in [a, b]],
}
sample.update(
    business_verdict="needs_review",
    severity_opinion={
        "level": "info",
        "reason": "_",
        "impact_basis": {"confirmed": [], "potential": []},
        "source_refs": ["S1"],
        "limitations": [],
    },
)
schema = candidate_schema(prep)
jsonschema.validate(sample, schema)
rec = stage.receive("I", json.dumps(sample), prep, r)
assert rec["result"] is not None
pub = incident_delivery.assess(
    source,
    output=rec["result"].model_dump(mode="json"),
    members=rec["validated_members"],
)
cov = incident_inputs.coverage(source, {"delivery_assessment": pub})
assert cov["covered_alert_ids"] == [a] and pub["state"] == "partial"
units, _ = mat.project(rec, rec["analysis"], source, i, prep["source_map"])
for pos, u in enumerate(units):
    if u["path"] in ("$.diagnosis.summary", "$.diagnosis.conclusion"):
        assert mat.source_members(
            {"units": units},
            f"$.incidents.{i}.analysis_material.units.{pos}.value",
            [b],
        ) == [b]
        assert not select.outside_incident(
            {
                "block": "incident",
                "original_scope": u["scope"],
                "ref": {"role": "prior_analysis"},
            },
            {b},
        )
assert sum(u["path"] in ("$.diagnosis.summary", "$.diagnosis.conclusion") for u in units) == 2
assert rec["delivery"]["state"] == "complete"
print("COVERAGE_PROJECTION_DISAGREEMENT_CONFIRMED")

prof = load_case_profile({"profile": "case-input-v1.json"})
ctx = {
    "scope": {"alert_ids": [b], "object_keys": []},
    "questions": [],
    "alerts": {b: {"alert": {"id": b}, "triage": None, "objects": []}},
    "incidents": {
        i: {
            "analysis_material": {"units": units, "receipt": rec},
            "diagnosis_usable": False,
            "diagnosis_scope": {"case_covered_alert_ids": []},
        }
    },
}
sample_context = {
    "context": ctx,
    "context_id": str(uuid4()),
    "materials": {},
    "query_source": {},
    "data": {"items": []},
    "request": {"source_map": {}},
}
actual = cit.prepare(sample_context, prof.config, prof.business)
indices = [pos for pos, u in enumerate(units) if u["path"] in ("$.diagnosis.summary", "$.diagnosis.conclusion")]
for pos in indices:
    path = f"$.incidents.{i}.analysis_material.units.{pos}.value"
    sid = next(k for k, v in actual["source_map"].items() if v["ref"]["source_path"] == path)
    assert actual["source_map"][sid]["alert_ids"] == [b] and sid in actual["user"]
print("C3_MODEL_INPUT_INCLUDES_UNREVIEWED_MEMBER_UNDER_SUMMARY_AND_CONCLUSION")
sample["members"][1].update(state="summarized", source_ids=["S1"])
jsonschema.validate(sample, schema)
rec = stage.receive("I", json.dumps(sample), prep, r)
assert rec["result"] is not None and any(
    q["code"] == "source_scope_diagnostic" for q in rec["quality"]["issues"]
)
stored = rec["result"].model_dump(mode="json")
stage_results.validate_refs(stored, source, i)
assert stored["findings"][1]["support"] == [ref] and stored["findings"][1]["scope"]["alert_ids"] == [b]
print("OUT_OF_SCOPE_SUPPORT_ACCEPTED_CONFIRMED")
