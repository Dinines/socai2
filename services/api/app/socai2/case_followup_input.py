"""Frozen business sources and explicit prior dependencies for Deep/C6."""

import copy
import re
from collections import Counter

from . import case_activity_projection, case_context_input
from . import case_followup_selection as selection
from . import knowledge_lifecycle as lifecycle
from . import knowledge_model_input as knowledge
from .baseline_context import reference, statement_support_binding
from .baseline_delivery_contract import comparable_source_ids
from .baseline_evidence import SCHEMA as EVIDENCE_SCHEMA
from .baseline_evidence import citation_roles
from .baseline_evidence_tools import binding_subject, confirmed_binding_unavailable
from .baseline_final_evidence import query_candidates
from .baseline_model_view import blocked, blocked_message, draft_limit
from .baseline_store import StoreError, digest, encoded
from .case_c3_input_selection import (
    OUTSIDE_INCIDENT,
    UNMAPPED_REASON,
    incident_dependencies,
    incident_reference,
    outside_incident,
    within,
)
from .case_c3_input_selection import describe as business_provenance
from .case_c3_input_selection import semantic as material_semantic
from .case_input_hierarchy import project, render, render_tools, shared_fields
from .case_input_text import field_hint, incident_heading, project_context, select
from .case_model_boundary import (
    background_entries,
    instruction_clause,
    selected_profile,
    validate_boundary,
)
from .case_program_output import enabled, observation_literals
from .case_source_scope import describe, frozen_query_scope
from .case_source_scope import metadata as query_metadata
from .knowledge_config import business_question_scopes
from .knowledge_content import project_content, project_entry
from .material_model_boundary import MATERIAL_BACKEND_REASON
from .model_input_view import source_prefix
from .program_facts import query_result_text

SCHEMA = "socai2.case-followup-input.v1"
REFERENCES = {"evidence_ids", "source_ids", "support_ids", "counter_ids"}
C3_KNOWLEDGE_CAPACITY = {"knowledge_optional_budget", "knowledge_input_capacity"}
FINAL_STATEMENT_GUIDE = (
    "逐题和总判断先核对是否有待核点。有任一句待核，父问题选 unresolved，父结论选 uncertain，"
    "保留同项中已经证实的 supported 句。answered、not_applicable 和 supported 父项下只能写有依据的 supported 句。"
    "每个 statements 元素的 text 只写一句，不换行。句末还有说明或待核事项时另起一个元素，分别填写状态、支持与反向引用。"
    "提交前逐题检查，事实和待核点拆成两个元素，不把多个完整句子放进同一个 text。"
    "逐句检查 supported 的 support_ids，至少引用一条直接支持该句的本轮原始观察。"
    "只有历史判断、知识、其他句子的引用或反证时，保留待核状态并写明缺口。"
    "影响范围只列有依据的成员，impact.support_ids 须覆盖 impact.alert_ids 的每一项，"
    "无法证明的影响写入限制，不扩大已确认范围。"
)


def final_statement_guide(boundary):
    if not statement_support_binding(boundary):
        return FINAL_STATEMENT_GUIDE
    return (FINAL_STATEMENT_GUIDE
            + "每个 supported 句的 support_ids 必须包含本句的有效支持。反向依据和其他句不能代替。"
              "只有来源标签时写 unresolved，并说明还缺什么依据。")


def deferred_knowledge(context, base, artifacts, profile, omissions):
    """Reopen only the exact C2 fields that C3 set aside for capacity."""
    prior = base["omissions"]
    expected = {encoded(o["ref"]): o for o in prior
                if o.get("knowledge_identity") and o["reason"] in C3_KNOWLEDGE_CAPACITY}
    if not expected:
        return []
    duplicates = {encoded(o["ref"]): o for o in prior if o.get("reason") == "duplicate_knowledge_version"
                  and encoded(o["canonical_ref"]) in expected}
    expected.update(duplicates)
    found = {}
    for identity in dict.fromkeys(o["ref"]["id"] for o in expected.values()):
        artifact = artifacts.get(identity, {})
        body = artifact.get("content_json") or {}
        if (artifact.get("kind") != "tool_response" or body.get("tool_name") != "knowledge"
                or body.get("state") != "completed" or digest(body) != artifact.get("sha256")):
            continue
        for entry in background_entries(context, identity, body, profile.business["render"]):
            key = encoded(entry["ref"])
            if (lifecycle.row_key(entry["ref"]) not in base.get("knowledge_issues",{})
                    and key in expected and entry.get("knowledge", {}).get("identity") == expected[key]["knowledge_identity"]
                    and not blocked(entry["original_value"])):
                found[key] = entry
    unavailable = {expected[key]["knowledge_identity"] for key in expected.keys() - found.keys()}
    for item in expected.values():
        if item["knowledge_identity"] in unavailable:
            omissions.append({**item, "reason": "frozen_knowledge_candidate_unavailable"})
    # Canonical fields precede their duplicate retrieval paths, in the same order as C3's ledger.
    rows, _ = knowledge.coalesce([found[key] for key, item in expected.items()
                                  if item["knowledge_identity"] not in unavailable])
    for row in rows:
        row["value"] = project_entry(row["value"], row["ref"]["role"], profile.config, omissions, row["ref"])
    return rows


def scope_metadata(row):
    keys = ("original_scope", "analyzed_alert_ids", "context_kind", "context_identity", "context_label")
    return {**query_metadata(row), **{key: copy.deepcopy(row[key]) for key in keys if key in row}}


def execution_receipt(payload):
    """Project recorded execution fields without upgrading them to observations."""
    if payload.get("type") == "query_projection":
        return {k: payload[k] for k in ("state", "question_id", "observed_rows_in_bounded_fetch", "truncated", "reason") if k in payload}
    if payload.get("type") == "materials":
        return {"members": {aid: {k: row[k] for k in
            ("state", "material_state", "material_id", "limitations", "omissions") if k in row}
            for aid, row in payload["members"].items()}}
    return None


