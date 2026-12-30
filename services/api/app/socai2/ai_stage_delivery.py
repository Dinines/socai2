"""A/I admission of actual closed units, with immutable sources and sparse analysis."""
import copy
import hashlib
import json
from collections import Counter

from pydantic import TypeAdapter, ValidationError

from . import alert_attck, business_verdict, severity_opinion
from . import alert_output_adapter as alert
from . import incident_output_adapter as incident
from .answer_validation import Checks
from .baseline_contracts import Scope
from .baseline_model_view import blocked
from .baseline_store import StoreError
from .citation_quality import issue, new_review, record_references
from .closed_json_units import read_units
from .evidence_qualification import claim_error, claim_members, validate_claim
from .runtime_policy import DIRECT_SYNTHESIS
from .stage_delivery import Unit
from .stage_result_contracts import IncidentOutput

A_FIELDS = ("verdict", "confidence", "rationale", "evidence_ids")
I_FIELDS = ("summary", "conclusion", "source_ids", "limitations")
I_ARRAYS = ("members", "findings", "open_questions")
CONTENT_PATH = "$.raw.choices[0].message.content"


def selection(stage):
    if stage == "A":
        return {"fields": tuple((key,) for key in A_FIELDS), "arrays": (("recommendations",), (alert_attck.FIELD,))}
    if stage == "I":
        return {"fields": tuple(("diagnosis", key) for key in I_FIELDS),
                "arrays": tuple((key,) for key in I_ARRAYS)}
    raise ValueError("unsupported_ai_stage")


def key_of(path):
    return path.removeprefix("$.").split("[", 1)[0]


def template_members(units, review):
    """Expand signed text bindings by original unit path, never by frozen alias order."""
    from .incident_batch_synthesis import PROTOCOL_ERROR, expand_members

    rows = {"members": [], "member_texts": []}
    ends = {}
    for unit in units:
        key = key_of(unit["path"])
        if key not in rows:
            continue
        if (unit["kind"] != key or unit["path"] != f"$.{key}[{len(rows[key])}]"
                or unit["value_span"][0] < ends.get(key, 0)):
            raise StoreError(PROTOCOL_ERROR, 422)
        rows[key].append(unit["value"])
        ends[key] = unit["value_span"][1]
    expanded = expand_members(rows["members"], rows["member_texts"], review)
    return {f"$.members[{i}]": row for i, row in enumerate(expanded)}


def checked_value(stage, unit, prepared):
    key, raw = key_of(unit["path"]), unit["value"]
    if blocked(raw):
        raise StoreError("unit_content_blocked", 422)
    if unit["kind"] == "empty_array":
        if key == "members":
            raise StoreError("required_array_empty", 422)
        return []
    if stage == "A":
        typ = alert.legacy.Advice if key == "recommendations" else alert.Answer.model_fields[key].rebuild_annotation()
    elif key.startswith("diagnosis."):
        typ = incident.BoundaryDiagnosis.model_fields[key.split(".")[1]].rebuild_annotation()
    else:
        typ = {"members": incident.BoundaryMember, "findings": incident.BoundaryFinding,
               "open_questions": incident.BoundaryQuestion}[key]
    if stage == "I" and key == "members" and "synthesis_protocol" in prepared.get("batch_review", {}):
        from .incident_batch_synthesis import (
            COMPACT_SYNTHESIS,
            expand_member,
            synthesis_protocol,
        )

        if synthesis_protocol(prepared["batch_review"]) == COMPACT_SYNTHESIS:
            raw = expand_member(raw)
    if stage == "I" and key == "findings" and prepared.get("batch_review"):
        # Resolve both directions in the same immutable unit. The batch
        # receiver validates the check IDs and splits the projected references.
        from .incident_batch_synthesis import BatchFinding

        finding = BatchFinding.model_validate(raw, strict=True)
        raw = finding.model_dump(exclude={"check_ids", "counterevidence_ids", "determination"})
        raw["source_ids"] = [*finding.source_ids, *finding.counterevidence_ids]
    item = TypeAdapter(typ).validate_python(raw, strict=True)
    value = item.model_dump(mode="json") if hasattr(item, "model_dump") else item
    if stage == "I" and key in I_ARRAYS:
        aliases = {alias: aid for aid, alias in prepared["member_aliases"].items()}
        names = [value["alert_ref"]] if key == "members" else value["alert_refs"]
        if not names or len(names) != len(set(names)) or not set(names) <= set(aliases):
            raise StoreError("incident_answer_scope_invalid", 422)
        value = copy.deepcopy(value)
        if key == "members":
            value["alert_id"] = aliases[value.pop("alert_ref")]
        else:
            value["alert_ids"] = [aliases[a] for a in value.pop("alert_refs")]
    return value


