"""Task-specific followup views; select structure, never summarize prose."""
import copy

from . import case_incident_material
from .baseline_store import StoreError, encoded
from .case_c3_input_selection import OUTSIDE_INCIDENT, select_rows
from .case_input_hierarchy import project

REFERENCE_KEYS = {"evidence_ids", "source_ids", "support_ids", "counter_ids"}


def prior(analysis, question, lead, prior_id, config, ledger, *, program_owned):
    selected = copy.deepcopy(analysis)
    policy = config["followup_input_selection"]
    if question:
        allowed = set(map(str, question.scope.alert_ids))
        answer = next((q for q in selected.get("questions", []) if q["id"] == question.id), None)
        if answer is None:
            raise StoreError("c3_question_dependency_unavailable", 422)
        selected = {"question": answer, **({"findings": [f for f in selected["findings"]
            if not f.get("alert_ids") or allowed.intersection(map(str, f["alert_ids"]))]}
            if "findings" in selected else {}), **({"followups": [f for f in selected["followups"]
            if f["question_id"] == question.id]} if "followups" in selected else {})}
    else:
        for key in policy.get("final_prior_omit", []):
            if key in selected:
                ledger.append({"reason": "c6_reassesses_from_facts_and_findings", "field": key,
                               "owner": str(prior_id)})
                selected.pop(key)
        if program_owned and "questions" in selected:
            selected["questions"] = [q for q in selected["questions"] if q["id"] != "coverage"]
        plans = [r for r in lead if str(r["source"]["ref"]["id"]) == str(prior_id)
                 and "execution_plan_index" in r["entry"]["value"]]
        if plans and [r["original"] for r in plans] == analysis.get("followups"):
            selected.pop("followups")  # The same immutable plan is shown once below.
    return project(selected, "prior", policy, ledger, "selected_C3")


def references(value, mapping):
    """Only walk typed prior analyses/answers, never guess refs in free text."""
    result = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in REFERENCE_KEYS:
                result.extend(mapping[s]["ref"] for s in child if s in mapping)
            else:
                result.extend(references(child, mapping))
    elif isinstance(value, list):
        for child in value:
            result.extend(references(child, mapping))
    return result


def rebind_incidents(base, context):
    """A saved C3 ledger can predate the coverage check. Never rewrite that ledger."""
    bindings = {path: binding for iid, item in context.incidents.items()
                for path, binding in case_incident_material.bindings(iid, item, context.alerts).items()}
    ledger = base["input_ledger"]
    rows, omissions = [], []

    def lookup(row):
        ref = row["ref"]
        path = ref["source_path"]
        binding = bindings.get(path)
        if (not binding or binding.reason or ref["type"] != "artifact" or ref.get("external") is not None
                or ref.get("row_keys") or ref["role"] != "prior_analysis" or context.citation_roles.get(path) != ref["role"]
                or binding.unit["kind"] != row["block"]):
            return None
        return binding

    for row in ledger["records"]:
        path = row["ref"].get("source_path") or ""
        if not path.startswith("$.incidents.") or not (".analysis_material.units." in path or ".diagnosis." in path):
            rows.append(row)
            continue
        binding = lookup(row)
        if binding and binding.unit["value"] == row.get("original_value"):
            rows.append({**row, **binding.metadata()})
        else:
            omissions.append({"ref": row["ref"], "reason": "incident_unit_not_applicable"})
    for item in base["omissions"]:
        path = item.get("ref", {}).get("source_path") or ""
        if item.get("reason") == OUTSIDE_INCIDENT:
            binding = lookup(item)
            if not binding or binding.alert_ids or binding.unit["scope"] != item["original_scope"]:
                continue
        omissions.append(item)
    return {**base, "input_ledger": {**ledger, "records": rows}, "omissions": omissions}


def records(base, context, config, business, required, omissions):
    # These are the already guarded frozen business records, not raw envelopes.
    # Share only structural selection with C3; question/prior selection is above.
    rows = copy.deepcopy(base["input_ledger"]["records"])
    frozen_refs = {r["id"]: copy.deepcopy(r["ref"]) for r in rows}
    original_refs = {encoded(r["ref"]): r["original_reference"] for r in rows if r.get("original_reference")}
    # C3 seals A-query references into C1 paths after selecting fields. Undo
    # that path wrapping only for the shared selector, then restore exact refs.
    for row in rows:
        row["ref"] = copy.deepcopy(row.get("original_reference", row["ref"]))
    start = len(omissions)
    selected = select_rows(rows, context.model_dump(mode="json"), config, business["render"], omissions,
                           required_refs=[original_refs.get(encoded(ref), ref) for ref in required])
    for row in selected:
        row["ref"] = frozen_refs[row["id"]]
    for item in omissions[start:]:
        if item.get("source_id") in frozen_refs and "ref" in item:
            item["ref"] = frozen_refs[item["source_id"]]
    return selected


def deferred_context(row, config):
    """Earlier judgments are dependencies, not another default synthesis layer."""
    if row["ref"]["role"] == "human_statement":
        return False  # Independent feedback can contradict the selected C3.
    if row["block"] in {"triage", "incident", "finding", "question"} or row.get("context_kind") == "prior_result":
        return True
    if row.get("membership_basis") not in {
            "history_record_identity", "history_record_outside_case", "history_record_identity_unverified"}:
        return False
    if row["ref"]["role"] == "prior_analysis":
        return True
    value = row["value"]
    return (row["ref"]["role"] == "source_label" and isinstance(value, dict) and set(value) <= {"record"}
            and isinstance(value.get("record"), dict)
            and set(value["record"]) <= set(config["c3_input_selection"]["history_catalog_fields"]))


def available_tools(catalog):
    catalog = copy.deepcopy(catalog)
    catalog["capabilities"] = [c for c in catalog["capabilities"] if c["available"]]
    return catalog
