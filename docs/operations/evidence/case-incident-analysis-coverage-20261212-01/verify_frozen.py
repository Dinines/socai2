"""Check P1-01 on isolated 4177 exports, without database access or model calls."""
import sys
from pathlib import Path

from app.socai2 import baseline_context, case_followup_input, case_model_boundary
from app.socai2.baseline_store import digest
from app.socai2.model_input_view import source_members
from update_processing_audit import cases_from


def verify(data):
    case, = data["cases"]
    run, = [r for r in data["runs"] if r.get("case_id") == case["id"]]
    artifacts = {r["id"]: r for r in data["artifacts"] if r["run_id"] == run["id"]}
    assert all(digest(a["content_json"]) == a["sha256"] for a in artifacts.values())
    frozen, = [r for r in artifacts.values() if r["schema_version"] == baseline_context.SCHEMA]
    view, = [r for r in artifacts.values() if r["schema_version"] == case_model_boundary.SCHEMA]
    context = baseline_context.Context.model_validate(frozen["content_json"])
    base = view["content_json"]
    (iid, incident), = context.incidents.items()
    scope = incident.diagnosis_scope
    material = incident.analysis_material
    selected = set(scope["input_selection"]["selected_alert_ids"])
    covered = set(scope["analysis_coverage"]["covered_alert_ids"])
    members = set(context.alerts)
    expected = members & covered
    assert covered < selected and expected == set(scope["case_covered_alert_ids"])
    assert incident.diagnosis_usable == bool(expected)
    paths = {f"$.incidents.{iid}.analysis_material.units.{i}.value": u
             for i, u in enumerate(material["units"]) if u["kind"] == "incident"}
    assert paths

    def check(mapping):
        found = False
        for source in mapping.values():
            ref = source["ref"]
            path = ref.get("source_path")
            if path not in paths:
                continue
            original = paths[path]["scope"]
            owners = set(original["alert_ids"]) & expected
            assert owners and owners == set(source["alert_ids"]) == set(source_members(context, ref, {}))
            assert ref["role"] == "prior_analysis" and ref["id"] == frozen["id"]
            assert source["original_scope"] == original
            found = True
        return found

    assert check(base["source_map"]) == bool(expected)
    requests = [r["content_json"]["payload"] for r in artifacts.values() if r["kind"] == "model_request"]
    assert requests and all(check(request["source_map"]) == bool(expected) for request in requests)
    # Isolate downstream selection from any generated C3 answer or new external calls.
    for stage in ("Deep", "C6"):
        prepared = case_followup_input.build(stage, context, base, artifacts,
            question_id=context.questions[0].id if stage == "Deep" else None)
        assert prepared["ready"]
        assert check(prepared["source_map"]) == bool(expected)
    assert digest(base) == view["sha256"]
    return material["source_run_id"], "none" if not expected else "full" if expected == members else "mixed"


if __name__ == "__main__":
    results = [verify(data) for *_, data, extras in cases_from(Path(sys.argv[1]))]
    assert len(results) == 3 and len({run for run, _ in results}) == 1
    assert {kind for _, kind in results} == {"none", "full", "mixed"}
    print("P1-01 frozen scope checks passed")
