"""A returned row belongs to the question selected for this execution or an explicit reuse."""
import hashlib
import json
import unittest
from unittest.mock import Mock

from processing_audit_detail import render_answer_statement, render_questions
from processing_audit_question_queries import EVIDENCE, attach_queries
from processing_audit_questions import CaseQuestions, question_anchor
from read_processing_audit_20261106 import encoded
from test_processing_audit_questions import artifact, reference, sample


def saved_query(data, state="completed", rows=None, *, truncated=False):
    run = data["runs"][1]
    case = data["cases"][0]
    q = CaseQuestions(data, case).run(run)["questions"][0]
    args = {"tool_name": "network_connections", "parameters": {"binding_id": "binding", "query_id": "invocation",
            "tenant_id": case["tenant_id"], "alert_ids": q["scope"]["alert_ids"]}}
    raw = {"schema_version": EVIDENCE, "tool_name": args["tool_name"], "actual_args": args,
           "query_id": None if state == "skipped" else "invocation", "state": state, "rows": rows,
           "returned_rows": len(rows) if rows is not None else None, "truncated": truncated}
    step = {"id": "query-step", "tenant_id": case["tenant_id"], "run_id": run["id"], "kind": "tool",
            "stage_code": "C4.query", "question_id": q["key"], "name": "binding", "actual_args": args,
            "state": state, "output_artifact_id": "response", "parent_step_id": None}
    row = artifact("response", raw, run["id"])
    row.update(kind="tool_response", step_id=step["id"])
    data["artifacts"].append(row)
    data["run_steps"].append(step)
    return run, step, row


def read(data, run):
    return CaseQuestions(data, data["cases"][0]).run(run)["questions"]