def references(ids, sources, quality, path, owned=None, *, required=True):
    record_references(quality, ids, sources, path, owned, required=required)
    if len(ids) != len(set(ids)):
        issue(quality, "duplicate_source", path, source_ids=ids)
    known = list(dict.fromkeys(s for s in ids if s in sources))
    if set(ids) - set(sources):
        issue(quality, "unbound_source_ids", path, unresolved_ids=sorted(set(ids) - set(sources)))
    actual = {a for sid in known for a in sources[sid].get("alert_ids", [])}
    if owned is not None and (actual != set(owned) or any(not sources[s].get("alert_ids") for s in known)):
        issue(quality, "source_scope_diagnostic", path, declared_members=owned,
              resolved_members={s: sources[s].get("alert_ids", []) for s in known})
    return [{"source_id": sid, "alert_ids": claim_members(sources[sid]), "ref": sources[sid]["ref"]}
            for sid in known]


def scope(ids):
    return Scope(kind="selected_alerts", alert_ids=ids, object_keys=[], window_start=None,
                 window_end=None, limitations=["frozen_incident_members_only"]).model_dump(mode="json")


def project_incident(key, item, index, refs):
    if key == "members":
        return {"id": "member:" + item["alert_id"], "statement": item["assessment"],
            "state": "inferred" if item["state"] == "summarized" else "unresolved", "scope": scope([item["alert_id"]]),
            "support": refs, "counterevidence": [], "limitations": [*item["limitations"], "member_coverage:" + item["state"]]}
    if key == "findings":
        return {"id": f"F{index + 1}", "statement": item["statement"], "state": item["state"],
            "scope": scope(item["alert_ids"]), "support": refs, "counterevidence": [],
            "limitations": [*item["limitations"], "event_synthesis_not_independent_observation"]}
    return {"id": f"Q{index + 1}", "text": item["text"], "scope": scope(item["alert_ids"]),
        "evidence_requirements": item["evidence_requirements"], "state": "open", "answer": None,
        "evidence_refs": refs, "limitations": ["question_not_a_fact"]}


def _record(unit, content, original_id, content_path, declared, resolved, issues):
    start, end = unit["value_span"]
    return Unit.model_validate({**unit, "original_artifact_id": original_id,
        "original_content_path": content_path, "value_sha256": hashlib.sha256(content[start:end].encode()).hexdigest(),
        "declared_scope": declared, "resolved_refs": resolved, "structure_state": "valid",
        "quality_issues": issues}).model_dump(mode="json")


def _direct_unit(unit, members, prepared, quality, by_alias):
    """Sign one real row. Each analysis item has only the support belonging to that member."""
    path, names, resolved = unit["path"], [], []
    sources = prepared["source_map"]
    for member in members:
        alias = member["alert_ref"]
        value = checked_value("I", {**unit, "value": member}, prepared)
        owner = value["alert_id"]
        coverage = next(m for m in prepared["data"]["members"] if m["alert_id"] == owner)
        if not coverage.get("included"):
            raise StoreError("incident_member_not_read", 422)
        ids = [*value["source_ids"], *unit["value"].get("counterevidence_ids", [])]
        refs = references(ids, sources, quality, path, [owner])
        validate_claim(ids, sources, [owner])
        validate_claim(value["source_ids"], sources, [owner], direct=value["state"] == "summarized")
        checks = Checks(citation_review=quality)
        checks.prose(value["assessment"], path + ".assessment", ids, sources,
                     prepared["data"], "incident_answer", owned=[owner])
        for index, text in enumerate(value["limitations"]):
            checks.prose(text, f"{path}.limitations[{index}]", ids, sources,
                         prepared["data"], "incident_answer", owned=[owner])
        support = [r["ref"] for r in refs if r["source_id"] in value["source_ids"]]
        by_alias[alias] = (value, project_incident("members", value, None, support))
        names.append(alias)
        resolved.extend(refs)
    return {"alert_refs": names}, resolved


