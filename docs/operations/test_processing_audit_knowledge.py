"""Check request-local knowledge references in the 4177 Case inspector."""
import hashlib
import unittest

from processing_audit_detail import knowledge_outputs
from read_processing_audit_20261106 import encoded

VERSION = "socai2.stage-delivery.v1"
SUPPORT = "$.answer.statements[1].support_ids"
COUNTER = "$.answer.statements[0].counter_ids"
ANSWER = {"statements": [{"counter_ids": ["guide"]}, {"support_ids": ["guide", "guide"]}]}


def seal(row, body):
    data = encoded(body)
    row.update(content_json=body, material_state="complete", size_bytes=len(data),
               sha256=hashlib.sha256(data).hexdigest())
    return row


def attempt(name, protocol="chat", value=ANSWER, tail="}", *, prefix='{"answer":', unit_path="$.answer"):
    def artifact(key, kind, body):
        return seal({"id": key + name, "step_id": name, "run_id": "run", "tenant_id": "tenant",
                     "case_id": "case", "kind": kind}, body)

    guide = artifact("doc", "tool_response", {"tool_name": "knowledge", "rows": [{"record": {"content": name}}]})
    source = {"ref": {"id": guide["id"], "source_path": "$.rows.0", "role": "reference"}, "alert_ids": ["member"]}
    req = artifact("req", "model_request", {"payload": {"source_map": {"guide": source}}})
    fragment = encoded(value).decode()
    text = prefix + fragment + tail
    path = "$.raw.choices[0].message.content"
    raw = {"choices": [{"message": {"role": "assistant", "content": text}}]}
    if protocol == "responses":
        path = "$.raw.output[1].content[0].text"
        raw = {"object": "response", "status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "status": "completed", "role": "assistant",
             "content": [{"type": "output_text", "text": text}]}]}
    original = artifact("original", "source_snapshot",
                        {"type": "model_original_response", "request_artifact_id": req["id"], "raw": raw})
    response = artifact("response", "model_response", {"payload": {"citation_review": {
        "original_response_artifact_id": original["id"], "request_artifact_id": req["id"]}}})
    step = {"id": name, "run_id": "run", "tenant_id": "tenant", "kind": "model", "stage_code": "C4.deep",
            "input_artifact_id": req["id"], "output_artifact_id": response["id"]}
    start = text.index(fragment)
    unit = {"path": unit_path, "structure_state": "valid", "original_artifact_id": original["id"],
            "original_content_path": path, "value": value, "value_span": [start, start + len(fragment)],
            "value_sha256": hashlib.sha256(fragment.encode()).hexdigest(),
            "resolved_refs": [{"source_id": "guide", **source}]}
    receipt = artifact("receipt", "source_snapshot", {"type": "stage_delivery", "schema_version": VERSION,
        "run_id": "run", "step_id": name, "stage": "C4.deep", "input_artifact_id": req["id"],
        "originals": [{"kind": kind, "artifact_id": r["id"], "sha256": r["sha256"]}
                      for kind, r in (("request", req), ("response", original))],
        "use": {"material_paths": [unit_path]}, "retained_units": [unit]})
    receipt["schema_version"] = VERSION
    return [guide, req, original, response, receipt], step