class FinalAnswerQueryTests(unittest.TestCase):
    def test_group_only_original_row_fields_with_same_direction_and_scope(self):
        _, item = self.example()
        first = item["refs"][0]
        second = {**first, "query_row": {**first["query_row"], "field_path": "$.separate"}}
        others = [{**second, "query_row": {**second["query_row"], "index": 0}},
                  {**second, "direction": "反证"}, {**second, "scope": {"alert_ids": ["another"]}}]
        links = []
        def link(kind, key):
            links.append((kind, key))
            return "link"
        html = render_answer_statement({"text": "两个字段是同一次观察。", "refs": [first, second, *others]}, link)
        self.assertEqual(html.count('class="statement-source-group"'), 1)
        self.assertIn("同一条查询记录 · 2 个字段", html)
        self.assertIn("$.ocsf_json.value", html)
        self.assertIn("$.separate", html)
        self.assertIn(("query_row", ("response", 0)), links)

    def test_per_statement_repeats_only_its_signed_fields(self):
        data, item = self.example()
        view = CaseQuestions(data, data["cases"][0])
        ref = item["refs"][0]
        source = reference(ref["type"], ref["id"], ref["path"], ref["role"], ref["alert_ids"])
        value = {"statements": [{"text": "第一句。", "support_ids": ["A"], "counter_ids": []},
                                {"text": "第二句。", "support_ids": ["A", "B"], "counter_ids": []}]}
        mapped, all_refs = view.statement_evidence(value, {"A": source, "B": source}, {}, {"A": source})
        self.assertEqual(len(all_refs), 2)
        self.assertIs(mapped[0]["refs"][0], mapped[1]["refs"][0])
        self.assertTrue(mapped[0]["refs"][0]["available"])
        self.assertFalse(mapped[1]["refs"][1]["available"])

    def test_equivalent_field_resolves_against_the_same_material_version(self):
        for raw, matches in (({"n": 0, "other": False}, True), ({"n": 0, "other": 0}, False)):
            data = sample()
            material = data["alert_materials"][0]
            material.update(ocsf_json={"n": 0, "other": False}, raw_json=raw)
            view = CaseQuestions(data, data["cases"][0])
            source = reference("alert_material", material["id"], "$.ocsf_json.n", "observation", [material["alert_id"]])
            source["equivalent_material_path"] = "$.raw_json.n"
            entry = view.evidence(source, "支持", {"alerts": {material["alert_id"]: {}}})
            self.assertTrue(entry["available"])
            self.assertEqual("equivalent_material_path" in entry, matches)

    def example(self, fault=None):
        data = sample()
        rows = [{"ocsf_json": '{"value":7}'}, {"ocsf_json": '{"value":0}'}]
        run, step, _ = saved_query(data, rows=[] if fault == "empty" else rows)
        rid, qid = run["id"], step["question_id"]
        members = step["actual_args"]["parameters"]["alert_ids"]
        field = {"source_path": "$.ocsf_json.value", "value": False if fault == "changed_value" else 0,
                 "name": "value", "transform": "identity"}
        digest = hashlib.sha256(encoded(rows[1]["ocsf_json"])).hexdigest()
        projection = artifact("projection", {"type": "query_projection", "schema_version": EVIDENCE,
            "run_id": rid, "question_id": qid, "binding_id": step["name"], "state": "completed",
            "alert_ids": members, "receipt_id": step["output_artifact_id"], "rows": [
                {"receipt_row": 0, "semantics": {"fields": []}},
                {"receipt_row": 0 if fault == "wrong_row" else 1, "semantics": {
                    "fields": [field], "source_sha256": "0" * 64 if fault == "wrong_hash" else digest}}]}, rid)
        projection["step_id"] = "other-step" if fault == "wrong_step" else step["id"]
        if fault == "other_question":
            qid = next(q["key"] for q in read(data, run) if q["key"] != qid)
        path = "$.rows.1.semantics.fields.0"
        source = reference("artifact", projection["id"], path,
                           "execution_receipt" if fault == "execution_only" else "observation", members)
        answer = {"id": qid, "answer": "需补充认证记录", "state": "partial", "limitations": ["认证资料待核"],
                  "evidence_ids": ["S"]}
        body = json.dumps(answer, ensure_ascii=False)
        req = artifact("closing-input", {"source_map": {"S": source}}, rid)
        rep = artifact("closing-output", {"content": body}, rid)
        unit_path = "$.analysis.questions[0]"
        unit = {"path": unit_path, "value": answer, "original_artifact_id": rep["id"],
                "original_content_path": "$.content", "value_span": [0, len(body)],
                "value_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "resolved_refs": [{"source_id": "S", **source}] if fault != "unsigned" else []}
        receipt = artifact("closing-receipt", {"type": "stage_delivery", "schema_version": "socai2.stage-delivery.v1",
            "stage": "C6", "run_id": rid, "step_id": "close", "input_artifact_id": req["id"],
            "originals": [{"kind": "response", "artifact_id": rep["id"], "sha256": rep["sha256"]}],
            "use": {"material_paths": [unit_path]}, "retained_units": [unit]}, rid)
        summary = artifact("closing-summary", {"type": "delivery_receipt",
                           "stage_delivery": {"artifact_id": receipt["id"]}}, rid)
        data["artifacts"] += [projection, req, rep, receipt, summary]
        data["run_steps"].append({"id": "close", "tenant_id": run["tenant_id"], "run_id": rid, "kind": "stage",
                                  "stage_code": "C6", "seq": 5, "output_artifact_id": summary["id"]})
        question = next(q for q in read(data, run) if q["key"] == qid)
        item, = [item for item in question["answers"] if item["stage"] == "C6"]
        return data, item

    def test_c6_sentence_support_counter_and_pending_keep_their_own_links(self):
        data, _ = self.example("other_question")
        run = data["runs"][1]
        table = {a["id"]: a for a in data["artifacts"]}
        req, rep, rec = (table[k] for k in ("closing-input", "closing-output", "closing-receipt"))
        receipt = rec["content_json"]
        qid = receipt["retained_units"][0]["value"]["id"]
        sources = dict(req["content_json"]["source_map"])
        sources["M"] = reference("alert_material", "m1", "$.ocsf_json.n", "observation", ["b"])
        req.update(artifact(req["id"], {"source_map": sources, "case_boundary": {"final_answer_format": "statements_v1"}}, run["id"]))
        linked = {"text": "该判断有支持和反证。", "state": "supported", "support_ids": ["M"], "counter_ids": ["S"]}
        pending = {"text": "仍待核验。", "state": "unresolved", "support_ids": [], "counter_ids": []}
        q = {"id": qid, "state": "unresolved", "limitations": [], "statements": [linked, pending]}
        whole = {"state": "uncertain", "alert_ids": ["a", "b"], "limitations": [], "statements": [pending]}
        text = json.dumps({"analysis": {"questions": [q]}, "conclusion": whole}, ensure_ascii=False)
        rep.update(artifact(rep["id"], {"content": text}, run["id"]))
        receipt["originals"] = [{"kind": kind, "artifact_id": a["id"], "sha256": a["sha256"]}
                                for kind, a in (("request", req), ("response", rep))]
        receipt["retained_units"] = []
        for path, value, selected in (("$.analysis.questions[0]", q, ["M", "S"]), ("$.conclusion", whole, [])):
            fragment = json.dumps(value, ensure_ascii=False)
            start = text.index(fragment)
            receipt["retained_units"].append({"path": path, "value": value, "original_artifact_id": rep["id"],
                "original_content_path": "$.content", "value_span": [start, start + len(fragment)],
                "value_sha256": hashlib.sha256(fragment.encode()).hexdigest(),
                "resolved_refs": [{"source_id": sid, **sources[sid]} for sid in selected]})
        receipt["use"]["material_paths"] = [u["path"] for u in receipt["retained_units"]]
        rec.update(artifact(rec["id"], receipt, run["id"]))
        result = CaseQuestions(data, data["cases"][0]).run(run)
        question = next(row for row in result["questions"] if row["key"] == qid)
        self.assertFalse(question["queries"])
        answer, = [a for a in question["answers"] if a["stage"] == "C6"]
        first, second = answer["statements"]
        self.assertEqual([r["direction"] for r in first["refs"]], ["支持", "反证"])
        support, counter = first["refs"]
        self.assertEqual((support["path"], support["value"]), ("$.ocsf_json.n", 0))
        self.assertEqual(counter["query_row"], {"receipt": "response", "index": 1, "relation": "cited_field", "field_path": "$.ocsf_json.value"})
        self.assertEqual(counter["original_field_value"], 0)
        conclusion, = result["conclusion"]["answers"][0]["statements"]
        self.assertEqual((second["state"], second["refs"], conclusion["refs"]), ("unresolved", [], []))
        self.assertEqual(len({s["anchor"] for s in (first, second, conclusion)}), 3)
        html = render_questions(data, {a["id"]: (i, a) for i, a in enumerate(data["artifacts"])}, {r["id"]: r["id"] for r in data["runs"]}, None)
        self.assertIn("支持 1 项 · 反证 1 项", html)
        for s in (first, second, conclusion):
            self.assertIn('href="#' + s["anchor"] + '"', html)
        self.assertIn('href="#' + result["conclusion"]["anchor"] + '"', html)

    def test_deep_original_row_requires_own_execution_or_the_exact_inherited_field(self):
        data, item = self.example()
        tool = next(s for s in data["run_steps"] if s["id"] == "query-step")
        tool["parent_step_id"] = "own-deep"
        snapshot = CaseQuestions(data, data["cases"][0])
        field = item["refs"][0]
        for stage, question, paths, relation in (
                ("own-deep", tool["question_id"], set(), "own"),
                ("other-deep", "another-question", set(), None),
                ("other-deep", "another-question", {("projection", "$.rows.0.semantics.fields.0", "observation")}, None),
                ("other-deep", "another-question", {("projection", field["path"], "observation")}, "cited_field")):
            with self.subTest(stage=stage, question=question, relation=relation):
                ref = {k: v for k, v in field.items() if k != "query_row"}
                original_question = {"key": question, "queries": []}
                snapshot.link_answer_rows(tool["run_id"], original_question, [ref], deep_step={"id": stage},
                                          dependency_fields=paths)
                if relation:
                    self.assertEqual(ref["query_row"].get("relation", "own"), relation)
                    self.assertEqual((ref["query_row"]["receipt"], ref["query_row"]["index"]), ("response", 1))
                else:
                    self.assertNotIn("query_row", ref)
                self.assertEqual(original_question["queries"], [])

    def test_uncited_field_has_its_own_original_and_keeps_the_signed_counts(self):
        path = "$.analysis.questions[0].statements[0]"
        issue = {"code": "c6_uncited_query_field", "path": path, "field_name": "value", "candidate_source_id": "S"}
        for fault in ("other_question", "wrong_hash"):
            with self.subTest(fault=fault):
                data, _ = self.example(fault)
                rid = data["runs"][1]["id"]
                source_map = next(a["content_json"]["source_map"] for a in data["artifacts"] if a["id"] == "closing-input")
                view = CaseQuestions(data, data["cases"][0])
                question = {"key": "other", "queries": []}
                statement = {"support_ids": ["M"], "counter_ids": []}
                missing = view.uncited_query_fields(rid, question, {}, source_map, [issue, issue], path, statement)
                field, = missing
                self.assertEqual(field["name"], "value")
                link = Mock(return_value="")
                shown = {"state": "supported", "text": "本句有一处引用待核。", "refs": [], "uncited_query_fields": missing}
                html = render_answer_statement(shown, link)
                self.assertIn("支持 0 项 · 反证 0 项", html)
                if fault == "other_question":
                    self.assertEqual((field["row"]["field_path"], field["value"]), ("$.ocsf_json.value", 0))
                    link.assert_called_once_with("review_query_row", ("response", 1))
                    self.assertIn("查看待核原值", html)
                else:
                    self.assertNotIn("row", field)
                    link.assert_not_called()
                    self.assertIn("查询原字段无法核验", html)
                self.assertEqual(view.uncited_query_fields(rid, question, {}, source_map, [issue], path + "0", statement), [])
                self.assertEqual(view.uncited_query_fields(rid, question, {}, source_map, [issue], path,
                                                           {"support_ids": [], "counter_ids": ["S"]}), [])

    def test_signed_answer_links_to_its_second_original_row_and_keeps_limitations(self):
        data, item = self.example()
        ref, = item["refs"]
        self.assertEqual(ref["query_row"], {"receipt": "response", "index": 1, "field_path": "$.ocsf_json.value"})
        self.assertEqual(ref["original_field_value"], 0)
        self.assertIs(type(ref["original_field_value"]), int)
        self.assertEqual(item["fields"]["limitations"], ["认证资料待核"])
        directory = {row["id"]: (i, row) for i, row in enumerate(data["artifacts"])}
        html = render_questions(data, directory, {r["id"]: r["id"] for r in data["runs"]}, None)
        anchor = question_anchor("tenant", "case", "response", 1).replace("question-", "query-row-")
        other = question_anchor("tenant", "case", "response", 0).replace("question-", "query-row-")
        self.assertIn(f'href="#{anchor}"', html)
        self.assertEqual(html.count(f'id="{anchor}"'), 1)
        self.assertNotIn(f'id="{other}"', html)

    def test_receipt_scope_and_actual_field_value_are_required(self):
        for fault in ("other_question", "empty", "wrong_row", "wrong_hash", "changed_value", "wrong_step",
                      "unsigned", "execution_only"):
            with self.subTest(fault=fault):
                _, item = self.example(fault)
                ref, = item["refs"]
                self.assertNotIn("query_row", ref)
                self.assertEqual(item["fields"]["state"], "partial")

    def test_unknown_receipt_and_unreadable_retained_answer_are_distinct(self):
        data, _ = self.example()
        run = data["runs"][1]
        index = next(i for i, row in enumerate(data["artifacts"]) if row["id"] == "closing-receipt")
        body = data["artifacts"][index]["content_json"]
        body.update(execution={"call_state": "unknown", "error": {"code": "call_timeout"}}, delivery={"state": "none"})
        target_id = body["retained_units"][0]["value"]["id"]
        body["retained_units"][0]["value_sha256"] = "0" * 64
        data["artifacts"][index] = artifact("closing-receipt", body, run["id"])
        target = next(q for q in read(data, run) if q["key"] == target_id)
        self.assertTrue(target["gaps"])
        self.assertNotIn("final_answer_gap", target)
        body["retained_units"] = []
        body["use"]["material_paths"] = []
        data["artifacts"][index] = artifact("closing-receipt", body, run["id"])
        target = next(q for q in read(data, run) if q["key"] == target_id)
        self.assertEqual(target["final_answer_gap"], {"receipt": "closing-receipt", "state": "unknown",
                                                     "reason": "call_timeout"})


class DirectQueryTests(unittest.TestCase):
    def test_program_handoff_requires_same_question_receipt_and_unavailable_projection(self):
        data = sample()
        run, step, raw = saved_query(data, state="failed")
        qid = step["question_id"]
        parent = {"id": "deep-parent", "kind": "stage", "stage_code": "C4.deep", "question_id": qid,
                  "output_artifact_id": "deep-summary", "tenant_id": step["tenant_id"], "run_id": run["id"]}
        step["parent_step_id"] = parent["id"]
        data["run_steps"].append(parent)
        projection = {"type": "query_projection", "schema_version": EVIDENCE, "run_id": run["id"], "question_id": qid,
                      "binding_id": step["name"], "receipt_id": raw["id"], "state": "failed", "binding_unavailable": True}
        summary = {"type": "deep_summary", "schema_version": "socai2.baseline-deep.v2", "run_id": run["id"],
                   "question_id": qid, "answer": None, "stop_reason": "no_remaining_query_for_question",
                   "activity": {"disposition": "handoff"},
                   "handoff_query_receipt_id": raw["id"], "iterations": [{"action": "query", "query_receipt_id": raw["id"],
                                                                          "query_activity": {"projection_id": "projection"}}]}

        def query(changes, summary_changes):
            p = artifact("projection", {**projection, **changes}, run["id"])
            s = artifact(parent["output_artifact_id"], {**summary, **summary_changes}, run["id"])
            p.update(kind="source_snapshot", step_id=step["id"])
            s.update(kind="source_snapshot", step_id=parent["id"])
            questions = {qid: {"queries": []}}
            snapshot = CaseQuestions({**data, "artifacts": [*data["artifacts"], p, s]}, data["cases"][0])
            attach_queries(snapshot, run["id"], questions, [])
            return questions[qid]["deep_queries"][0]

        self.assertEqual(query({}, {})["handoff_id"], parent["output_artifact_id"])
        for change in ({"question_id": "other"}, {"receipt_id": "other"}, {"binding_unavailable": False}):
            self.assertNotIn("handoff_id", query(change, {}))
        self.assertNotIn("handoff_id", query({}, {"handoff_query_receipt_id": None}))

    def test_deep_query_uses_its_parent_question_and_its_own_saved_request(self):
        data = sample()
        run, step, receipt = saved_query(data, rows=[])
        owner = step["question_id"]
        parent = {"id": "deep-parent", "kind": "stage", "stage_code": "C4.deep", "question_id": owner,
                  "tenant_id": step["tenant_id"], "run_id": run["id"]}
        step.update(parent_step_id=parent["id"], input_artifact_id="query-request")
        data["run_steps"].append(parent)

        def attach(request_body, question):
            parent["question_id"] = question
            request = artifact(step["input_artifact_id"], request_body, run["id"], schema=EVIDENCE)
            request.update(kind="tool_request", step_id=step["id"])
            snapshot = CaseQuestions({**data, "artifacts": [*data["artifacts"], request]}, data["cases"][0])
            questions = {owner: {"queries": []}, "other": {"queries": []}}
            attach_queries(snapshot, run["id"], questions, [])
            return questions

        valid = attach(step["actual_args"], owner)
        self.assertFalse(valid[owner]["queries"])
        query, = valid[owner]["deep_queries"]
        self.assertEqual((query["request_id"], query["receipt_id"]), (step["input_artifact_id"], receipt["id"]))
        wrong_request = attach({**step["actual_args"], "limit": 99}, owner)
        self.assertNotIn("request_id", wrong_request[owner]["deep_queries"][0])
        wrong_parent = attach(step["actual_args"], "other")
        self.assertTrue(all(not q.get("deep_queries") and not q["queries"] for q in wrong_parent.values()))

    def test_outcomes_come_from_original_receipt(self):
        for state, rows, truncated, expected in (
                ("completed", [{"action": "test", "outcome": False}], True, "data"),
                ("completed", [], False, "empty"), ("skipped", None, False, "not_queried"),
                ("failed", None, False, "failed"), ("timeout", None, False, "failed"),
                ("unknown", [], False, "unknown"), ("unknown", [{"action": "test"}], False, "unknown"),
                ("completed", [], True, "unknown")):
            with self.subTest(state=state, expected=expected):
                d = sample()
                run, _, _ = saved_query(d, state, rows, truncated=truncated)
                target, other = read(d, run)
                record, = target["queries"]
                self.assertEqual((record["outcome"], record["receipt_id"], record["truncated"]),
                                 (expected, "response", truncated))
                self.assertEqual(record["count"], len(rows) if rows is not None else None)
                if expected == "data":
                    self.assertIs(record["first_row"]["outcome"], False)
                self.assertEqual(other["queries"], [])
                self.assertFalse(any(q["queries"] for q in read(d, d["runs"][0])))

    def test_wrong_missing_or_damaged_receipt_has_no_borrowed_result(self):
        for fault in ("case_id", "tenant_id", "run_id", "step_id", "sha256", "kind", "missing", "binding"):
            with self.subTest(fault=fault):
                d = sample()
                run, step, response = saved_query(d, rows=[])
                if fault == "missing":
                    d["artifacts"].remove(response)
                elif fault == "binding":
                    step["name"] = "other"
                else:
                    response[fault] = "other"
                q, other = read(d, run)
                entry, = q["queries"]
                self.assertEqual(entry["outcome"], "unverified")
                self.assertIn("gap", entry)
                self.assertNotIn("receipt_id", entry)
                self.assertEqual(other["queries"], [])

    def test_inconsistent_count_or_query_identity_cannot_establish_empty(self):
        for field, value in (("returned_rows", False), ("returned_rows", 1), ("query_id", "another")):
            with self.subTest(field=field, value=value):
                d = sample()
                run, step, response = saved_query(d, rows=[])
                body = {**response["content_json"], field: value}
                response.update(artifact(response["id"], body, run["id"]), kind="tool_response", step_id=step["id"])
                entry, = read(d, run)[0]["queries"]
                self.assertEqual(entry["outcome"], "unverified")
                self.assertNotIn("count", entry)

    def test_question_shows_returned_business_fields_and_the_exact_receipt(self):
        d = sample()
        run, _, response = saved_query(d, rows=[{"process_name": "<example>", "outcome": False}])
        directory = {row["id"]: (i, row) for i, row in enumerate(d["artifacts"])}
        runs = {r["id"]: f"run-{i}" for i, r in enumerate(d["runs"])}
        html = render_questions(d, directory, runs, None)
        target, neighbour = read(d, run)
        start = html.index(f'id="{target["anchor"]}"')
        end = html.index(f'id="{neighbour["anchor"]}"', start)
        shown = html[start:end]
        self.assertIn('data-query-outcome="data"', shown)
        self.assertIn(f'href="#artifact-{directory[response["id"]][0]}"', shown)
        self.assertIn("&lt;example&gt;", shown)
        self.assertIn("false", shown)

    def test_later_result_reaches_only_the_verified_original_question(self):
        for correct in (True, False):
            with self.subTest(correct=correct):
                d = sample()
                run, _, _ = saved_query(d, rows=[{"action": "test"}])
                old = d["runs"][0]
                neighbour, source = read(d, old)
                target = read(d, run)[0]
                row = next(a for a in d["artifacts"] if a["id"] == target["source"]["id"])
                link = {"version": "socai2.case-question-continuation.v1", "source_run_id": old["id"],
                        "source_context_artifact_id": source["source"]["id"], "source_question_id": source["key"],
                        "source_question_path": (source if correct else neighbour)["source"]["path"],
                        "source_text": source["text"], "source_scope": source["scope"], "target_question_id": target["key"],
                        "target_question_path": target["source"]["path"]}
                body = {**row["content_json"], "update_context": {"question_continuation": link}}
                row.update(artifact(row["id"], body, run["id"], row["schema_version"]))
                earlier, later = CaseQuestions(d, d["cases"][0]).runs(d["runs"])
                first, original = earlier["questions"]
                self.assertNotIn("continued_by", first)
                self.assertFalse(original["queries"])
                self.assertEqual(later["questions"][0]["queries"][0]["receipt_id"], "response")
                if correct:
                    self.assertEqual(original["continued_by"][0]["queries"], later["questions"][0]["queries"])
                else:
                    self.assertNotIn("continued_by", original)

    def routed(self, *, skipped=False, fault=None):
        d = sample()
        run, owner, _ = saved_query(d, rows=[{"action": "test"}])
        rid = run["id"]
        q, other = read(d, run)
        shared = {"question_id": other["key"], "mode": "query", "priority": "supporting", "binding_id": "B"}
        plan = {"stage": "C3_initial", "case_id": d["cases"][0]["id"], "run_id": rid,
                "analysis": {"followups": [dict(shared)]}, "basis": {"binding_map": {"B": {
                    "binding_id": owner["name"], "tool_name": owner["actual_args"]["tool_name"]}}}}
        route = {**shared, "followup_index": 0, "state": "skipped" if skipped else "completed"}
        if skipped:
            route["reason"] = "c3_followup_dependency_unavailable"
        else:
            route.update(reused=True, resolved_binding_id=owner["name"],
                         query_artifact_id=owner["output_artifact_id"], projection_id="projection")
        projection = {"type": "query_projection", "schema_version": EVIDENCE, "question_id": q["key"],
                      "run_id": rid, "state": "completed", "receipt_id": owner["output_artifact_id"],
                      "binding_id": owner["name"]}
        dispatch = {"type": "followup_dispatch", "run_id": rid, "initial_analysis_artifact_id": "initial", "routes": [route]}
        if fault == "plan":
            plan["analysis"]["followups"][0]["question_id"] = q["key"]
        elif fault == "index":
            route["followup_index"] = -1
        elif fault == "binding":
            route["resolved_binding_id"] = "other-binding"
        elif fault == "receipt":
            projection["receipt_id"] = "other-receipt"
        elif fault == "scope_only":
            dispatch["routes"] = []
        for code, body, key in (("C3", plan, "initial"), ("C4.routing", dispatch, "routing")):
            step_id = key + "-step"
            d["run_steps"].append({"id": step_id, "run_id": rid, "tenant_id": owner["tenant_id"], "kind": "stage",
                                   "stage_code": code, "state": "completed", "output_artifact_id": key})
            d["artifacts"].append({**artifact(key, body, rid), "step_id": step_id})
        d["artifacts"].append({**artifact("projection", projection, rid), "step_id": owner["id"]})
        return read(d, run)

    def test_only_explicitly_proven_reuse_attaches_the_same_response(self):
        own, other = self.routed()
        first, = own["queries"]
        reuse, = other["queries"]
        self.assertFalse(first["reused"])
        self.assertTrue(reuse["reused"])
        self.assertEqual((reuse["receipt_id"], reuse["owner"], reuse["route_path"]),
                         (first["receipt_id"], own["key"], "$.routes[0]"))
        for fault in ("plan", "index", "binding", "receipt", "scope_only"):
            with self.subTest(fault=fault):
                own, other = self.routed(fault=fault)
                self.assertEqual(other["queries"], [])
                self.assertEqual(len(own["queries"]), 1)
                if fault != "scope_only":
                    self.assertTrue(any("派发记录" in gap or "记录复用" in gap for gap in other["gaps"]))

    def test_skipped_dispatch_preserves_reason_and_has_no_rows_or_response(self):
        _, target = self.routed(skipped=True)
        item, = target["queries"]
        self.assertEqual(item["outcome"], "not_queried")
        self.assertIn("reason", item)
        self.assertNotIn("count", item)
        self.assertNotIn("receipt_id", item)
