"""Read one Case's frozen questions and explicitly linked evidence from a page export."""
import hashlib
import json
import re
from collections import defaultdict

from processing_audit_question_queries import (
    EVIDENCE,
    attach_queries,
    read_query,
    step_artifact,
)
from read_processing_audit_20261106 import encoded

C1 = "socai2.baseline-context.v1"
RECEIPT = "socai2.stage-delivery.v1"
SECTIONS = re.compile(r"\$\.(?:(?:analysis|supplement)\.)?(questions|followups)\[\d+\]")
FINDING = re.compile(r"\$\.(?:analysis\.)?findings(?:\.\d+|\[\d+\])")
PATH = re.compile(r"\$(?:\.[^.\[\]]+|\[\d+\])*")
MISSING = object()


def at(value, path):
    if not isinstance(path, str) or not PATH.fullmatch(path):
        return MISSING
    for key, index in re.findall(r"\.([^.\[\]]+)|\[(\d+)\]", path):
        part = key or index
        if isinstance(value, dict) and not index and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isascii() and part.isdecimal() and int(part) < len(value):
            value = value[int(part)]
        else:
            return MISSING
    return value


def question_anchor(tenant, case, run, question):
    return "question-" + hashlib.sha256(encoded([tenant, case, run, question])).hexdigest()


def located(identity, path):
    return {"id": identity, "path": path}


def original_query_field(row, field, source_hash):
    """Resolve the projector's saved path inside the original ClickHouse row."""
    if not isinstance(row, dict) or not isinstance(field, dict):
        return None
    path = field.get("source_path")
    if not isinstance(path, str) or not path.startswith("$."):
        return None
    if path.startswith("$.ocsf_json."):
        ocsf = row.get("ocsf_json")
        if source_hash is not MISSING and hashlib.sha256(encoded(ocsf)).hexdigest() != source_hash:
            return None
        if isinstance(ocsf, str):
            try:
                row = {**row, "ocsf_json": json.loads(ocsf)}
            except (ValueError, RecursionError):
                return None
    value = at(row, path)
    if value is MISSING:
        return None
    if field.get("transform") == "identity" and "value" in field and encoded(value) == encoded(field["value"]):
        return path, value
    if field.get("transform") == "explicit_class_mapping" and path == "$.ocsf_json.class_uid" and source_hash is not MISSING:
        return path, value
    return None