class KnowledgeOutputsTest(unittest.TestCase):
    def test_same_visible_text_two_protocols_and_sibling_reusing_alias(self):
        a, sa = attempt("first")
        b, sb = attempt("second", "responses")
        c, sc = attempt("third", value={"statements": [{"text": "guide"}]})
        reports = knowledge_outputs(a + b + c, [sa, sb, sc])
        self.assertEqual(reports["reqfirst"]["content_path"], "$.raw.choices[0].message.content")
        self.assertEqual(reports["reqsecond"]["content_path"], "$.raw.output[1].content[0].text")
        for name in ("first", "second"):
            report = reports["req" + name]
            self.assertEqual(report["state"], "parsed")
            self.assertEqual(report["original_id"], "original" + name)
            self.assertEqual(report["receipt_id"], "receipt" + name)
            self.assertEqual(report["citations"], {"guide": [{"path": p, "admission": "retained"} for p in (COUNTER, SUPPORT)]})
        self.assertEqual((reports["reqthird"]["state"], reports["reqthird"]["citations"]), ("parsed", {}))

    def test_c3_shared_receipt_keeps_initial_and_supplement_fields_with_their_requests(self):
        location = {"prefix": '{"followups":[', "tail": "]}", "unit_path": "$.followups[0]"}
        a, sa = attempt("initial", value={"source_ids": []}, **location)
        b, sb = attempt("extra", value={"source_ids": ["guide"]}, **location)
        for step in (sa, sb):
            step.update(stage_code="C3", parent_step_id="stage")
        request = b[1]
        request["content_json"]["payload"]["section_completion"] = {"sections": ["followups"]}
        seal(request, request["content_json"])
        first, supplement = a.pop(), b.pop()
        first["step_id"] = "stage"
        body, extra = first["content_json"], supplement["content_json"]
        body.update(step_id="stage", stage="C3", input_artifact_id="frozen-stage-input")
        body["retained_units"][0]["resolved_refs"] = []
        extra["originals"][0]["sha256"] = request["sha256"]
        body["originals"].extend(extra["originals"])
        unit = extra["retained_units"][0]
        unit["path"] = "$.supplement.followups[0]"
        body["retained_units"].append(unit)
        body["use"]["material_paths"].append(unit["path"])
        seal(first, body)
        reports = knowledge_outputs(a + b + [first], [sa, sb])
        self.assertEqual(reports["reqinitial"]["receipt_id"], reports["reqextra"]["receipt_id"])
        self.assertEqual(reports["reqinitial"]["citations"], {})
        self.assertEqual(reports["reqextra"]["citations"], {"guide": [{"path": "$.followups[0].source_ids", "admission": "retained"}]})

    def test_unsupported_and_ambiguous_raw_are_distinct_from_missing(self):
        for raw, state in [
            (None, "missing"), ({"choices": [{"message": {"content": "{"}}]}, "unreadable"),
            ({"choices": [{"message": {"content": '{"answer":{},"answer":{}}'}}]}, "unreadable"),
            ({"object": "response", "output": [{"type": "reasoning", "text": "guide"}]}, "unreadable"),
            ({"object": "response", "output": [{"type": "function_call"}]}, "unreadable"),
        ]:
            with self.subTest(state=state, raw=raw):
                rows, step = attempt("check")
                original = rows[2]
                seal(original, {**original["content_json"], "raw": raw})
                report = knowledge_outputs(rows, [step])["reqcheck"]
                self.assertEqual(report["state"], state)
                self.assertEqual(report["citations"], {})

    def test_excluded_unverifiable_and_wrong_source_remain_distinct(self):
        for change, status in (("excluded", "not_retained"), ("wrong_member", "unverified"),
                               ("bad_span", "unverified"), ("bad_receipt", "unverified")):
            with self.subTest(change=change):
                rows, step = attempt("test")
                receipt = rows[-1]
                body = receipt["content_json"]
                unit = body["retained_units"][0]
                if change == "excluded":
                    body["use"]["material_paths"].clear()
                elif change == "wrong_member":
                    unit["resolved_refs"][0]["alert_ids"] = ["another"]
                elif change == "bad_span":
                    unit["value_span"][0] += 1
                seal(receipt, body)
                if change == "bad_receipt":
                    receipt["size_bytes"] += 1
                report = knowledge_outputs(rows, [step])["reqtest"]
                self.assertEqual(report["state"], "parsed")
                self.assertEqual({f["admission"] for f in report["citations"]["guide"]}, {status})

    def test_truncated_body_only_reports_independently_verified_fragment(self):
        rows, step = attempt("partial", tail=',"unfinished":')
        report = knowledge_outputs(rows, [step])["reqpartial"]
        self.assertEqual(report["state"], "partial")
        self.assertEqual(report["citations"]["guide"], [{"path": p, "admission": "retained"} for p in (COUNTER, SUPPORT)])

    def test_wrong_request_pointer_cannot_borrow_a_previous_original(self):
        a, sa = attempt("first")
        b, sb = attempt("second")
        response = b[3]
        review = response["content_json"]["payload"]["citation_review"]
        review["original_response_artifact_id"] = a[2]["id"]
        seal(response, response["content_json"])
        self.assertEqual(knowledge_outputs(a + b, [sa, sb])["reqsecond"], {"state": "unverified"})

    def test_original_and_model_response_disagreement_is_visible(self):
        rows, step = attempt("disagree")
        response = rows[3]
        response["content_json"]["payload"]["raw"] = {"choices": []}
        seal(response, response["content_json"])
        self.assertEqual(knowledge_outputs(rows, [step])["reqdisagree"], {"state": "unverified"})

    def test_legacy_output_preserves_visible_citations_without_a_receipt(self):
        rows, step = attempt("old")
        doc, request, original, response, _receipt = rows
        seal(response, {"payload": {"raw": original["content_json"]["raw"], "citation_review": None}})
        report = knowledge_outputs([doc, request, response], [step])["reqold"]
        self.assertEqual(report["content_path"], "$.payload.raw.choices[0].message.content")
        self.assertEqual(report["original_id"], response["id"])
        self.assertEqual({f["admission"] for f in report["citations"]["guide"]}, {"unverified"})
