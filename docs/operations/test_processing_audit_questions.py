"""The same member set, question text or template key must not attach another answer."""
import copy
import hashlib
import json
import unittest

from processing_audit_detail import render_questions
from processing_audit_questions import C1, RECEIPT, CaseQuestions
from read_processing_audit_20261106 import encoded


def artifact(identity, body, run="r1", schema=None):
    raw = encoded(body)
    return {"id": identity, "tenant_id": "tenant", "case_id": "case", "run_id": run,
            "kind": "input_snapshot" if "source_materials" in body else "source_snapshot",
            "schema_version": schema or body.get("schema_version"), "material_state": "complete",
            "content_json": body, "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def reference(kind, identity, path, role, members):
    return {"ref": {"type": kind, "id": identity, "source_path": path, "role": role, "row_keys": [], "external": None},
            "alert_ids": members}


def sample():
    owner = {"tenant_id": "tenant", "case_id": "case"}
    scope = {"kind": "selected_alerts", "alert_ids": ["a"], "object_keys": ["object"], "window_start": None,
             "window_end": None, "limitations": []}
    question = {"text": "同一标题 <标记>", "scope": scope, "state": "open", "evidence_requirements": ["原题要求"]}
    q1, q2 = {**question, "id": "q1"}, {**question, "id": "q2"}
    context = {"schema_version": C1, "case_id": "case", "alerts": {"a": {}, "b": {}}, "questions": [q1, q2]}
    revision = {**owner, "id": "h1", "task_id": "task", "revision": 1, "state": "completed",
                "result_text": "当时原文", "result_scope": scope, "changed_at": "2026-12-01T00:00:00Z"}
    source_map = {"S1": reference("alert_material", "m1", "$.ocsf_json.n", "observation", ["b"]),
                  "S2": reference("task_revision", "h1", "$.result_text", "human_statement", ["a"])}
    source_map["S1"]["original_scope"] = {**scope, "alert_ids": ["a", "b"]}
    answer = {"state": "unresolved", "text": "冻结回答", "support_ids": ["S2"], "counter_ids": ["S1"],
              "limitations": ["尚待核实"]}
    raw = json.dumps(answer, ensure_ascii=False)
    reply = artifact("reply", {"raw": {"choices": [{"message": {"content": raw}}]}})
    req = artifact("req", {"payload": {"source_map": source_map, "case_boundary": {"question_id": "q1"}}})
    unit = {"path": "$.answer", "value": answer, "original_content_path": "$.raw.choices[0].message.content",
            "original_artifact_id": "reply", "value_span": [0, len(raw)], "value_sha256": hashlib.sha256(raw.encode()).hexdigest(),
            "resolved_refs": [{"source_id": s, "ref": v["ref"], "alert_ids": v["alert_ids"]} for s, v in source_map.items()]}
    receipt = {"schema_version": RECEIPT, "type": "stage_delivery", "stage": "C4.deep", "step_id": "model", "run_id": "r1",
               "input_artifact_id": "req", "originals": [{"kind": k, "artifact_id": a["id"], "sha256": a["sha256"]}
               for k, a in (("request", req), ("response", reply))], "retained_units": [unit], "use": {"material_paths": ["$.answer"]}}
    deep = {"type": "deep_summary", "question_id": "q1", "iterations": [{"stage_delivery": {"artifact_id": "receipt"}}]}
    material = {"id": "m1", "tenant_id": "tenant", "alert_id": "b", "material_state": "complete", "revision": 1,
                "ocsf_json": {"n": 0}}
    manifest = lambda ctx: {"source_materials": [{"type": "artifact", "id": ctx}]}
    return {"cases": [{"id": "case", "tenant_id": "tenant"}], "runs": [
            {"id": rid, **owner, "kind": "baseline", "input_artifact_id": mid} for rid, mid in (("r1", "manifest"), ("r2", "later"))],
            "case_alerts": [{**owner, "alert_id": x} for x in ("a", "b", "c")],
            "run_steps": [{"id": "deep", "tenant_id": "tenant", "run_id": "r1", "seq": 1, "kind": "stage",
                "stage_code": "C4.deep", "question_id": "q1", "output_artifact_id": "deep-summary"},
                {"id": "model", "tenant_id": "tenant", "run_id": "r1", "kind": "model", "seq": 2, "parent_step_id": "deep"}],
            "artifacts": [artifact("ctx", context), artifact("manifest", manifest("ctx")), req, reply,
                artifact("receipt", receipt), artifact("deep-summary", deep), artifact("ctx2", context, "r2"),
                artifact("later", manifest("ctx2"), "r2")], "alert_materials": [material],
            "alerts": [{"id": "b", "tenant_id": "tenant", "source_namespace": "lyc-handoff",
                        "connector_type": "lyc-handoff", "latest_material_id": "later-material"}],
            "tasks": [{"id": "task", **owner, "current_revision_id": "h2"}],
            "task_revisions": [revision, {**revision, "id": "h2", "revision": 2, "result_text": "快照当前原文"}]}


def projected(data, index=0):
    return CaseQuestions(data, data["cases"][0]).run(data["runs"][index])


class QuestionHandoffTests(unittest.TestCase):
    def continuation_sample(self, **changes):
        data = sample()
        source, other = projected(data)["questions"]
        target = projected(data, 1)["questions"][1]
        link = {"version": "socai2.case-question-continuation.v1",
                "source_run_id": data["runs"][0]["id"], "source_context_artifact_id": source["source"]["id"],
                "source_question_id": source["key"], "source_question_path": source["source"]["path"],
                "source_text": source["text"], "source_scope": source["scope"],
                "target_question_id": target["key"], "target_question_path": target["source"]["path"], **changes}
        row = next(a for a in data["artifacts"] if a["id"] == target["source"]["id"])
        body = {**row["content_json"], "update_context": {"question_continuation": link}}
        row.update(artifact(row["id"], body, row["run_id"], row["schema_version"]))
        self.assertEqual(source["scope"], other["scope"])
        return data

    def test_only_selected_source_and_target_link_in_both_directions(self):
        data = self.continuation_sample()
        later, earlier = CaseQuestions(data, data["cases"][0]).runs(reversed(data["runs"]))
        source, neighbour = earlier["questions"]
        unrelated, target = later["questions"]
        self.assertEqual(source["continued_by"], [{"run": later["run"], "anchor": target["anchor"], "text": target["text"]}])
        self.assertEqual(target["origin"], {"run": earlier["run"], "anchor": source["anchor"], "text": source["text"]})
        self.assertNotIn("continued_by", neighbour)
        self.assertNotIn("origin", unrelated)
        self.assertNotIn("origin", source)

    def test_partial_export_or_mismatched_saved_link_has_gap_and_no_jump(self):
        for change in ({"source_run_id": "absent"}, {"source_context_artifact_id": "foreign"},
                       {"source_question_path": "$.questions[1]"}, {"source_scope": {}}, {"source_text": "changed"},
                       {"target_question_path": "$.questions[0]"}, {"version": "unknown"}):
            with self.subTest(field=next(iter(change))):
                data = self.continuation_sample(**change)
                earlier, later = CaseQuestions(data, data["cases"][0]).runs(data["runs"])
                self.assertFalse(any("continued_by" in q or "origin" in q for v in (earlier, later) for q in v["questions"]))
                self.assertIn("承接记录", "".join(later["gaps"] + later["questions"][1]["gaps"]))

    def test_source_missing_from_export_or_with_invalid_checksum_is_never_linked(self):
        for fault in ("absent", "checksum", "foreign_tenant"):
            with self.subTest(fault=fault):
                data = self.continuation_sample()
                identity = projected(data)["questions"][0]["source"]["id"]
                original = next(a for a in data["artifacts"] if a["id"] == identity)
                if fault == "absent":
                    data["artifacts"].remove(original)
                elif fault == "checksum":
                    original["sha256"] = "0" * 64
                else:
                    original["tenant_id"] = "other"
                earlier, later = CaseQuestions(data, data["cases"][0]).runs(data["runs"])
                self.assertFalse(earlier["questions"])
                self.assertNotIn("origin", later["questions"][1])
                self.assertIn("无法核验来源", "".join(later["questions"][1]["gaps"]))

    def test_c3_followup_and_c6_reference_to_one_exact_finding(self):
        d = sample()
        mapped = reference("alert_material", "m1", "$.ocsf_json.n", "observation", ["b"])
        finding = {"id": "finding", "statement": "已保存的发现", "alert_ids": ["b"], "counter_ids": ["old"]}
        c3_body = {"stage": "C3_initial", "analysis": {"findings": [finding]}, "source_map": {"old": mapped},
                   "basis": {"stage_delivery": {"artifact_id": "C3-receipt"}}}
        refs = {"src": reference("artifact", "c3-summary", "$.analysis.findings.0", "prior_analysis", ["b"])}
        for stage, qid, key, field in (("C3", "q2", "question_id", "followups"), ("C6", "q1", "id", "questions")):
            item = ({key: qid, "source_ids": ["src"], "objective": "补查", "alert_ids": ["M1"], "object_keys": []}
                    if stage == "C3" else {key: qid, "answer": "已记录", "state": "unresolved", "evidence_ids": ["src"]})
            raw = json.dumps(item)
            rep = artifact(stage+"-reply", {"text": raw})
            req = artifact(stage+"-request", {"source_map": refs, "case_boundary": {"member_aliases": {"a": "M1"}}})
            unit = {"path": "$.analysis."+field+"[0]", "value": item, "original_content_path": "$.text",
                    "original_artifact_id": rep["id"], "value_span": [0,len(raw)], "value_sha256": hashlib.sha256(raw.encode()).hexdigest(),
                    "resolved_refs": [{"source_id": "src", **refs["src"]}]}
            desc = {"artifact_id": stage+"-receipt"}
            rec = artifact(desc["artifact_id"], {"type":"stage_delivery", "schema_version":RECEIPT, "run_id":"r1",
                "step_id":stage, "stage":stage, "input_artifact_id":req["id"], "retained_units":[unit],
                "use":{"material_paths":[unit["path"]]}, "originals":[{"kind":"response","artifact_id":rep["id"],"sha256":rep["sha256"]}]})
            summary = artifact("c3-summary", c3_body) if stage == "C3" else artifact("c6-summary", {"type":"delivery_receipt","stage_delivery":desc})
            d["artifacts"] += [rep, req, rec, summary]
            d["run_steps"].append({"id":stage, "tenant_id":"tenant", "run_id":"r1", "kind":"stage",
                                   "stage_code":stage, "seq":3 if stage=="C3" else 4, "output_artifact_id":summary["id"]})
        first, other = projected(d)["questions"]
        followup, = other["followups"]
        self.assertEqual(followup["scope"], {"alert_ids":["a"], "object_keys":[]})
        self.assertFalse(first["followups"] or other["answers"])
        cited, = next(a for a in first["answers"] if a["stage"]=="C6")["refs"]
        self.assertEqual(cited["direction"], "引用")
        nested, = cited["finding_evidence"]
        self.assertEqual((nested["direction"], nested["alert_ids"], nested["value"]), ("反证",["b"],0))

    def test_identity_scope_refs_and_revision(self):
        data = sample()
        before = copy.deepcopy(data)
        selected = projected(data)
        q1, q2 = selected["questions"]
        later = projected(data, 1)["questions"][0]
        self.assertEqual(selected["membership"], {"added": ["c"], "removed": []})
        self.assertEqual(q1["scope"]["alert_ids"], ["a"])
        self.assertFalse(q2["answers"] or later["answers"])
        self.assertEqual(len({q1["anchor"], q2["anchor"], later["anchor"]}), 3)
        answer, = q1["answers"]
        self.assertEqual((answer["source"]["id"], answer["source"]["path"]), ("reply", "$.answer"))
        support, counter = answer["refs"]
        self.assertEqual((counter["direction"], counter["value"], counter["alert_ids"], counter["scope"]["alert_ids"]),
                         ("反证", 0, ["b"], ["a", "b"]))
        self.assertEqual((support["direction"], support["role"]), ("支持", "human_statement"))
        self.assertEqual([support["human"][k]["revision"] for k in ("cited", "current")], [1, 2])
        self.assertEqual(data, before)

    def test_missing_foreign_or_unpaired_source_keeps_other_evidence(self):
        for damage in ("missing_field", "foreign_tenant", "wrong_alias", "unretained", "lost_original", "foreign_revision"):
            with self.subTest(damage=damage):
                d = sample()
                if damage == "missing_field":
                    d["alert_materials"][0]["ocsf_json"].clear()
                elif damage == "foreign_tenant":
                    d["alert_materials"][0]["tenant_id"] = "different"
                elif damage == "wrong_alias":
                    req = d["artifacts"][2]["content_json"]
                    req["payload"]["source_map"]["S1"]["alert_ids"] = ["a"]
                    d["artifacts"][2] = artifact("req", req)
                    rec = d["artifacts"][4]["content_json"]
                    rec["originals"][0]["sha256"] = d["artifacts"][2]["sha256"]
                    d["artifacts"][4] = artifact("receipt", rec)
                elif damage == "unretained":
                    rec = d["artifacts"][4]["content_json"]
                    rec["use"]["material_paths"] = []
                    d["artifacts"][4] = artifact("receipt", rec)
                elif damage == "lost_original":
                    d["artifacts"][3]["sha256"] = "0" * 64
                else:
                    d["task_revisions"][1]["task_id"] = "unrelated"
                q = projected(d)["questions"][0]
                if damage in ("unretained", "lost_original"):
                    self.assertFalse(q["answers"])
                    if damage == "lost_original":
                        self.assertTrue(q["gaps"])
                elif damage == "foreign_revision":
                    self.assertIsNone(q["answers"][0]["refs"][0]["human"]["current"])
                else:
                    support, counter = q["answers"][0]["refs"]
                    self.assertTrue(support["available"])
                    self.assertFalse(counter["available"])

    def test_saved_result_and_missing_context(self):
        d = sample()
        d["results"] = [{"id": "result", "case_id": "case", "tenant_id": "tenant", "source_run_id": "r1",
                         "input_artifact_id": "manifest", "questions": [{"id": "q2", "state": "unresolved",
                         "answer": "旧版回答", "evidence_refs": [reference("alert_material", "m1", "$.ocsf_json.n", "observation", [])["ref"]]}]}]
        entry, = projected(d)["questions"][1]["answers"]
        self.assertEqual(entry["stage"], "已保存结果")
        self.assertEqual(entry["refs"][0]["direction"], "引用")
        self.assertTrue(entry["gap"])
        d["artifacts"][0]["case_id"] = "different"
        view = projected(d)
        self.assertFalse(view["questions"])
        self.assertTrue(view["gaps"])

    def test_published_finding_follows_only_its_explicit_field(self):
        d = sample()
        ref = reference("result", "prior", "$.findings[1]", "prior_analysis", ["a"])
        counter = reference("alert_material", "m1", "$.ocsf_json.n", "observation", ["b"])["ref"]
        d["results"] = [{"id": "prior", "tenant_id": "tenant", "case_id": "case", "findings": [
            {"scope": {"alert_ids": ["a"]}, "support": [counter]},
            {"scope": {"alert_ids": ["b"]}, "support": [], "counterevidence": [counter]}]}]
        view = CaseQuestions(d, d["cases"][0])
        evidence = view.evidence(ref, "引用", d["artifacts"][0]["content_json"])
        self.assertEqual(evidence["finding_scope"]["alert_ids"], ["b"])
        only, = evidence["finding_evidence"]
        self.assertEqual((only["direction"], only["value"]), ("反证", 0))

    def test_question_and_source_links_escape_originals(self):
        from html.parser import HTMLParser

        class Links(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids, self.targets = set(), set()

            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if "id" in values:
                    self.ids.add(values["id"])
                if tag == "a" and values.get("href", "").startswith("#"):
                    self.targets.add(values["href"][1:])

        d = sample()
        directory = {a["id"]: (i, a) for i, a in enumerate(d["artifacts"])}
        runs = {r["id"]: f"run-{i}" for i, r in enumerate(d["runs"])}
        html = render_questions(d, directory, runs, None)
        parser = Links()
        parser.feed(html)
        self.assertEqual(sum(i.startswith("question-") for i in parser.ids), 4)
        self.assertTrue(parser.targets <= parser.ids | set(runs.values()) | {f"artifact-{i}" for i in range(len(directory))})
        for present in ("当时原文", "快照当前原文", "冻结回答", "尚待核实", "该任务已有新修订", "&lt;标记&gt;"):
            self.assertIn(present, html)
        self.assertNotIn("<标记>", html)