def _direct_rejection(exc, metrics, parsed, finish_reason):
    path = getattr(exc, "path", "$")
    return {"analysis": {}, "result": None, "validated_members": [], "retained_units": [],
        "scope_metrics": {**metrics, **getattr(exc, "metrics", {}), "path": path},
        "missing_units": [], "invalid_units": [{"path": path, "reason_code": exc.code}],
        "quality": new_review(), "parse": {"state": "complete_json" if parsed else "unusable",
            "truncated": finish_reason == "length", "reasons": [] if parsed else [exc.code]},
        "delivery": {"state": "none", "reasons": [exc.code]},
        "use": {"material_paths": [], "dispatch_paths": [], "conclusion_available": False,
                "adoption_eligible": False, "comparison_eligible": False, "reasons": [exc.code]}}


def receive(stage, content, prepared, original_artifact_id, *, finish_reason="stop", original_content_path=CONTENT_PATH):
    selected = selection(stage)
    if prepared.get("knowledge_map"):
        selected["fields"] = (*selected["fields"], ("knowledge_ids",))
    batch_review = prepared.get("batch_review") if stage == "I" else None
    direct, by_alias, metrics, referenced = None, {}, {}, {}
    if batch_review and batch_review.get("synthesis_protocol") == DIRECT_SYNTHESIS:
        from .incident_member_scopes import (
            ScopeError,
            decode_answer,
            resolve_member_scopes,
        )

        metrics = {k: batch_review.get(k) for k in ("max_answer_bytes", "max_projection_bytes")}
        parsed = False
        try:
            if finish_reason != "stop":
                raise ScopeError("synthesis_incomplete")
            if batch_review.get("member_aliases") != prepared.get("member_aliases"):
                raise ScopeError("synthesis_protocol_invalid")
            body = decode_answer(content)
            parsed = True
            if prepared.get("knowledge_map"):
                body.pop("knowledge_ids", None)
            direct = resolve_member_scopes(body, batch_review, prepared["source_map"])
            if "synthesis_prompt_version" in batch_review:
                from .incident_synthesis_refs import reference_units

                referenced = reference_units(direct.expanded)
            metrics.update(answer_bytes=direct.answer_bytes, projection_bytes=direct.projection_bytes)
        except StoreError as exc:
            return _direct_rejection(exc, metrics, parsed, finish_reason)
    template = False
    if batch_review:
        from .incident_batch_synthesis import TEMPLATE_PROTOCOLS

        template = batch_review.get("synthesis_protocol") in TEMPLATE_PROTOCOLS
        if template:
            selected["arrays"] = (*selected["arrays"], ("member_texts",))
    if stage == "I" and severity_opinion.enabled(prepared):
        selected["fields"] = (*selected["fields"], ("severity_opinion",))
    if stage == "I" and business_verdict.enabled(prepared):
        selected["fields"] = (*selected["fields"], (business_verdict.FIELD,))
    scanned = read_units(content, **selected)
    retained, analysis, quality = [], {}, new_review()
    invalid, missing = copy.deepcopy(scanned["invalid_units"]), copy.deepcopy(scanned["missing_units"])
    expanded = {}
    if template:
        try:
            expanded = template_members(scanned["units"], batch_review)
        except StoreError as exc:
            invalid.append({"path": "$.members", "reason_code": exc.code})
    sources = prepared["source_map"]
    attck_mappings, attck_validation = None, None
    if stage == "A":
        attck_mappings, attck_validation = alert_attck.receive(scanned, sources)
        invalid = [unit for unit in invalid if not alert_attck.mapping_path(unit["path"])]
        missing = [unit for unit in missing if not alert_attck.mapping_path(unit["path"])]
    member_counts = Counter(u["value"].get("alert_ref") for u in scanned["units"]
        if key_of(u["path"]) == "members" and isinstance(u["value"], dict)
        and isinstance(u["value"].get("alert_ref"), str))
    projected = {key: [] for key in I_ARRAYS}
    array_indices = {}
    limits = {"recommendations": 5, "findings": 8, "open_questions": 10}
    counts = Counter()
    ineligible = set()
    for unit in scanned["units"]:
        path, raw = unit["path"], unit["value"]
        key, before = key_of(path), len(quality["issues"])
        if key == "knowledge_ids" and prepared.get("knowledge_map"):
            if (not isinstance(raw, list)
                    or any(not isinstance(alias, str) or alias not in prepared["knowledge_map"] for alias in raw)
                    or len(raw) != len(set(raw))):
                invalid.append({"path": path, "reason_code": "knowledge_reference_invalid"})
            continue
        if stage == "A" and key == alert_attck.FIELD:
            continue
        if template and key in {"members", "member_texts"} and not expanded:
            continue
        try:
            # Validate the expanded view while signing original values and original spans.
            checked = unit
            if path in referenced:
                raw = referenced[path]
                checked = {**unit, "value": raw}
            if direct and key == "members":
                declared, resolved = _direct_unit(unit, direct.bindings[path], prepared, quality, by_alias)
                retained.append(_record(unit, content, original_artifact_id, original_content_path,
                                        declared, resolved, quality["issues"][before:]))
                continue
            if key == business_verdict.FIELD:
                record = business_verdict.receive_unit(unit, content, original_artifact_id, original_content_path)
                retained.append(record)
                analysis[key] = record["value"]
                continue
            if key == "severity_opinion":
                value, record, review = severity_opinion.receive_unit(
                    checked, content, prepared, original_artifact_id, original_content_path)
                if path in referenced:
                    record["value"] = unit["value"]
                reason = severity_opinion.raise_rejection(record, sources=sources, chosen=value["source_refs"])
                if reason:
                    ineligible.add(path)
                    issue(review, reason, path, action="exclude_dependent_claim")
                    record["quality_issues"] = review["issues"]
                else:
                    analysis[key] = value
                retained.append(record)
                for field in ("issues", "references", "processing"):
                    quality[field].extend(review[field])
                continue
            counts[key] += unit["kind"] != "empty_array"
            if key in limits and counts[key] > limits[key]:
                raise StoreError("section_item_limit_exceeded", 422)
            if key == "members" and isinstance(raw, dict) and member_counts.get(raw.get("alert_ref"), 0) > 1:
                raise StoreError("duplicate_members_definition", 422)
            # The text table is checked together with its member bindings above.
            # Sign the actual response rows, but project only expanded members.
            if path in expanded:
                checked = {**unit, "value": expanded[path]}
            value = None if key == "member_texts" else checked_value(stage, checked, prepared)
            owned = ([value["alert_id"]] if key == "members" else value.get("alert_ids")) if isinstance(value, dict) else None
            ids = (value.get("source_ids", []) if isinstance(value, dict) else
                   value if key in {"evidence_ids", "diagnosis.source_ids"} else None)
            resolved = references(ids, sources, quality, path, owned,
                required=not (key == "members" and value["state"] == "not_reviewed")) if ids is not None else []
            checks = Checks(citation_review=quality)
            if key == "members" and value:
                coverage = next(m for m in prepared["data"]["members"] if m["alert_id"] == value["alert_id"])
                if value["state"] != "not_reviewed" and (not coverage.get("included") or not ids):
                    checks.add("incident_member_not_read", path, "coverage")
                if value["state"] == "not_reviewed" and ids:
                    checks.add("incident_unread_member_has_sources", path, "coverage")
            texts = []
            if isinstance(value, str) and key in {"rationale", "diagnosis.summary", "diagnosis.conclusion"}:
                texts = [(path, value)]
            elif key == "diagnosis.limitations":
                texts = [(f"{path}[{i}]", text) for i, text in enumerate(value)]
            elif isinstance(value, dict):
                texts = [(path + "." + name, value[name]) for name in ("reason", "assessment", "statement", "text") if name in value]
                texts += [(f"{path}.{name}[{i}]", text) for name in ("limitations", "evidence_requirements")
                          for i, text in enumerate(value.get(name, []))]
            for at, text in texts:
                checks.prose(text, at, ids or [], sources, prepared["data"], "alert_answer" if stage == "A" else "incident_answer", owned=owned)
            declared = ({"alert_refs": [raw["alert_ref"]]} if "alert_ref" in raw else
                        {"alert_refs": raw["alert_refs"]} if "alert_refs" in raw else None) if isinstance(raw, dict) else None
            retained.append(_record(unit, content, original_artifact_id, original_content_path,
                                    declared, resolved, quality["issues"][before:]))
            if key == "member_texts":
                continue
            checks.finish()
            if ids is not None:
                direct_claim = (key == "members" and value["state"] == "summarized"
                                or key == "findings" and value["state"] == "inferred")
                optional = key == "open_questions" or (key == "members" and value["state"] == "not_reviewed")
                validate_claim(ids, sources, owned, required=not optional)
                if direct_claim:
                    # Batch counterevidence is independently bound. Never let
                    # counterevidence stand in for missing positive support.
                    support = raw["source_ids"] if key == "findings" and batch_review else ids
                    validate_claim(support, sources, owned, direct=True)
            if key.startswith("diagnosis."):
                analysis.setdefault("diagnosis", {})[key.split(".")[1]] = value
            elif key in A_FIELDS:
                analysis[key] = value
            elif unit["kind"] == "empty_array":
                analysis.setdefault(key, [])
            else:
                index = int(path.rsplit("[", 1)[1][:-1])
                array_indices.setdefault(key, []).append(index)
                analysis.setdefault(key, []).append(value)
                if stage == "I":
                    projected[key].append(project_incident(key, value, index, [r["ref"] for r in resolved]))
        except (StoreError, ValidationError, KeyError, TypeError, StopIteration) as exc:
            invalid.append({"path": path, "reason_code": exc.code if isinstance(exc, StoreError) else "unit_shape_or_identity_invalid"})
    result = None
    if direct:
        order = batch_review["selected_aliases"]
        analysis["members"] = [by_alias[a][0] for a in order if a in by_alias]
        projected["members"] = [by_alias[a][1] for a in order if a in by_alias]
    members = analysis.get("members", []) if stage == "I" else None
    if stage == "I":
        expected = set(prepared["member_aliases"])
        if {m["alert_id"] for m in members} != expected:
            missing.append({"path": "$.members", "reason_code": "members_coverage_incomplete"})
        reviewed = {m["alert_id"] for m in members if m["state"] != "not_reviewed"}
        unread = {m["alert_id"] for m in members if m["state"] == "not_reviewed"}
        for i in reversed(range(len(analysis.get("findings", [])))):
            finding = analysis["findings"][i]
            if finding["state"] == "inferred" and unread.intersection(finding["alert_ids"]):
                path = f"$.findings[{array_indices['findings'][i]}]"
                invalid.append({"path": path, "reason_code": "incident_finding_unreviewed_scope"})
                analysis["findings"].pop(i)
                projected["findings"].pop(i)
        diagnosis = analysis.get("diagnosis", {})
        if set(diagnosis) == set(I_FIELDS):
            pending = (analysis.get(business_verdict.FIELD) in {None, "needs_review"}
                       and diagnosis["limitations"] and analysis.get("open_questions")
                       and all(m["state"] != "summarized" for m in members))
            reason = claim_error(diagnosis["source_ids"], sources, direct=not pending)
            if not reason and not pending and {m["alert_id"] for m in members} == expected:
                used = {a for sid in diagnosis["source_ids"] for a in claim_members(sources[sid])}
                if not reviewed or not used <= reviewed:
                    reason = "incident_diagnosis_unreviewed_scope"
            if reason:
                invalid.append({"path": "$.diagnosis.source_ids", "reason_code": reason})
                issue(quality, reason, "$.diagnosis.source_ids", action="exclude_dependent_claim")
                analysis.pop("diagnosis", None)
                diagnosis = {}
        if set(diagnosis) == set(I_FIELDS) and {m["alert_id"] for m in members} == expected:
            refs = references(diagnosis["source_ids"], sources, quality, "$.diagnosis.source_ids")
            limits_out = [*diagnosis["limitations"], "incident_diagnosis_not_case_investigation", "structure_scope_sources_checked_not_truth_proven"]
            if prepared["data"]["omissions"]:
                limits_out.append("model_view_has_omitted_fields")
            limits_out += [f"triage_not_used:{m['alert_id']}:{m['triage_freshness']}" for m in prepared["data"]["members"]
                          if not m.get("triage_eligible", m.get("triage_usable"))]
            result = IncidentOutput(summary=diagnosis["summary"], conclusion=diagnosis["conclusion"],
                business_verdict=analysis.get(business_verdict.FIELD),
                findings=projected["members"] + projected["findings"], source_refs=[r["ref"] for r in refs],
                open_questions=projected["open_questions"], limitations=limits_out)
    elif set(A_FIELDS) <= set(analysis):
        try:
            result = alert.parse(json.dumps({**analysis, "recommendations": analysis.get("recommendations", [])}, ensure_ascii=False),
                                 prepared, citation_review=quality)
            result = result.model_copy(update={"attck_mappings": attck_mappings,
                "recommendations": [r.model_copy(update={"id": f"R{index + 1}"})
                    for r, index in zip(result.recommendations, array_indices.get("recommendations", []))]})
        except StoreError as exc:
            invalid.append({"path": "$", "reason_code": exc.code})
    excluded = {unit["path"] for unit in invalid}
    if result is None:
        if stage == "A":
            excluded.update("$." + name for name in A_FIELDS)
        elif any(path.startswith("$.diagnosis.") for path in excluded):
            excluded.update("$.diagnosis." + name for name in I_FIELDS)
            analysis.pop("diagnosis", None)
        if stage == "A" and invalid:
            for name in A_FIELDS:
                analysis.pop(name, None)
        elif stage == "I" and analysis.get(business_verdict.FIELD) not in {None, "needs_review"}:
            excluded.add(business_verdict.PATH)
            analysis.pop(business_verdict.FIELD, None)
    if stage == "I" and batch_review:
        retained = [u for u in retained if u["path"] not in excluded]
    complete = not invalid and not any(g["path"] != "$" for g in missing)
    delivery = "complete" if complete and result else "partial" if retained else "none"
    if result is not None and delivery != "complete":
        result = result.model_copy(update={"limitations": [*result.limitations, "stage_output_incomplete_see_stage_delivery"]})
    quality["state"] = "issues_recorded" if quality["issues"] else "checked"
    parse = {"state": scanned["parse_state"], "truncated": scanned["truncated"] or finish_reason == "length",
             "reasons": [*scanned["reasons"], *(["provider_length"] if finish_reason == "length" else [])]}
    return {"analysis": analysis, "result": result, "validated_members": members, "retained_units": retained,
        **({"member_scopes": direct, "scope_metrics": metrics} if direct else {}),
        "missing_units": missing, "invalid_units": invalid, "quality": quality, "parse": parse,
        **({"attck_validation": attck_validation} if stage == "A" else {}),
        "delivery": {"state": delivery, "reasons": [] if delivery == "complete" else ["required_units_missing_or_invalid"]},
        "use": {"material_paths": [u["path"] for u in retained if u["kind"] != "member_texts"
                                     and u["path"] not in excluded | ineligible], "dispatch_paths": [],
            "conclusion_available": result is not None, "adoption_eligible": False, "comparison_eligible": False,
            "reasons": ["case_adoption_and_comparison_not_applicable", *([] if result else ["core_conclusion_or_scope_unavailable"])]}}