class CaseQuestions:
    def __init__(self, data, case):
        self.tenant, self.case = case.get("tenant_id"), case["id"]
        self.tables = {}
        for table in ("artifacts", "alert_materials", "task_revisions", "tasks", "results", "alerts"):
            self.tables[table] = {r["id"]: r for r in data.get(table, []) if r.get("tenant_id") == self.tenant}
        self.steps = defaultdict(list)
        for step in data.get("run_steps", []):
            if step.get("tenant_id") == self.tenant:
                self.steps[step["run_id"]].append(step)
        self.current_members = ({r["alert_id"] for r in data["case_alerts"]
                                 if r.get("tenant_id") == self.tenant and r.get("case_id") == self.case}
                                if "case_alerts" in data else None)
        self.checked = {}
        self.identical_material_objects = {}

    def artifact(self, identity, run=None):
        row = self.tables["artifacts"].get(identity, {})
        if run is not None and (row.get("case_id"), row.get("run_id")) != (self.case, run):
            return {}
        if not row or row.get("case_id") not in (None, self.case):
            return {}
        if identity not in self.checked:
            body = row.get("content_json")
            valid = isinstance(body, dict) and row.get("material_state") == "complete" and not row.get("blob_ref")
            if valid:
                raw = encoded(body)
                valid = row.get("size_bytes") == len(raw) and hashlib.sha256(raw).hexdigest() == row.get("sha256")
            self.checked[identity] = body if valid else {}
        return self.checked[identity]

    def task_versions(self, revision):
        task = self.tables["tasks"].get(revision.get("task_id"), {})
        if (not revision.get("id") or revision.get("case_id") != self.case
                or revision.get("tenant_id") != self.tenant):
            return None
        current = self.tables["task_revisions"].get(task.get("current_revision_id"), {})
        if (task.get("case_id") != self.case or current.get("case_id") != self.case
                or current.get("task_id") != revision["task_id"]):
            current = {}
        fields = ("id", "task_id", "revision", "state", "result_text", "result_scope", "changed_at")
        return {"cited": {k: revision.get(k) for k in fields},
                "current": {k: current.get(k) for k in fields} if current else None}

    def runs(self, runs):
        """Join only explicit links whose two frozen question locations can be verified."""
        views = [view for row in runs if (view := self.run(row)) is not None]
        questions = {(v["run"], q["key"]): q for v in views for q in v["questions"]}
        for view in views:
            if "continuation" not in view:
                continue
            link = view.pop("continuation")
            if not isinstance(link, dict):
                view["gaps"].append("该轮承接记录无法核验")
                continue
            source_run = link.get("source_run_id")
            source_key, target_key = link.get("source_question_id"), link.get("target_question_id")
            target = questions.get((view["run"], target_key)) if isinstance(target_key, str) else None
            if target is None or target["source"]["path"] != link.get("target_question_path"):
                view["gaps"].append("该轮承接记录无法定位本轮目标问题")
                continue
            source = (questions.get((source_run, source_key)) if isinstance(source_run, str)
                      and isinstance(source_key, str) and source_run != view["run"] else None)
            if (link.get("version") != "socai2.case-question-continuation.v1" or source is None
                    or source["source"] != located(link.get("source_context_artifact_id"), link.get("source_question_path"))
                    or not isinstance(link.get("source_scope"), dict) or source["scope"] != link["source_scope"]
                    or not isinstance(link.get("source_text"), str) or source["text"] != link["source_text"]):
                target["gaps"].append("该题有明确承接记录，但此快照无法核验来源轮次、工件及原题")
                continue
            target["origin"] = {"run": source_run, "anchor": source["anchor"], "text": source["text"]}
            continuation = {"run": view["run"], "anchor": target["anchor"], "text": target["text"]}
            if target["queries"]:
                continuation["queries"] = target["queries"]
            if "final_answer_gap" in target:
                continuation["final_answer_gap"] = target["final_answer_gap"]
            source.setdefault("continued_by", []).append(continuation)
        return views

    def evidence(self, source, direction, context, *, finding=True):
        ref = source.get("ref") or {}
        kind, identity, path = ref.get("type"), ref.get("id"), ref.get("source_path")
        entry = {"direction": direction, "type": kind, "id": identity, "path": path, "role": ref.get("role"),
                 "row_keys": ref.get("row_keys", []), "scope": source.get("original_scope"),
                 "alert_ids": source.get("alert_ids"), "available": False}
        if not identity or ref.get("external"):
            return entry
        published_findings = kind == "result"
        if kind == "artifact":
            row = self.tables["artifacts"].get(identity, {})
            if (row.get("case_id") != self.case and not (
                    row.get("case_id") is None and (row.get("alert_id") in context.get("alerts", {}) or
                                                   row.get("incident_id") in context.get("incidents", {})))):
                return entry
            body = self.artifact(identity)
            if not body:
                return entry
            published_findings = row.get("case_id") == self.case and (
                body.get("stage") == "C3_initial" or (body.get("schema_version") or "").startswith("socai2.baseline-analysis."))
        else:
            table = {"alert_material": "alert_materials", "task_revision": "task_revisions", "result": "results"}.get(kind)
            body = self.tables.get(table, {}).get(identity, {})
            if not body:
                return entry
            if kind == "alert_material":
                if body.get("alert_id") not in context.get("alerts", {}) or body.get("material_state") != "complete":
                    return entry
                current = self.tables["alerts"].get(body["alert_id"], {}).get("latest_material_id")
                entry["material_version"] = {"revision": body.get("revision"), "current_id": current}
                if entry["alert_ids"] is None:
                    entry["alert_ids"] = [body["alert_id"]]
            elif body.get("case_id") != self.case:
                return entry
        value = at(body, path) if path is not None else body
        if value is MISSING:
            return entry
        entry["available"] = True
        if path and path != "$":
            entry["value"] = value
        peer = source.get("equivalent_material_path")
        if kind == "alert_material" and isinstance(peer, str) and isinstance(path, str):
            first, _, field = path.removeprefix("$.").partition(".")
            second, _, other = peer.removeprefix("$.").partition(".")
            if {first, second} == {"raw_json", "ocsf_json"} and field == other and field:
                if identity not in self.identical_material_objects:
                    self.identical_material_objects[identity] = (isinstance(body.get("ocsf_json"), dict)
                        and encoded(body.get("raw_json")) == encoded(body["ocsf_json"]))
                peer_value = at(body, peer)
                if self.identical_material_objects[identity] and peer_value is not MISSING and encoded(peer_value) == encoded(value):
                    entry["equivalent_material_path"] = peer
        if kind == "task_revision":
            entry["human"] = self.task_versions(body)
        elif kind == "artifact" and body.get("schema_version") == C1 and isinstance(path, str):
            match = re.match(r"^\$\.(tasks\.[^.\[]+\.revision|adopted_task_revisions\.[^.\[]+)(?:[.\[]|$)", path)
            if match:
                rev = at(body, "$." + match[1])
                if isinstance(rev, dict):
                    entry["human"] = self.task_versions(rev)
        if finding and published_findings and isinstance(value, dict) and FINDING.fullmatch(path or ""):
            # Only the finding at this explicit field can supply additional evidence.
            entry["finding_scope"] = value.get("scope") or ({"alert_ids": value["alert_ids"]} if "alert_ids" in value else None)
            entry["finding_evidence"] = self.references(value, body.get("source_map", {}), context, finding=False)
            for field, label in (("support", "支持"), ("counterevidence", "反证")):
                for nested in value.get(field, []):
                    entry["finding_evidence"].append(self.evidence({"ref": nested}, label, context, finding=False))
        return entry

    def references(self, value, source_map, context, *, admitted=None, finding=True):
        entries = []
        for field, direction in (("support_ids", "支持"), ("counter_ids", "反证"),
                                 ("evidence_ids", "引用"), ("source_ids", "引用")):
            for alias in value.get(field, []) if isinstance(value.get(field), list) else []:
                source = source_map.get(alias) if isinstance(alias, str) else None
                if admitted is not None:
                    signed = admitted.get(alias) if isinstance(alias, str) else None
                    if not source or not signed or any(source.get(k) != signed.get(k) for k in ("ref", "alert_ids")):
                        source = None
                if not source:
                    entries.append({"direction": direction, "available": False, "alias": alias})
                else:
                    entries.append(self.evidence(source, direction, context, finding=finding))
        return entries

    def statement_evidence(self, value, source_map, context, admitted):
        statements = value.get("statements")
        directions = ("support_ids", "counter_ids")
        if not isinstance(statements, list) or not statements or any(
            not isinstance(s, dict) or not isinstance(s.get("text"), str) or not s["text"]
            or any(not isinstance(s.get(k), list) or not all(isinstance(i, str) for i in s[k]) for k in directions)
            for s in statements
        ):
            return None
        identifiers = {k: list(dict.fromkeys(i for s in statements for i in s[k])) for k in directions}
        references = self.references(identifiers, source_map, context, admitted=admitted)
        by_source = dict(zip(((k, i) for k in directions for i in identifiers[k]), references, strict=True))
        return [{"text": s["text"], "refs": [by_source[k, i] for k in directions for i in dict.fromkeys(s[k])]}
                for s in statements], references

    def link_answer_rows(self, rid, question, entries, *, deep_step=None, dependency_fields=(), final_statements=False):
        queries = {q["receipt_id"]: q for q in question["queries"] if q.get("receipt_id") and q.get("count")}
        tools = {s.get("output_artifact_id"): s for s in self.steps[rid]
                 if (deep_step or final_statements) and (s.get("kind"), s.get("stage_code")) == ("tool", "C4.query")}
        for entry in entries:
            if not entry["available"] or entry.get("type") != "artifact" or entry.get("role") != "observation":
                continue
            identity = entry["id"]
            projection = self.artifact(identity, rid)
            if projection.get("type") != "query_projection":
                continue
            match = re.fullmatch(r"\$\.rows\.(\d+)\.semantics\.fields\.\d+", entry.get("path") or "")
            receipt = projection.get("receipt_id")
            query = queries.get(receipt)
            field_only = False
            if not query and receipt in tools:
                tool = tools[receipt]
                own = deep_step and tool.get("parent_step_id") == deep_step["id"] and tool.get("question_id") == question["key"]
                field_only = final_statements or (not own and (identity, entry.get("path"), entry.get("role")) in dependency_fields)
                if own or field_only:
                    original = read_query(self, rid, tool)
                    if original.get("outcome") == "data":
                        query = original
            if not query:
                entry["query_gap"] = "此引用缺少可与本题直接查询核对的原始返回。"
                continue
            entry["query_gap"] = "此引用的投影字段与原始返回行无法核对。"
            if (not match or not step_artifact(self, rid, query["step_id"], identity, "source_snapshot")
                    or projection.get("source_role", "observation") != "observation"
                    or (projection.get("schema_version"), projection.get("run_id"), projection.get("question_id"),
                        projection.get("binding_id"), projection.get("state"), projection.get("alert_ids")) !=
                       (EVIDENCE, rid, query["owner"], query["binding_id"], query["state"], query.get("members"))):
                continue
            index = int(match[1])
            position = at(projection, f"$.rows.{index}.receipt_row")
            if type(position) is not int or position != index:
                continue
            original = at(self.artifact(query["receipt_id"], rid), f"$.rows.{position}")
            field = original_query_field(original, entry.get("value"), at(projection, f"$.rows.{index}.semantics.source_sha256"))
            if field is None:
                continue
            del entry["query_gap"]
            path, original_value = field
            entry["original_field_value"] = original_value
            entry["query_row"] = {"receipt": query["receipt_id"], "index": position, "field_path": path}
            if field_only:
                entry["query_row"]["relation"] = "cited_field"

    def uncited_query_fields(self, rid, question, context, source_map, issues, path, statement):
        """Resolve candidates from the signed diagnostic without adding them to the model's references."""
        selected = set(statement["support_ids"]) | set(statement["counter_ids"])
        candidates = {}
        for issue in issues:
            alias, name = issue.get("candidate_source_id"), issue.get("field_name")
            if (issue.get("code") != "c6_uncited_query_field" or issue.get("path") != path
                    or not isinstance(name, str) or not isinstance(alias, str) or alias in selected
                    or alias in candidates or alias not in source_map):
                continue
            candidates[alias] = (name, self.evidence(source_map[alias], "待核", context, finding=False))
        if not candidates:
            return []
        self.link_answer_rows(rid, question, [entry for _, entry in candidates.values()], final_statements=True)
        fields = []
        for name, entry in candidates.values():
            field = {"name": name}
            if "query_row" in entry and entry["value"].get("name") == name:
                field.update(row=entry["query_row"], value=entry["original_field_value"])
                if entry["value"].get("transform") == "explicit_class_mapping":
                    field["projected_value"] = entry["value"]["value"]
            fields.append(field)
        return fields

    def receipt_units(self, rid, stage, step, receipt_id, context, questions, conclusion=None):
        receipt = self.artifact(receipt_id, rid)
        if (receipt.get("type"), receipt.get("schema_version"), receipt.get("stage"), receipt.get("run_id")) != (
                "stage_delivery", RECEIPT, stage, rid):
            return False
        receipt_step = receipt.get("step_id")
        if receipt_step != step["id"] and not any(
                s["id"] == receipt_step and s.get("parent_step_id") == step["id"] for s in self.steps[rid]):
            return False
        prepared = self.artifact(receipt.get("input_artifact_id"), rid)
        request_id = receipt.get("input_artifact_id")
        if any(o.get("artifact_id") == request_id and o.get("sha256") != self.tables["artifacts"].get(request_id, {}).get("sha256")
               for o in receipt.get("originals", [])):
            return False
        prepared = prepared.get("payload", prepared)
        if stage == "C4.deep" and prepared.get("case_boundary", {}).get("question_id") != step.get("question_id"):
            return False
        source_map = prepared.get("source_map")
        if not isinstance(source_map, dict):
            return False
        originals = {o["artifact_id"]: o for o in receipt.get("originals", []) if o.get("kind") != "request"}
        retained_questions = set()
        by_statement = stage == "C6" and prepared.get("case_boundary", {}).get("final_answer_format") == "statements_v1"
        for unit in receipt.get("retained_units", []):
            path, value = unit.get("path", ""), unit.get("value")
            if path not in receipt.get("use", {}).get("material_paths", []) or not isinstance(value, dict):
                continue
            section = SECTIONS.fullmatch(path)
            whole_case = by_statement and path == "$.conclusion" and conclusion is not None
            if whole_case:
                key, followup = None, False
            elif stage == "C4.deep" and path == "$.answer":
                key, followup = step.get("question_id"), False
            elif stage != "C4.deep" and section:
                followup = section[1] == "followups"
                key = value.get("question_id" if followup else "id")
            else:
                continue
            if not whole_case and key not in questions:
                continue
            question = conclusion if whole_case else questions[key]
            if stage == "C6" and not followup and not whole_case:
                retained_questions.add(key)
            original = unit.get("original_artifact_id")
            body = self.artifact(original, rid)
            text = at(body, unit.get("original_content_path"))
            span = unit.get("value_span")
            if (not body or original not in originals or originals[original].get("sha256") !=
                    self.tables["artifacts"][original].get("sha256") or not isinstance(text, str)
                    or not isinstance(span, list) or len(span) != 2 or not all(type(i) is int for i in span)
                    or not 0 <= span[0] < span[1] <= len(text)):
                question["gaps"].append(f"{stage} {path} 缺少可核对的原答片段")
                continue
            fragment = text[span[0]:span[1]]
            if hashlib.sha256(fragment.encode()).hexdigest() != unit.get("value_sha256"):
                question["gaps"].append(f"{stage} {path} 原答片段校验失败")
                continue
            try:
                same = encoded(json.loads(fragment)) == encoded(value)
            except ValueError:
                same = False
            if not same:
                question["gaps"].append(f"{stage} {path} 签收内容与原答不一致")
                continue
            admitted = {s["source_id"]: s for s in unit.get("resolved_refs", [])}
            fields = ("objective", "required_evidence", "mode") if followup else ("state", "text", "answer", "limitations")
            item = {"stage": stage, "fields": {k: value[k] for k in fields if k in value},
                    "source": located(original, path), "receipt": receipt_id,
                    "original_path": unit["original_content_path"], "span": span,
                    "refs": self.references(value, source_map, context, admitted=admitted)}
            deep_statements = stage == "C4.deep" and prepared.get("case_boundary", {}).get("deep_answer_format") == "statements_v1"
            if not followup and (deep_statements or by_statement):
                signed_request = any(o.get("kind") == "request" and o.get("artifact_id") == request_id
                                     for o in receipt.get("originals", []))
                mapped = self.statement_evidence(value, source_map, context, admitted) if signed_request else None
                if mapped is None or (by_statement and any(s.get("state") not in {"supported", "unresolved"}
                                                            for s in value["statements"])):
                    question["gaps"].append(f"{stage} 签收回答缺少可核验的逐句引用")
                    continue
                item["statements"], item["refs"] = mapped
                item["fields"]["text"] = "\n".join(s["text"] for s in item["statements"])
                if by_statement:
                    for index, (s, raw) in enumerate(zip(item["statements"], value["statements"], strict=True)):
                        s["state"] = raw["state"]
                        sentence_path = f"{path}.statements[{index}]"
                        if s["state"] == "supported" and (missing := self.uncited_query_fields(
                                rid, question, context, source_map, unit.get("quality_issues", []), sentence_path, raw)):
                            s["uncited_query_fields"] = missing
                        key_path = f"{original}:{sentence_path}"
                        s["anchor"] = question_anchor(self.tenant, self.case, rid, key_path).replace("question-", "statement-", 1)
                if value.get("alternatives"):
                    item["fields"]["alternatives"] = value["alternatives"]
            if stage == "C6" and not followup:
                self.link_answer_rows(rid, question, item["refs"], final_statements=by_statement)
            elif stage == "C4.deep" and not followup:
                dependencies = set()
                for dep in (prepared.get("followup_boundary") or {}).get("dependencies", []):
                    ref = (source_map.get(dep.get("visible_id")) or {}).get("ref")
                    if ref and ref == (dep.get("original_source") or {}).get("ref"):
                        dependencies.add((ref["id"], ref.get("source_path"), ref["role"]))
                self.link_answer_rows(rid, question, item["refs"], deep_step=step, dependency_fields=dependencies)
            if followup:
                boundary = prepared.get("case_boundary", {})
                declared = {}
                for field, mapping in (("alert_ids", "member_aliases"), ("object_keys", "object_aliases")):
                    inverse = {alias: identity for identity, alias in boundary.get(mapping, {}).items()}
                    ids = value.get(field, [])
                    if all(i in inverse for i in ids):
                        declared[field] = [inverse[i] for i in ids]
                    else:
                        question["gaps"].append(f"{stage} {path} 补查范围缺少冻结映射")
                item["scope"] = declared
            question["followups" if followup else "answers"].append(item)
        execution = receipt.get("execution")
        if by_statement and conclusion is not None and not conclusion["answers"] and not conclusion["gaps"]:
            conclusion["gaps"].append("此轮未签收到可核验的整案结论。")
        if (stage == "C6" and isinstance(execution, dict) and isinstance(receipt.get("delivery"), dict)
                and isinstance(receipt.get("retained_units"), list) and isinstance(receipt.get("use"), dict)
                and isinstance(receipt["use"].get("material_paths"), list)):
            error = execution.get("error")
            for question in questions.values():
                if question["key"] not in retained_questions:
                    question["final_answer_gap"] = {"receipt": receipt_id, "state": execution.get("call_state"),
                        "reason": error.get("code") if isinstance(error, dict) else None}
        return True

    def run(self, run):
        rid = run["id"]
        if not self.tenant or (run.get("tenant_id"), run.get("case_id"), run.get("kind")) != (self.tenant, self.case, "baseline"):
            return None
        manifest_id = run.get("input_artifact_id")
        manifest = (self.artifact(manifest_id, rid)
                    if self.tables["artifacts"].get(manifest_id, {}).get("kind") == "input_snapshot" else {})
        refs = manifest.get("source_materials")
        linked = ({s["id"] for s in refs if isinstance(s, dict) and s.get("type") == "artifact"
                   and isinstance(s.get("id"), str)} if isinstance(refs, list) else set())
        contexts = [(i, self.artifact(i, rid)) for i in linked if
                    (self.tables["artifacts"].get(i, {}).get("kind"), self.tables["artifacts"].get(i, {}).get("schema_version"))
                    == ("source_snapshot", C1)]
        result = {"questions": [], "gaps": [], "manifest": manifest_id, "run": rid}
        conclusion = {"answers": [], "queries": [], "gaps": [],
                      "anchor": "conclusion-" + question_anchor(self.tenant, self.case, rid, "conclusion").removeprefix("question-")}
        if len(contexts) != 1 or contexts[0][1].get("case_id") != self.case:
            result["gaps"].append("该轮缺少可唯一核验的冻结问题工件")
            return result
        context_id, context = contexts[0]
        update = context.get("update_context")
        if isinstance(update, dict) and "question_continuation" in update:
            result["continuation"] = update["question_continuation"]
        frozen = context.get("questions", [])
        questions = {}
        if not isinstance(frozen, list):
            result["gaps"].append("该轮冻结问题列表不可读")
            return result
        for index, q in enumerate(frozen):
            key = q.get("id") if isinstance(q, dict) else None
            if not isinstance(key, str) or not key or key in questions:
                result["gaps"].append("冻结问题标识缺失或重复")
                return result
            questions[key] = {"key": key, "text": q.get("text"), "scope": q.get("scope"), "state": q.get("state"),
                "requirements": q.get("evidence_requirements", []), "limitations": q.get("limitations", []),
                "source": located(context_id, f"$.questions[{index}]"), "answers": [], "followups": [], "queries": [], "gaps": [],
                "anchor": question_anchor(self.tenant, self.case, rid, key)}
            if q.get("answer") or q.get("evidence_refs"):
                questions[key]["answers"].append({"stage": "冻结原题", "fields": {"answer": q.get("answer"), "state": q.get("state")},
                    "source": located(context_id, f"$.questions[{index}]"),
                    "refs": [self.evidence({"ref": ref}, "引用", context) for ref in q.get("evidence_refs", [])]})
        result["questions"] = list(questions.values())
        if not questions:
            result["gaps"].append("该轮未保存问题")
        attach_queries(self, rid, questions, result["gaps"])
        if self.current_members is not None and isinstance(context.get("alerts"), dict):
            old = set(context["alerts"])
            result["membership"] = {"added": sorted(self.current_members - old), "removed": sorted(old - self.current_members)}
        has_final_receipt = False
        for step in sorted(self.steps[rid], key=lambda s: s.get("seq") or 0):
            stage = step.get("stage_code")
            if step.get("kind") != "stage" or stage not in ("C3", "C4.deep", "C6"):
                continue
            summary_id = step.get("output_artifact_id")
            summary = self.artifact(summary_id, rid)
            if stage == "C3" and summary.get("stage") == "C3_initial":
                receipts = [(summary.get("basis") or {}).get("stage_delivery")]
            elif stage == "C4.deep" and summary.get("type") == "deep_summary" and summary.get("question_id") == step.get("question_id"):
                receipts = [i.get("stage_delivery") for i in summary.get("iterations", [])]
            elif stage == "C6" and summary.get("type") == "delivery_receipt":
                receipts = [summary.get("stage_delivery")]
                has_final_receipt |= any(receipts)
            else:
                target = questions.get(step.get("question_id"), result)
                target["gaps"].append(stage + " 缺少可核对的本轮阶段输出")
                continue
            for descriptor in receipts:
                if descriptor and not self.receipt_units(rid, stage, step, descriptor.get("artifact_id"), context, questions, conclusion):
                    target = questions.get(step.get("question_id"), result)
                    target["gaps"].append(stage + " 签收来源不可核验")
            if stage == "C3" and not any(receipts) and isinstance(summary.get("analysis"), dict):
                for field, target in (("questions", "answers"), ("followups", "followups")):
                    for index, item in enumerate(summary["analysis"].get(field, [])):
                        key = item.get("id" if field == "questions" else "question_id")
                        if key in questions:
                            questions[key][target].append({"stage": "C3 历史工件",
                                "fields": {k: item[k] for k in ("state", "answer", "limitations", "objective", "required_evidence", "mode") if k in item},
                                "source": located(summary_id, f"$.analysis.{field}[{index}]"),
                                "refs": self.references(item, summary.get("source_map", {}), context),
                                "gap": "该历史工件未附逐项签收回执"})
            if stage == "C4.deep" and not any(receipts) and summary.get("answer") and step.get("question_id") in questions:
                answer = summary["answer"]
                questions[step["question_id"]]["answers"].append({"stage": "Deep 历史工件",
                    "fields": {k: answer[k] for k in ("state", "text", "limitations") if k in answer},
                    "source": located(summary_id, "$.answer"), "refs": self.references(answer, summary.get("source_map", {}), context),
                    "gap": "该历史回答未附逐项签收回执"})
        if not has_final_receipt:
            for row in self.tables["results"].values():
                if (row.get("case_id"), row.get("source_run_id"), row.get("input_artifact_id")) != (self.case, rid, manifest_id):
                    continue
                for index, q in enumerate(row.get("questions") or []):
                    if q.get("id") not in questions:
                        continue
                    questions[q["id"]]["answers"].append({"stage": "已保存结果", "result_id": row["id"],
                        "fields": {k: q[k] for k in ("state", "answer", "limitations") if k in q},
                        "source": located(row["id"], f"$.questions[{index}]"),
                        "refs": [self.evidence({"ref": ref}, "引用", context) for ref in q.get("evidence_refs", [])],
                        "gap": "结果中未附本题逐项签收记录"})
        if conclusion["answers"] or conclusion["gaps"]:
            result["conclusion"] = conclusion
        return result