def path_value(value, path):
    if not isinstance(path, str) or not path.startswith("$."):
        raise ValueError("unsupported_source_path")
    for key in path[2:].split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def identities(value, boundary):
    """Only use on known scope/analysis structures, never arbitrary raw data."""
    def member(aid):
        key = str(aid)
        if key not in boundary["member_aliases"]:
            boundary["member_aliases"][key] = "X" + str(1 + sum(v.startswith("X") for v in boundary["member_aliases"].values()))
        return boundary["member_aliases"][key]

    def obj(key):
        if key not in boundary["object_aliases"]:
            boundary["object_aliases"][key] = "H" + str(1 + sum(v.startswith("H") for v in boundary["object_aliases"].values()))
        return boundary["object_aliases"][key]

    if isinstance(value, list):
        return [identities(v, boundary) for v in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, child in value.items():
        if key in {"alert_ids", "related_alert_ids", "added_alert_ids", "removed_alert_ids", "shared_alert_ids"}:
            result[key] = [member(a) for a in child]
        elif key == "alert_id":
            result[key] = member(child)
        elif key == "object_keys":
            result[key] = [obj(a) for a in child]
        else:
            result[key] = identities(child, boundary)
    return result


class Sources:
    def __init__(self, context, base, artifacts, extra, records=None, field_selection=False, comparison_id=None,
                 incident_refs=()):
        self.artifacts, self.context = artifacts, context
        self.knowledge_issues = base.get("knowledge_issues",{})
        self.field_selection = field_selection
        self.comparison_id = comparison_id
        self.rows, self.by_ref, self.dependencies, self.omissions = [], {}, [], copy.deepcopy(base["omissions"])
        self.prefix = source_prefix([context.model_dump(mode="json"), base, artifacts, extra])
        self.boundary = copy.deepcopy(base["case_boundary"])
        # C3 source IDs belong to its own view. C6 rebuilds coverage below;
        # Deep has no program-owned coverage answer.
        self.boundary.pop("coverage_facts", None)
        self.boundary.pop("human_replies", None)
        self.boundary.pop("predecessor_reference", None)
        self.base_ids = {}
        self.query_numbers = {}
        records = base["input_ledger"]["records"] if records is None else records
        self.base_records = {encoded(r["ref"]): r for r in records}
        self.incident_refs = incident_refs
        self.deferred_incidents = {encoded(item["ref"]): item for item in base["omissions"]
                                   if item.get("reason") == OUTSIDE_INCIDENT}
        members = set(context.alerts)
        self.outside_incidents = self.deferred_incidents.keys() | {
            encoded(r["ref"]) for r in base["input_ledger"]["records"] if outside_incident(r, members)}
        for row in records:
            for origin in row.get("knowledge", {}).get("origins", []):
                self.base_records[encoded(origin["ref"])] = row

    def query_record_key(self, ref):
        number = self.query_numbers.setdefault(str(ref["id"]), len(self.query_numbers) + 1)
        return f"Q{number}R{ref['source_path'].split('.')[2]}"

    def excluded_material_dependency(self, ref, source):
        """A frozen artifact cannot expose an excluded field or its unfiltered parent."""
        path = ref.get("source_path") or "$"
        policy = selected_profile(self.context).config["c3_input_selection"]
        reason = UNMAPPED_REASON if any(within(path, root) for root in policy.get("material_unmapped_paths", [])) else None
        for item in self.omissions:
            if item.get("reason") not in {UNMAPPED_REASON, MATERIAL_BACKEND_REASON}:
                continue
            # An unavailable derived parent need not make its visible siblings
            # unavailable. Only actual material omissions establish this boundary.
            original = item.get("ref", {})
            if "material_id" not in item and original.get("type") != "alert_material":
                continue
            identity = item.get("material_id", original.get("id"))
            omitted = item.get("path", original.get("source_path"))
            if str(identity) == str(ref["id"]) and omitted and (within(path, omitted) or within(omitted, path)):
                reason = item["reason"]
                break
        if reason:
            self.omissions.append({"ref": copy.deepcopy(source), "reason": reason,
                                   "original_reference": copy.deepcopy(ref)})
        return bool(reason)

    def add(self, ref, value, owners, block, *, original=None, **extra):
        ref, owners = copy.deepcopy(ref), list(map(str, owners))
        config = selected_profile(self.context).config
        value = project_context(ref, value, config, self.omissions)
        identity = ref["id"] if ref["type"] == "result" else (
            extra.get("context_identity") if extra.get("context_kind") == "prior_result" else None)
        if self.comparison_id and str(identity) == str(self.comparison_id):
            prior = self.context.prior_results.get(str(self.comparison_id), {})
            details = case_context_input.comparison_basis(prior, config, self.omissions, ref)
            if details:
                value = {**value, "comparison_basis": identities(details, self.boundary)}
        if extra.get("context_kind") and "original_scope" in extra:
            value = copy.deepcopy(value)
            value[case_context_input.scope_key(extra)] = identities(extra["original_scope"], self.boundary)
        if value == {} and ref.get("source_path") in config["context_projection"]:
            return None
        if blocked(value if original is None else original):
            self.omissions.append({"ref": ref, "reason": "input_guard", "value_sha256": digest(value)})
            return None
        if extra.get("knowledge", {}).get("part") == "card":
            value = project_content(value, config, self.omissions, ref)
        artifact = self.artifacts.get(str(ref["id"]), {})
        if (self.field_selection and (block == "query" or artifact.get("schema_version") == EVIDENCE_SCHEMA)
                and isinstance(value, dict) and {"name", "value"} <= set(value)):
            value = project(value, "query_field", config["followup_input_selection"], self.omissions, ref)
        if self.field_selection and block == "graph":
            value = project(value, "graph", config["followup_input_selection"], self.omissions, ref)
        key = encoded(ref)
        if key in self.by_ref:
            row = self.by_ref[key]
            if row["alert_ids"] != owners or digest(row["value"]) != digest(value):
                raise StoreError("followup_source_projection_conflict", 422)
            return row["id"]
        sid = self.prefix + "S" + str(len(self.rows) + 1)
        row = {"id": sid, "ref": ref, "alert_ids": owners, "value": copy.deepcopy(value),
               "block": block, **extra}
        if extra.get("record_alert_ids"):
            identities({"alert_ids": extra["record_alert_ids"]}, self.boundary)
        self.rows.append(row)
        self.by_ref[key] = row
        return sid

    def resolve(self, source):
        ref = source["ref"]
        if lifecycle.row_key(ref) in self.knowledge_issues:
            return None
        if incident_reference(ref) and (ref.get("external") is not None or ref.get("row_keys")):
            return None
        key = encoded(ref)
        if key in self.outside_incidents and key not in self.incident_refs:
            return None
        row = self.by_ref.get(key)
        if row:
            return row["id"]
        original = self.base_records.get(key)
        if original:
            if original.get("knowledge"):
                # A cited historical judgment needs its whole card and conditions;
                # restore roles separately, all from this Run's frozen rows.
                for item in self.base_records.values():
                    if item.get("knowledge", {}).get("identity") == original["knowledge"]["identity"]:
                        self.add(item["ref"], item["value"], item["alert_ids"], "dependency",
                                 original=item.get("original_value"), **scope_metadata(item))
                return self.by_ref[encoded(original["ref"])]["id"]
            return self.add(ref, original["value"], original["alert_ids"], "dependency",
                            original=original.get("original_value"), **scope_metadata(original))
        # Exact references to frozen C4 projections remain valid dependencies.
        # Do not fetch latest data or material hidden by the business guard.
        artifact = self.artifacts.get(str(ref["id"]))
        if not artifact or ref["type"] != "artifact":
            return None
        payload, path = artifact["content_json"], ref["source_path"]
        if artifact.get("schema_version") == "socai2.baseline-context.v1":
            if payload.get("citation_roles", {}).get(path) != ref["role"]:
                return None
            if key in self.deferred_incidents:
                item = self.deferred_incidents[key]
                if str(payload.get("case_id")) != str(self.context.case_id):
                    return None
                try:
                    value = path_value(payload, path)
                except (IndexError, KeyError, TypeError, ValueError):
                    return None
                if digest(value) != item["value_sha256"] or blocked(value):
                    return None
                cfg, kind = selected_profile(self.context).config, item["block"]
                projected = select(value, cfg["rules"][kind], self.omissions, path)
                projected = project(projected, kind, cfg["c3_input_selection"], self.omissions, ref)
                projected = project(projected, kind, cfg, self.omissions, ref)
                return self.add(ref, projected, [], "dependency", original=value, original_scope=item["original_scope"])
            if path and path.startswith("$.incidents."):
                if ".analysis_material.units." in path or ".diagnosis." in path:
                    # Only the rebound ledger or a verified outside dependency can admit this unit.
                    return None
                if path.endswith(".diagnosis"):
                    from .model_input_view import source_members
                    owners = source_members(self.context, ref, {})
                    if not owners:
                        return None
                    source = {**source, "alert_ids": owners}
            value = path_value(payload, path)
            query_identity = frozen_query_scope(payload, path, self.context.alerts)
            if query_identity is not None:
                return self.add(ref, value, query_identity["alert_ids"], "dependency",
                                **scope_metadata(query_identity))
            cfg = selected_profile(self.context).config
            parent = next((rule for rule in cfg["followup"]["parent_dependencies"] if path.endswith(rule["suffix"])), None)
            if parent:
                children = [r for r in self.base_records.values() if (
                    parent["source_kind"] == "context_children" and r["ref"]["id"] == ref["id"]
                    and (r["ref"]["source_path"] or "").startswith(path + ".")) or (
                    parent["source_kind"] == "material_fields" and r["ref"]["type"] == "alert_material"
                    and r["ref"]["id"] == value["id"])]
                ids = [self.resolve({"ref": r["ref"], "alert_ids": r["alert_ids"]}) for r in children]
                if not any(ids):
                    return None
                projected = {"description": parent["label"], "source_ids": [s for s in ids if s],
                             **{k: value[k] for k in parent["keep"] if k in value}}
                if None in ids:
                    projected["unavailable_prior_reference_count"] = ids.count(None)
                return self.add(ref, projected, source["alert_ids"], "dependency", original=value)
            # Compatibility with valid earlier parent-level A/I references.
            # Use the same configured backend-field selection as the base view.
            parts = path.split(".")
            if len(parts) > 4 and parts[:2] == ["$", "alerts"] and parts[3] == "material":
                member = payload.get("alerts", {}).get(parts[2], {}).get("material") or {}
                if member.get("id") and self.excluded_material_dependency(
                        reference("alert_material", member["id"], ref["role"], "$." + ".".join(parts[4:])), ref):
                    return None
            kind = "triage" if path.endswith(".triage") else "incident" if path.endswith(".diagnosis") else None
            projected = select(value, cfg["rules"][kind], self.omissions, path) if kind else value
            return self.add(ref, projected, source["alert_ids"], "dependency", original=value)
        if artifact.get("schema_version") != EVIDENCE_SCHEMA:
            return None
        if path is None and ref["role"] == "execution_receipt":
            value = execution_receipt(payload)
            if value is not None:
                owners = payload["alert_ids"] if payload["type"] == "query_projection" else sorted(payload["members"])
                return self.add(ref, value, owners, "query_receipt")
        if citation_roles(payload).get(path) != ref["role"]:
            return None
        value = path_value(payload, path)
        if payload.get("type") == "materials":
            owners = [path.split(".")[2]]
            basis = "frozen_material"
            member = payload["members"][owners[0]]
            raw_ref = reference("alert_material", member["material_id"], ref["role"], value["source_path"])
            if self.excluded_material_dependency(raw_ref, ref):
                return None
            raw = self.base_records.get(encoded(raw_ref))
            # Only exact, unchanged scalars share a source number. Mapped enums,
            # conflicts and other derived values retain their own provenance.
            if (value.get("transform") == "identity" and not value.get("conflict") and raw
                    and raw["alert_ids"] == owners and digest(raw.get("original_value")) == digest(value["value"])
                    and digest(raw["value"]) == digest(value["value"]) and not blocked(value)):
                return self.resolve({"ref": raw_ref, "alert_ids": owners})
        elif payload.get("type") == "query_projection":
            owners, basis = payload["alert_ids"], "query_binding_only"
            record_key = self.query_record_key(ref)
            return self.add(ref, {"record_key": record_key, **value}, owners, "dependency",
                            membership_basis=basis, record_key=record_key)
        else:
            return None
        return self.add(ref, value, owners, "dependency", membership_basis=basis)

    def rebind(self, value, mapping, owner):
        missing = []

        def walk(item, path):
            if isinstance(item, list):
                return [walk(v, [*path, i]) for i, v in enumerate(item)]
            if not isinstance(item, dict):
                return item  # free text and historical inline IDs are immutable
            result = {}
            for key, child in item.items():
                if key in REFERENCES:
                    current = []
                    missing_before = len(missing)
                    for old in child:
                        source = mapping.get(old)
                        sid = self.resolve(source) if source else None
                        receipt = {"owner": owner, "path": [*path, key], "old_id": old,
                                   "original_source": source, "visible_id": sid}
                        self.dependencies.append(receipt)
                        if sid:
                            if sid not in current:
                                current.append(sid)
                        else:
                            missing.append(receipt)
                    result[key] = current
                    if path[:1] == ["statements"] and len(missing) > missing_before:
                        count_key = "unavailable_support_count" if key == "support_ids" else "unavailable_counter_count"
                        result[count_key] = len(missing) - missing_before
                else:
                    result[key] = walk(child, [*path, key])
            return result

        result = walk(value, [])
        if missing and "statements" not in result:
            result["unavailable_prior_reference_count"] = len(missing)
            result["reference_limitation"] = "部分旧依据当前不可见，不能仅沿用原判断。"
        return identities(result, self.boundary)

    def rebind_base(self, base):
        """Rebind projected A/I references, including dependencies restored late."""
        def current(sid):
            if not self.base_ids.get(sid) and sid in base["source_map"]:
                self.base_ids[sid] = self.resolve(base["source_map"][sid])
            return self.base_ids.get(sid)

        # resolve() may append a previously filtered record. Visit appended
        # records too; never recurse through free text or arbitrary raw fields.
        for row in self.rows:
            original = self.base_records.get(encoded(row["ref"]))
            if not original:
                continue
            value = row["value"]
            if original.get("context_kind") == "human_feedback":
                for key, refs in case_context_input.human_refs(value):
                    resolved = [current(s) for s in refs]
                    value[key] = [s for s in resolved if s]
                    if None in resolved:
                        value["unavailable_prior_reference_count"] = value.get("unavailable_prior_reference_count", 0) + resolved.count(None)
            if original["block"] in {"finding", "question"}:
                for key, refs in value.get("visible_prior_references", {}).items():
                    resolved = [current(s) for s in refs]
                    value["visible_prior_references"][key] = [s for s in resolved if s]
                    if None in resolved:
                        counts = value.setdefault("unavailable_prior_reference_counts", {})
                        counts[key] = counts.get(key, 0) + resolved.count(None)
            if original["block"] == "triage":
                if "source_refs" in value:
                    resolved = [current(s) for s in value["source_refs"]]
                    value["source_refs"] = [s for s in resolved if s]
                    if None in resolved:
                        value["unavailable_prior_reference_count"] = value.get("unavailable_prior_reference_count", 0) + resolved.count(None)
                for rec in value.get("recommendations", []):
                    if "source_refs" in rec:
                        resolved = [current(s) for s in rec["source_refs"]]
                        rec["source_refs"] = [s for s in resolved if s]
                        if None in resolved:
                            rec["unavailable_prior_reference_count"] = rec.get("unavailable_prior_reference_count", 0) + resolved.count(None)
            if original["block"] == "incident" and original.get("prior_reference_resolution"):
                prior = original["prior_reference_resolution"]
                resolved = [current(s) for s in prior["visible"]]
                row["prior_reference_resolution"] = {"visible": [s for s in resolved if s],
                    "unavailable_count": len(prior["not_visible"]) + resolved.count(None)}

    def add_background_receipts(self, receipts):
        """Keep an explicitly cited C2 receipt or the receipt of a visible C2 result."""
        visible_results = {
            row["ref"]["id"] for row in self.rows
            if row["ref"]["type"] == "artifact"
            and self.base_records.get(encoded(row["ref"]), {}).get("block") == "background_query"
            and re.match(r"^\$\.rows\.[0-9]+(?:\.|$)", row["ref"].get("source_path") or "")
        }
        for row in receipts:
            ref = row["ref"]
            restored = self.by_ref.get(encoded(ref))
            if restored is not None:
                # A retained judgment has already restored this exact receipt.
                restored["business_block"] = row["block"]
            elif ref["id"] in visible_results:
                self.add(ref, row["value"], row["alert_ids"], "base", original=row.get("original_value"),
                         business_block=row["block"], **scope_metadata(row))
            else:
                self.omissions.append({"ref": ref, "reason": "background_receipt_not_used_by_question"})


def query_records(registry, material, projections, *, final, excluded_fields=(), required_refs=()):
    facts = []
    required_refs = {encoded(ref) for ref in required_refs}
    for row in projections:
        registry.query_numbers.setdefault(str(row["id"]), len(registry.query_numbers) + 1)
        payload = row["content_json"]
        binding = material["catalog"]["bindings"][payload["binding_id"]]
        facts.append({"artifact_id": str(row["id"]), "state": payload["state"], "reason": payload["reason"],
            "tool_name": binding["tool_name"], **binding_subject(binding), "question_id": payload["question_id"],
            "related_alert_ids": payload["alert_ids"], "window_start": binding["scope"]["window_start"],
            "window_end": binding["scope"]["window_end"],
            "observed_rows_in_bounded_fetch": payload["observed_rows_in_bounded_fetch"],
            "truncated": payload["truncated"], "limitations": payload["limitations"]})
    candidates, missing = query_candidates(facts, projections)
    required_missing = bool(missing) if final else False
    for item in candidates:
        source = item["source"]
        value = item["entry"]["value"]
        if (value["name"] in excluded_fields and not item.get("required")
                and encoded(source["ref"]) not in required_refs):
            registry.omissions.append({"ref": source["ref"], "reason": "query_identity_kept_in_backend",
                                       "value_sha256": digest(value)})
            continue
        record_key = registry.query_record_key(source["ref"])
        sid = registry.add(source["ref"], {**value, "record_key": record_key}, source["alert_ids"], "query",
                           membership_basis="query_binding_only", record_key=record_key)
        required_missing |= bool(final and item.get("required") and sid is None)
    for row in facts:
        payload = next(p["content_json"] for p in projections if str(p["id"]) == row["artifact_id"])
        row["receipt_source_id"] = registry.add(reference("artifact", row["artifact_id"], "execution_receipt"),
            execution_receipt(payload), row["related_alert_ids"], "query_receipt")
        row["visible_fields"] = sum(r["block"] == "query" and r["ref"]["id"] == row["artifact_id"] for r in registry.rows)
        if row["visible_fields"] < row["projected_fields"]:
            row["limitations"] = [*row["limitations"], "部分查询返回字段未进入模型输入，不能视作已读全部返回内容。"]
        else:
            row["view_state"] = "all_projected_fields"
    registry.omissions.extend(missing)
    return facts, required_missing


def followup_instructions(stage, boundary, cfg):
    policy = cfg["followup"]
    routing_instruction = boundary.get("followup_routing", {}).get(stage, "")
    from .business_verdict import CASE_RULE
    from .severity_opinion import PROMPT as RISK_PROMPT
    common = instruction_clause(policy["common"], stage, boundary)
    return (policy[stage] + "\n" + common + "\n" + routing_instruction
                + ("\n" + RISK_PROMPT if stage == "C6" else "")
                + ("\n" + CASE_RULE if stage == "C6" else "")
                + ("\n" + cfg["program_output"]["instruction"] if stage == "C6" else "")
                + ("\n" + final_statement_guide(boundary) if stage == "C6" and boundary.get("final_answer_format") == "statements_v1" else "")
                + ("\n" + cfg["citation_instruction"] if stage == "C6" else ""))


def build(stage, context, base, artifacts, *, previous=None, prior_id=None, question_id=None,
          material=None, projections=(), reused_projections=(), options=(), binding_map=None, extra=None,
          lead=(), graphs=(), returned_projection_id=None, _excluded_knowledge=()):
    profile = selected_profile(context)
    cfg, policy = profile.config, profile.config["followup"]
    validate_boundary(context, base["case_boundary"], profile)
    from .case_citation_quality import accepted, query_field_labels, with_note
    if previous and previous.get("analysis") and not accepted(previous):
        raise StoreError("unaccepted_prior_analysis", 422)
    delivery = (previous or {}).get("basis", {}).get("stage_delivery") or {}
    partial = delivery.get("delivery", {}).get("state") in {"partial", "none"}
    task_selection = stage in cfg.get("followup_input_selection", {}).get("stages", [])
    question = next((q for q in context.questions if q.id == question_id), None) if stage == "Deep" else None
    if stage == "Deep" and question is None:
        raise StoreError("question_outside_frozen_scope", 422)
    selected_analysis, selection_omissions = None, []
    issues = base.get("knowledge_issues",{})
    previous = lifecycle.prior_units(previous,question,issues,selection_omissions)
    if issues:
        lead = [row for row in lead if not lifecycle.affected(row["original"],
            artifacts.get(str(row["source"]["ref"]["id"]),{}).get("content_json",{}).get("source_map",{}),
            issues)]
    base = selection.rebind_incidents(base, context)
    selected_records = base["input_ledger"]["records"]
    deep_answers = {}
    if stage == "C6":
        for aid, artifact in artifacts.items():
            payload = artifact.get("content_json") or {}
            if payload.get("type") == "deep_summary" and payload.get("answer"):
                unit = selection.deep_answer(payload, artifacts)
                if lifecycle.affected(unit[0],unit[1],issues):
                    selection_omissions.append({"reason":"knowledge_dependency_changed","owner":aid})
                    continue
                deep_answers[aid] = unit
    required = []
    declared = [ref.model_dump(mode="json") for q in ([question] if question else context.questions)
                for ref in q.evidence_refs]
    question_dependencies = list(declared)
    if task_selection:
        cfg = copy.deepcopy(cfg)
        cfg["presentation"]["labels"].update(cfg["c3_input_selection"]["labels"])
        cfg["presentation"]["labels"].update(cfg["followup_input_selection"]["labels"])
        if previous and previous.get("analysis"):
            selected_analysis = selection.prior(previous["analysis"], question, lead, prior_id, cfg,
                selection_omissions, program_owned=enabled(base["case_boundary"]))
            required.extend(selection.references(selected_analysis, previous["source_map"]))
            if question:
                # Other findings can share the same members without answering this question.
                own = {k: selected_analysis[k] for k in ("question", "followups") if k in selected_analysis}
                question_dependencies.extend(selection.references(own, previous["source_map"]))
    elif previous and previous.get("analysis"):
        analysis = previous["analysis"]
        if question:
            own = [q for q in analysis.get("questions", []) if q["id"] == question.id]
            own.extend(f for f in analysis.get("followups", []) if f["question_id"] == question.id)
            question_dependencies.extend(selection.references(own, previous["source_map"]))
        else:
            required.extend(selection.references(analysis, previous["source_map"]))
    if stage == "C6":
        for answer, sources, _ in deep_answers.values():
            required.extend(selection.references(answer, sources))
        for row in lead:
            plan = artifacts.get(str(row["source"]["ref"]["id"]), {}).get("content_json", {})
            required.extend(selection.references(row["original"], plan.get("source_map", {})))
    if task_selection:
        selected_records = selection.records(base, context, cfg, profile.business, required, selection_omissions)
    comparison = (extra or {}).get("comparison", {})
    deferred = deferred_knowledge(context, base, artifacts, profile, selection_omissions)
    members = set(context.alerts)
    incident_refs = incident_dependencies(selected_records, members,
        question_dependencies if question else [*declared, *required])
    reg = Sources(context, base, artifacts, [previous, extra, lead, graphs], records=[*selected_records, *deferred],
                  field_selection=task_selection, comparison_id=comparison.get("result_id")
                  if stage == "C6" and comparison.get("state") == "eligible" else None, incident_refs=incident_refs)
    for item in reg.omissions:
        if item.get("knowledge_identity") and item["reason"] in C3_KNOWLEDGE_CAPACITY:
            item["stage"] = "C3"
    reg.omissions.extend(selection_omissions)
    boundary, ledger = reg.boundary, base["input_ledger"]
    if question and policy.get("deep_answer_format"):
        boundary["deep_answer_format"] = policy["deep_answer_format"]
    if stage == "C6" and policy.get("final_answer_format"):
        boundary["final_answer_format"] = policy["final_answer_format"]
    required_missing = False
    prior_visible = None
    # Prior result comparisons may include members no longer in this Case.
    external = sorted({str(a) for row in lead for a in row["source"]["alert_ids"]} - set(boundary["member_aliases"]))
    for aid in external:
        boundary["member_aliases"][aid] = "X" + str(len([v for v in boundary["member_aliases"].values() if v.startswith("X")]) + 1)
    allowed = set(map(str, question.scope.alert_ids)) if question else set(context.alerts)
    deferred_objects = set()
    if question:
        options = [r for r in options if not r.get("alert_ids") or allowed.intersection(map(str, r["alert_ids"]))]
        offered = {r["binding_id"] for r in options}
        binding_map = {k: v for k, v in (binding_map or {}).items() if k in offered}
    if task_selection and question:
        projections = [row for row in projections if (row["content_json"]["question_id"] == question.id
                       or str(row["id"]) in reused_projections) and (not row["content_json"].get("alert_ids")
                       or allowed.intersection(map(str, row["content_json"]["alert_ids"])))]
        if returned_projection_id is not None:
            current = next((r["content_json"] for r in projections if str(r["id"]) == returned_projection_id), None)
            if current and current["state"] == "completed":
                deferred_objects = selection.other_question_objects(base, selected_records, context.questions,
                    question.id, current, required, cfg["followup_input_selection"].get("query_backend_fields", ()))
            elif current is None or not confirmed_binding_unavailable(current):
                raise StoreError("deep_returned_projection_unavailable", 422)
    background_receipts = []
    # Retain cross-member/common/unknown-scope and all human material. The
    # current frozen questions usually cover the whole Case; no pretend filter.
    for row in selected_records:
        if outside_incident(row, members) and encoded(row["ref"]) not in incident_refs:
            reg.omissions.append({"ref": row["ref"], "reason": "incident_analysis_not_linked_to_question"})
            continue
        if row.get("knowledge"):
            continue  # Restore prior dependencies first, then select optional knowledge.
        if row["id"] in deferred_objects:
            reg.omissions.append({"ref": row["ref"], "reason": "object_indexed_to_other_question"})
            continue
        if task_selection and question and row["block"] == "background_query" and row["ref"]["role"] == "execution_receipt":
            background_receipts.append(row)
            continue  # A retained source or returned business row determines whether its status belongs here.
        if (stage == "C6" and selected_analysis is not None
                and cfg["followup_input_selection"].get("defer_prior_context") and selection.deferred_context(row, cfg)):
            # Keep the guarded row in reg.base_records for exact dependencies
            # from C3, Deep, H and plans; do not offer the whole earlier layer.
            reg.omissions.append({"ref": row["ref"], "reason": "c6_prior_context_dependency_only"})
            continue
        owners = row["alert_ids"] or row.get("query_alert_ids", [])
        if owners and not allowed.intersection(owners) and (task_selection or row["ref"]["role"] != "human_statement"):
            reg.omissions.append({"ref": row["ref"], "reason": "outside_frozen_question_scope"})
            continue
        sid = reg.add(row["ref"], row["value"], row["alert_ids"], "base",
                      original=row.get("original_value"), business_block=row["block"], **scope_metadata(row))
        reg.base_ids[row["id"]] = sid
    queries, query_missing = query_records(reg, material, projections, final=stage == "C6",
        excluded_fields=cfg["followup_input_selection"].get("query_backend_fields", ()) if task_selection else (),
        required_refs=required) if projections else ([], False)
    if task_selection and question:
        for fact in queries:
            fact["question_relation"] = "direct" if fact["question_id"] == question.id else "explicit_reuse"
            if fact["artifact_id"] == returned_projection_id:
                fact["returned_this_iteration"] = True
                if fact["state"] in {"skipped", "failed"} and not fact["receipt_source_id"]:
                    query_missing = True
    material_source = None
    if stage == "C6" and enabled(boundary) and material is not None:
        material_artifact = next((aid for aid, row in artifacts.items() if row.get("content_json") == material), None)
        if material_artifact:
            material_source = reg.add(reference("artifact", material_artifact, "execution_receipt"),
                execution_receipt(material), sorted(material["members"]), "query_receipt")
    if previous and previous.get("analysis"):
        analysis = copy.deepcopy(selected_analysis if selected_analysis is not None else previous["analysis"])
        for followup in analysis.get("followups", []):
            for key in policy["prior_followup_omit"]:
                if key in followup:
                    reg.omissions.append({"reason": "prior_binding_is_not_current_tool_choice", "field": key,
                                          "value_sha256": digest(followup.pop(key))})
        if question and not task_selection:
            analysis = {"question": next(q for q in analysis["questions"] if q["id"] == question_id),
                        "followups": [f for f in analysis["followups"] if f["question_id"] == question_id]}
        value = with_note(reg.rebind(analysis, previous["source_map"], str(prior_id)), previous)
        if partial:
            value.update(completion_state="incomplete", missing_sections=delivery["missing_sections"])
        prior_visible = reg.add(reference("artifact", prior_id, "prior_analysis", "$.analysis"), value,
                                sorted(context.alerts), "C3", original=previous["analysis"])
    for row in lead:
        value = copy.deepcopy(row["entry"]["value"])
        original, context_meta = row["original"], {}
        is_plan = "execution_plan_index" in value
        if is_plan:
            plan = artifacts[str(row["source"]["ref"]["id"])]["content_json"]
            if not accepted(plan):
                raise StoreError("unaccepted_prior_plan", 422)
            plan_original = copy.deepcopy(row["original"])
            for key in policy["prior_followup_omit"]:
                plan_original.pop(key, None)
            value["followup"] = with_note(reg.rebind(plan_original, plan["source_map"], row["source"]["ref"]), plan)
        else:
            value = {k: v for k, v in value.items() if k not in policy["comparison_source_omit"]}
            ref = row["source"]["ref"]
            if ref["type"] == "result" and ref["id"] in context.prior_results:
                original = context.prior_results[ref["id"]]
                value = project_context(ref, original, cfg, reg.omissions)
                context_meta = case_context_input.metadata(ref, original, cfg)
            value = identities(value, boundary)
        if task_selection and is_plan:
            value = project(value, "plan", cfg["followup_input_selection"], reg.omissions, row["source"]["ref"])
        visible = reg.add(row["source"]["ref"], value, row["source"]["alert_ids"],
                          "plan" if is_plan else "comparison", original=original, **context_meta)
        required_missing |= bool(row.get("required") and visible is None)
    if stage == "C6":
        for aid, (answer, sources, receipt_id) in deep_answers.items():
            payload = artifacts[aid]["content_json"]
            q = next((q for q in context.questions if q.id == payload["question_id"]), None)
            if q is None:
                raise StoreError("question_outside_frozen_scope", 422)
            value = with_note(reg.rebind(answer, sources, aid), payload)
            reg.add(reference("artifact", aid, "prior_analysis", "$.answer"),
                    {"question_id": q.id, **value}, q.scope.alert_ids, "Deep", original=payload["answer"],
                    **({"deep_answer_receipt_id": receipt_id} if receipt_id else {}))
        for row in graphs:
            if (task_selection and row["entry"]["value"].get("relation") in
                    cfg["followup_input_selection"].get("graph_directory_relations", [])
                    and encoded(row["source"]["ref"]) not in {encoded(ref) for ref in required}):
                reg.omissions.append({"ref": row["source"]["ref"], "reason": "graph_object_directory_not_business_relation"})
                continue
            reg.add(row["source"]["ref"], row["entry"]["value"], row["source"]["alert_ids"], "graph", original=row["original"],
                    membership_basis=row["source"].get("membership_basis", "source_label"))
    question_incidents, missing_incidents = [], []
    if question:
        for ref in declared:
            if not incident_reference(ref):
                continue
            # The question names an exact registered source, never an arbitrary field of C1.
            key = encoded(ref)
            sid = (reg.resolve({"ref": ref, "alert_ids": []})
                   if key in reg.base_records or key in reg.deferred_incidents else None)
            if sid:
                question_incidents.append(sid)
            else:
                missing_incidents.append(ref)
                reg.omissions.append({"question_id": question.id, "ref": ref,
                                      "reason": "question_incident_reference_unavailable"})
    reg.rebind_base(base)
    dependencies = {r["knowledge"]["identity"] for r in reg.rows if r.get("knowledge")}
    knowledge_scope = allowed
    knowledge_questions = None
    if stage == "C6":
        answered = {q["id"] for q in ((previous or {}).get("analysis") or {}).get("questions", [])
                    if q["state"] in {"answered", "not_applicable"}}
        answered.update(row["content_json"]["question_id"] for row in artifacts.values()
                        if row.get("content_json", {}).get("type") == "deep_summary"
                        and (row["content_json"].get("answer") or {}).get("state") == "supported")
        knowledge_questions = {q.id: [str(a) for a in q.scope.alert_ids] for q in context.questions
                               if q.id not in answered and q.id != "coverage"}
        knowledge_scope = {aid for members in knowledge_questions.values() for aid in members}
    elif question.id == "coverage":
        knowledge_scope = set()
    candidates = [r for r in selected_records if r.get("knowledge")]
    if deferred:
        candidates.extend(deferred)
        receipt_order = {row["ref"]["id"]: i for i, row in enumerate(ledger["records"])
                         if row["block"] == "background_query" and row["ref"]["role"] == "execution_receipt"}
        candidates.sort(key=lambda r: (receipt_order.get(r["ref"]["id"], len(receipt_order)), r["ref"]["id"],
                                       int(r["ref"]["source_path"].split(".")[2])))
    selected, knowledge_omissions = knowledge.choose(candidates, stage, knowledge_scope, cfg["knowledge_selection"],
        dependencies=dependencies, excluded=_excluded_knowledge, question_id=question.id if question else None,
        question_scopes=knowledge_questions)
    reg.omissions.extend(knowledge_omissions)
    for row in selected:
        if row["knowledge"]["identity"] in dependencies:
            continue
        reg.add(row["ref"], row["value"], row["alert_ids"], "base", original=row.get("original_value"),
                business_block=row["block"], **scope_metadata(row))
    if background_receipts:
        reg.add_background_receipts(background_receipts)
    omissions = [r for r in reg.omissions if r["reason"] not in {
        "outside_frozen_question_scope", "c6_prior_context_dependency_only", "object_indexed_to_other_question"
    } or encoded(r["ref"]) not in reg.by_ref]
    metadata = copy.deepcopy(extra or {})
    comparison = metadata.get("comparison")
    fixed_policy = cfg.get("fixed_comparison")
    comparison_ids = comparable_source_ids({r["id"]: r for r in reg.rows}, comparison) if stage == "C6" and comparison else set()
    if stage == "C6" and comparison and fixed_policy and not comparison_ids:
        initial = comparison["state"] == "initial" and comparison["result_id"] is None
        boundary["fixed_comparison"] = {"version": fixed_policy["version"],
            "selection": {key: comparison[key] for key in ("state", "result_id")},
            "value": {"kind": "initial" if initial else "not_comparable",
                      "summary": None if initial else fixed_policy["summary"], "support_ids": []}}
    visible_comparison = None
    if comparison and "fixed_comparison" not in boundary and not (
            task_selection and comparison.get("state") == "initial" and comparison.get("result_id") is None):
        visible_comparison = identities({k: v for k, v in comparison.items() if k not in policy["comparison_omit"]}, boundary)
        if visible_comparison.get("prior_scope"):
            visible_comparison["prior_scope"] = project(visible_comparison["prior_scope"], "scope", cfg, omissions, "prior_scope")
        else:
            visible_comparison.pop("prior_scope", None)
    scope = project(identities((question.scope if question else context.scope).model_dump(mode="json"), boundary),
                    "scope", cfg, omissions, "scope")
    blocks = ["[本次任务]", question.text if question else "根据本轮实际材料作出最终案件判断。",
              "调查范围：" + render(scope, cfg)]
    if question:
        blocks.append("依据要求：" + "；".join(question.evidence_requirements))
        if question_incidents:
            blocks.append("本题引用的事件材料：" + "、".join(dict.fromkeys(question_incidents)))
        if missing_incidents:
            blocks.append(f"本题有 {len(missing_incidents)} 项事件材料引用待核。")
    else:
        blocks += ["[要复核的业务问题]", *[q.id + "：" + q.text for q in context.questions
                                        if not enabled(boundary) or q.id != "coverage"]]
    for q in ([question] if question else context.questions):
        if q.id in cfg["question_instructions"]:
            blocks.append("[" + q.id + " 的回答边界] " + cfg["question_instructions"][q.id])
    blocks += ["[对象短号]", *[alias + "=" + key for key, alias in boundary["object_aliases"].items()]]
    if ledger.get("presented_program_facts") and not (task_selection and question):
        blocks += ["[必要程序事实]", render(ledger["presented_program_facts"], cfg)]
    query_names = {row["artifact_id"]: row["tool_name"] for row in queries}
    question_relations = {row["artifact_id"]: row["question_relation"] for row in queries if "question_relation" in row}
    final_questions = {q.id for q in context.questions} if stage == "C6" else set()
    query_questions = {row["artifact_id"]: row["question_id"] for row in queries
                       if row["question_id"] in final_questions or row.get("question_relation") == "explicit_reuse"}
    tool_labels = {**profile.business["render"]["query_names"], **cfg["c3_input_selection"]["query_names"]}
    execution = metadata.get("followup_execution")
    if execution and not task_selection:
        visible = {"routes": [{k: v for k, v in row.items() if k not in policy["execution_omit"]} for row in execution["routes"]]}
        blocks += ["[原计划执行情况｜按 execution_plan_index 对应]", render(visible, cfg)]
    if boundary.get("fixed_comparison", {}).get("value", {}).get("kind") == "not_comparable":
        blocks += ["[本次比较条件]", fixed_policy["instruction"]]
    elif visible_comparison:
        blocks += ["[本次比较条件]", render(visible_comparison, cfg)]
        if comparison_ids:
            blocks.append("指定比较基线引用=[" + ",".join(sorted(comparison_ids))
                + "]。comparison.support_ids需包含指定基线；比较变化还需本轮依据。同文历史背景引用仅保留前序依赖，不能替代指定基线。")
            if cfg.get("comparison_input_selection"):
                blocks.append(cfg["comparison_input_selection"]["instruction"])
    if metadata.get("graph_state") in {"not_built", "stale", "failed"}:
        blocks.append(cfg["followup_input_selection"]["graph_unavailable_text"] if task_selection else
                      "[图谱限制] " + metadata["graph_state"] + "；未提供可用的当前派生图，不表示没有关联。")
    if partial:
        blocks.append("C3仅完成已列出的部分；缺失或无效条目没有可用结论，未列出的内容不能当作空结果。补查是否执行以实际回执为准。请结合冻结事实独立收尾，保留前序原文及其局限。"
            if previous.get("analysis") else "C3没有可用的模型分析内容；请结合冻结事实独立收尾，不能把未完成分析当作没有问题。")
    elif prior_visible is None:
        blocks.append("没有可用的C3判断；需根据现有材料独立分析，不能假装已承接初步结论。")
    presentation = []
    shared, shared_omits = shared_fields(
        [(r["id"], r["value"]) for r in reg.rows if r["block"] == "graph"],
        cfg["presentation"]["receipt_shared_fields"], presentation)
    if shared:
        blocks.append("[共同限制｜仅适用于所列来源]")
        blocks += [",".join(item["applies_to"]) + "：" + render({item["field"]: item["value"]}, cfg) for item in shared]
    groups, seen = [], {}
    equivalent_paths = {}
    group_identical_fields = boundary.get("deep_answer_format") or boundary.get("final_answer_format") == "statements_v1"
    for row in reg.rows:
        key = (row["ref"]["id"], tuple(row["query_record_identity"]), row["block"], row["ref"]["role"],
               tuple(row["alert_ids"]), digest(scope_metadata(row)), digest(row["value"])) if row.get("query_record_identity") else None
        if task_selection and row.get("query_record_identity"):
            key = ("history", tuple(row["query_record_identity"]), row["ref"]["role"], tuple(row["alert_ids"]),
                   tuple(row.get("record_alert_ids", [])), row.get("membership_basis"), digest(row["value"]))
        path = row["ref"]["source_path"] or ""
        semantic = next((path[len(root):] for root in profile.business["render"]["event_roots"] if path.startswith(root)), None)
        if task_selection:
            semantic = material_semantic(reg.base_records.get(encoded(row["ref"]), row), profile.business["render"], cfg)
        if row["ref"]["type"] == "alert_material" and semantic:
            key = ("material", row["ref"]["id"], row["ref"]["role"], tuple(row["alert_ids"]), semantic, digest(row["value"]))
        same_field = None
        if group_identical_fields and row["ref"]["type"] == "alert_material":
            same_field = reg.base_records.get(encoded(row["ref"]), {}).get("identical_event_field")
        if same_field:
            key = ("identical_material_field", row["ref"]["id"], row["ref"]["role"], tuple(row["alert_ids"]),
                   digest(scope_metadata(row)), tuple(row["ref"].get("row_keys", [])), same_field, digest(row["value"]))
        if task_selection and row.get("record_key") and not row["value"].get("conflict"):
            key = ("query_field", row["ref"]["id"], row["ref"]["role"], tuple(row["alert_ids"]),
                   digest(scope_metadata(row)), digest({k: v for k, v in row["value"].items() if k != "record_key"}))
        key = case_context_input.group_key(row) or key
        if key is not None and key in seen:
            seen[key]["ids"].append(row["id"])
            seen[key]["rows"].append(row)
            continue
        group = {"row": row, "ids": [row["id"]], "rows": [row], "identical_event_field": same_field}
        groups.append(group)
        if key is not None:
            seen[key] = group
    if question_relations:
        groups.sort(key=lambda group: (group["row"]["ref"]["id"] != returned_projection_id,
                                       group["row"]["ref"]["id"] not in question_relations))
    sections = {}
    for group in groups:
        designated = [r for r in group["rows"] if r["id"] in comparison_ids]
        row = designated[0] if designated else group["row"]
        original_scope = row.get("original_scope", {})
        original_members = original_scope.get("alert_ids", row["alert_ids"])
        members = "、".join(boundary["member_aliases"].get(a, "案件外成员") for a in original_members) or "共同背景/范围不明"
        block = ("case_record" if row["ref"]["type"] == "artifact" and row["ref"]["source_path"] == "$.case"
                 else "query_receipt" if row["ref"]["role"] == "execution_receipt" else row["block"])
        origin_question = query_questions.get(row["ref"]["id"]) if row["block"] in {"query", "query_receipt"} else None
        relation = question_relations.get(row["ref"]["id"])
        binding_only = row.get("membership_basis") == "query_binding_only"
        scope_key = {**original_scope, "alert_ids": sorted(original_members)}
        scope_label = "原范围=" + members
        if "analyzed_alert_ids" in row:
            scope_key.update(analyzed_alert_ids=row["analyzed_alert_ids"], case_alert_ids=row["alert_ids"])
            scope_label = incident_heading(row, lambda aid: boundary["member_aliases"].get(
                aid, ledger.get("external_member_aliases", {}).get(aid, "案件外成员")))
        just_returned = bool(relation and row["ref"]["id"] == returned_projection_id)
        section_key = block, encoded(scope_key), row["ref"]["role"], origin_question, relation, binding_only, just_returned
        if section_key not in sections:
            role = "" if task_selection and row["ref"]["role"] == "execution_receipt" else "｜" + row["ref"]["role"]
            heading = (f"[{policy['labels'][block]}｜{scope_label}{role}"
                       + (f"｜补查发起问题={origin_question}" if origin_question else "")
                       + ("｜本题补查" if relation == "direct" else "｜本题明确复用" if relation == "explicit_reuse" else "")
                       + ("｜本轮新返回" if just_returned else "")
                       + ("｜仅查询绑定，非逐行归属" if binding_only else "") + "]")
            sections[section_key] = (heading, [])
        path = row["ref"]["source_path"] or ""
        caption = path.removeprefix("$.ocsf_json.").removeprefix("$.raw_json.") if row.get("business_block") == "material" else ""
        if row.get("context_label"):
            caption = " / ".join(dict.fromkeys(r["context_label"] for r in group["rows"]))
        provenance = ("" if row["ref"]["role"] == "execution_receipt"
                      else (business_provenance if task_selection else describe)(row, lambda aid: boundary["member_aliases"].get(aid, "案件外成员")))
        meaning = field_hint(row["ref"], cfg)
        shown = ({k: v for k, v in row["value"].items() if k not in shared_omits.get(row["id"], set())}
                 if isinstance(row["value"], dict) else row["value"])
        citations = "[" + ",".join(group["ids"]) + "]"
        if group["identical_event_field"] and len(group["rows"]) == 2:
            first, second = group["rows"]
            equivalent_paths[first["id"]] = second["ref"]["source_path"]
            equivalent_paths[second["id"]] = first["ref"]["source_path"]
            citations = "[" + " / ".join(group["ids"]) + "]"
        if designated:
            citations = "[" + ",".join(r["id"] for r in designated) + "]"
            background_ids = [sid for sid in group["ids"] if sid not in comparison_ids]
            if background_ids:
                citations += "（同文历史背景引用：[" + ",".join(background_ids) + "]）"
            caption = cfg["context_input_selection"]["labels"]["selected_comparison"]
        if task_selection and row.get("record_key"):
            citations = "、".join(f"[{r['id']}] {r['record_key']}" for r in group["rows"])
            provenance = ""  # The section heading already states query binding, not row membership.
            caption = shown["name"]
            shown = {k: v for k, v in shown.items() if k not in {"record_key", "name"}}
            if set(shown) == {"value"}:
                shown = shown["value"]
        if row["ref"]["role"] == "execution_receipt":
            if "members" in row["value"]:
                shown = "；".join(boundary["member_aliases"].get(aid, "案件外成员") + "：材料"
                    + {"available": "可用", "unavailable": "不可用"}.get(member.get("state"), "状态未知")
                    for aid, member in row["value"]["members"].items())
            else:
                shown = query_result_text(row["value"], tool_labels,
                                          tool_name=query_names.get(row["ref"]["id"]))
        display = (selection.render_deep_statements(shown, cfg)
                   if block == "Deep" and "statements" in shown else render(shown, cfg))
        line = (citations + " " + (provenance + " " if provenance else "")
                + (caption + "=" if caption else "") + display
                + ("（字段含义：" + meaning + "）" if meaning else ""))
        if row.get("prior_reference_resolution"):
            resolution = row["prior_reference_resolution"]
            if resolution["visible"]:
                line += "；依据=" + render(resolution["visible"], cfg)
            if resolution["unavailable_count"]:
                line += f"；{resolution['unavailable_count']}条原依据当前不可见"
        sections[section_key][1].append((group["ids"], line))
    partitions, lines = [], []
    for heading, entries in sections.values():
        h = len(partitions)
        partitions.append({"kind": "heading"})
        lines.append(heading)
        for source_ids, line in entries:
            partitions.append({"kind": "source", "heading": h, "ids": source_ids})
            lines.append(line)
    activity = ledger.get("activity_projection") if stage == "C6" else None
    if activity:
        protected = [*declared, *required, *case_activity_projection.protected_fields(ledger["records"])]
        partitions, lines, shared_ids = case_activity_projection.share_fields(
            activity, partitions, lines, reg.rows, boundary["member_aliases"], protected=protected)
    header_length = len(blocks)
    blocks.extend(lines)
    presented_groups = [part["ids"] for part in partitions if part["kind"] == "source"]
    # Keep the original receipts and source IDs; this is a direct field projection,
    # not a model summary or a reconstruction from prior analysis prose.
    background = [{"source_id": row["id"], **{k: row["value"][k] for k in
        ("tool_name", "state", "outcome", "returned_rows", "truncated") if k in row["value"]}}
        for row in reg.rows if row.get("business_block") == "background_query"
        and row["ref"]["role"] == "execution_receipt" and isinstance(row["value"], dict)]
    # The result was displayed with its source above. Keep this complete
    # background ledger for program-owned coverage, without displaying it again.
    if task_selection:
        if any(r["reason"] == "input_guard" for r in omissions):
            blocks.append(cfg["followup_input_selection"]["unavailable_text"])
    elif omissions:
        blocks.append("[材料限制] " + render(dict(Counter(r["reason"] for r in omissions)), cfg)
                      + "；省略或不可见不表示不存在，不能视作已读全文。")
    if enabled(boundary):
        boundary["observation_literals"] = observation_literals(reg.rows, boundary["member_aliases"],
                                                               event_roots=profile.business["render"]["event_roots"])
        if stage == "C6":
            states = [{"tool_name": row["tool_name"], "state": row["state"], "outcome": row.get("outcome"),
                       "returned_rows": row.get("returned_rows"), "truncated": row.get("truncated"),
                       "source_ids": [row["source_id"]]} for row in background]
            states += [{"tool_name": row["tool_name"], "state": row["state"],
                        "observed_rows_in_bounded_fetch": row["observed_rows_in_bounded_fetch"],
                        "truncated": row["truncated"], "source_ids": [row["receipt_source_id"]] if row["receipt_source_id"] else []}
                       for row in queries]
            reads = (execution_receipt(material) or {}).get("members", {}) if material else {}
            boundary["coverage_facts"] = {"visible_members": sum(row["included"] > 0 for row in base["coverage"].values()),
                "total_members": len(context.alerts), "omission_count": len(omissions), "queries": states,
                "material_reads": {boundary["member_aliases"][aid]: copy.deepcopy(reads.get(aid, {"state": "unrecorded"}))
                                   for aid in context.alerts},
                "material_source_ids": [material_source] if material_source else [],
                "execution_states": dict(Counter(row["state"] for row in (execution or {}).get("routes", [])))}
    messages = [{"role": "system", "content": followup_instructions(stage, boundary, cfg)},
                {"role": "user", "content": "\n".join(blocks)}]
    presentation = None
    if stage == "Deep":
        from .baseline_tool_catalog import data
        catalog = identities(data(options), boundary)
        presentation = render_tools(selection.available_tools(catalog) if task_selection else catalog, cfg)
        if task_selection and not options:
            presentation["text"] = cfg["followup_input_selection"]["no_tools_text"]
        messages.append({"role": "user", "content": presentation["text"]})
    if stage == "C6":
        from .case_successor_view import add_reference
        from .investigation_reply_context import add_case_replies
        add_case_replies(context, messages, boundary, draft_limit(), stage=stage)
        add_reference(context, messages, boundary, draft_limit(), stage=stage)
    sources = {r["id"]: {"ref": r["ref"], "alert_ids": r["alert_ids"], "visible_value_sha256": digest(r["value"]),
                            **scope_metadata(r), **{k: r[k] for k in ("record_key",) if k in r}} for r in reg.rows}
    citation_scopes = (knowledge.final_citation_scopes(reg.rows, cfg["knowledge_selection"], knowledge_questions,
                                                       business_question_scopes(context.questions)) if stage == "C6" else {})
    for alias, path in equivalent_paths.items():
        sources[alias]["equivalent_material_path"] = path
    coverage = copy.deepcopy(base["coverage"])
    for aid, row in coverage.items():
        row["included"] = sum(aid in r["alert_ids"] for r in reg.rows)
    why = "case_followup_input_exceeds_prepared_limit" if len(encoded(messages)) > draft_limit() else None
    optional = [r["knowledge"]["identity"] for r in reg.rows if r.get("knowledge")
                and r["knowledge"]["identity"] not in dependencies]
    if why and optional:
        return build(stage, context, base, artifacts, previous=previous, prior_id=prior_id, question_id=question_id,
            material=material, projections=projections, reused_projections=reused_projections,
            options=options, binding_map=binding_map, extra=extra,
            lead=lead, graphs=graphs, returned_projection_id=returned_projection_id,
            _excluded_knowledge=(*_excluded_knowledge, optional[-1]))
    if any(blocked_message(m["content"]) for m in messages):
        why = "case_followup_input_guard"
    if not base["ready"] and not (activity and base.get("case_group_trigger")):
        why = base["reason"]
    if required_missing:
        why = "required_followup_input_unavailable"
    if query_missing:
        why = "required_query_evidence_unavailable"
    group = {}
    if activity:
        from .case_group_plan import capacity_only
        if (why in {"case_followup_input_exceeds_prepared_limit", "case_followup_input_guard"}
                and (trigger := capacity_only(messages, stage))):
            group["case_group_trigger"] = trigger
        if not why or group:
            header = "\n".join(blocks[:header_length])
            prefix = "\n".join(blocks[:header_length + len(lines)])
            footer = messages[1]["content"][len(prefix):].removeprefix("\n")
            group["case_group_data"] = {"records": reg.rows, "activity": activity, "messages": messages,
                "required": [*declared, *required],
                "passages": [({"kind": "common"}, header), *zip(partitions, lines, strict=True),
                             ({"kind": "common"}, footer)]}
    return {"schema_version": SCHEMA, "ready": why is None, "reason": why, "messages": messages if why is None else [],
        **group,
        **({"stream_c6_chat": True} if stage == "C6" and policy.get("stream_c6_chat") else {}),
        "source_map": sources, "coverage": coverage, "omissions": omissions,
        "case_boundary": {**boundary, "stage": stage, "question_id": question_id,
                          "question_members": {q.id: list(map(str, q.scope.alert_ids)) for q in context.questions}},
        "followup_boundary": {"version": policy["version"], "records": reg.rows, "dependencies": reg.dependencies,
                              **({"activity_projection": {"fingerprint": activity["fingerprint"],
                                                          "shared_fields": shared_ids}} if activity else {}),
                              **({"knowledge_citation_scopes": citation_scopes} if citation_scopes else {}),
                              **({"query_field_labels": query_field_labels(reg.rows, profile.config)}
                                 if stage == "C6" and boundary.get("final_answer_format") == "statements_v1" else {}),
                              "query_facts": queries, "background_status": background, "program_metadata": metadata,
                              "presentation": {"groups": presented_groups, "shared_fields": shared, "ledger": presentation}},
        "binding_map": binding_map or {}, "tool_presentation": presentation,
        "source_states": base.get("source_state_ledger", []), "program_facts": ledger.get("program_facts"),
        "bytes": len(encoded(messages))}
