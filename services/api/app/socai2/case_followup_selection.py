"""Task-specific followup views; select structure, never summarize prose."""
import copy
from collections import defaultdict

from pydantic import ValidationError

from . import baseline_deep_contract as deep
from . import case_incident_material
from .baseline_store import StoreError, encoded
from .case_c3_input_selection import OUTSIDE_INCIDENT, prior_refs, select_rows
from .case_citation_quality import normalized
from .case_input_hierarchy import project, render
from .citation_quality import new_review

REFERENCE_KEYS = {"evidence_ids", "source_ids", "support_ids", "counter_ids"}


def deep_answer(summary, artifacts):
    """Read the answer unit signed for the iteration that produced this question's summary."""
    answer, sources = summary["answer"], summary["source_map"]
    iterations = summary.get("iterations") or []
    iteration = iterations[-1] if iterations else {}
    receipt_id = (iteration.get("stage_delivery") or {}).get("artifact_id")
    if not receipt_id:
        return answer, sources, None

    receipt = artifacts.get(receipt_id, {}).get("content_json") or {}
    aggregate = {**answer, "reference_limitation": "逐句签收关系无法核实，只能使用原题级依据。"}
    if (receipt.get("type") != "stage_delivery" or receipt.get("stage") != "C4.deep"
            or not summary.get("run_id") or receipt.get("run_id") != summary["run_id"]
            or not iteration.get("model_step_id") or receipt.get("step_id") != iteration["model_step_id"]
            or "$.answer" not in receipt.get("use", {}).get("material_paths", [])):
        return aggregate, sources, None
    units = [u for u in receipt["retained_units"] if u["path"] == "$.answer" and u["structure_state"] == "valid"]
    if len(units) != 1 or not isinstance(units[0]["value"], dict):
        return aggregate, sources, None
    unit = units[0]
    if "statements" not in unit["value"]:
        return answer, sources, None

    # The receipt retains the unmodified model unit. Replay the same admission used for the summary.
    review = new_review()
    value = normalized(unit["value"], review)
    try:
        assembled = deep.assemble_statements(value, sources, review)
    except (deep.AnalysisRejected, ValidationError):
        return aggregate, sources, None
    if assembled.model_dump(mode="json") != answer:
        return aggregate, sources, None
    admitted = {}
    for item in unit["resolved_refs"]:
        sid = item["source_id"]
        source = sources.get(sid)
        if (source and source["ref"] == item["ref"] and source.get("alert_ids", []) == item["alert_ids"]
                and source["ref"]["role"] != "execution_receipt"):
            admitted[sid] = source
    return value, admitted, receipt_id


def render_deep_statements(value, config):
    question = {k: v for k, v in value.items() if k not in {"statements", "limitations", "alternatives"}}
    lines = [render(question, config)]
    for number, statement in enumerate(value["statements"], 1):
        evidence = {k: statement[k] for k in ("support_ids", "counter_ids")}
        parts = [f"  判断{number}　{statement['text']}　" + render(evidence, config)]
        for key, label in (("unavailable_support_count", "支持"), ("unavailable_counter_count", "反证")):
            if statement.get(key):
                parts.append(f"{statement[key]}项原{label}依据不可见")
        lines.append("；".join(parts))
    if value["limitations"]:
        lines.append("  本题待核　" + render(value["limitations"], config))
    if value["alternatives"]:
        lines.append("  本题替代解释　" + render(value["alternatives"], config))
    return "\n".join(lines)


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


def other_question_objects(base, rows, questions, question_id, projection, required, excluded_fields):
    """Only defer indexed objects on material already anchored to this question."""
    passages = base["case_boundary"].get("c3_passages") or {}
    index = passages.get("question_sources") or {}
    own = set(index.get(question_id, ()))
    if not own:
        return set()
    members = set(projection["alert_ids"])
    fields = [field for record in projection["rows"] for field in record["semantics"]["fields"]
              if field["name"] not in excluded_fields]
    if not fields or not members:
        return set()
    comparisons = defaultdict(set)
    for field in fields:
        if field.get("transform") == "identity":
            comparisons[field["source_path"]].add(encoded(field["value"]))
    indexed = {sid for ids in index.values() for sid in ids}
    required_refs = {encoded(ref) for ref in [*required, *prior_refs(rows)]}
    # The C3 index also carries declared observations, which need not be objects.
    required_refs.update(encoded(ref.model_dump(mode="json")) for q in questions for ref in q.evidence_refs)
    groups = defaultdict(list)
    for row in rows:
        ref, owners = row["ref"], row["alert_ids"]
        if (row["block"] != "material" or ref["type"] != "alert_material" or ref["role"] != "observation"
                or len(owners) != 1 or owners[0] not in members or ref.get("row_keys")):
            continue
        # This flag is frozen only when both *complete* source events match.
        path = "$.ocsf_json." + row["identical_event_field"] if row.get("identical_event_field") else ref["source_path"]
        groups[owners[0], ref["id"], path].append(row)
    anchored = {key[:2] for key, group in groups.items() if any(r["id"] in own for r in group)}
    omitted = set()
    for (owner, material, path), group in groups.items():
        ids = {r["id"] for r in group}
        if (owner, material) not in anchored or not ids & indexed or ids & own:
            continue
        if any(encoded(r["ref"]) in required_refs for r in group):
            continue
        equivalent_paths = {path, *(r["ref"]["source_path"] for r in group)}
        original_value = encoded(group[0]["original_value"])
        if any(value != original_value for p in equivalent_paths for value in comparisons.get(p, ())):
            continue
        omitted.update(ids)
    return omitted


def available_tools(catalog):
    catalog = copy.deepcopy(catalog)
    catalog["capabilities"] = [c for c in catalog["capabilities"] if c["available"]]
    return catalog
