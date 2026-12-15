"""Regressions for adopted feedback provenance in the saved workbench."""
import unittest

from processing_audit_assessment import (
    BASELINE_CONTEXT,
    feedback_versions,
    recorded_freshness,
    source_run,
)
from processing_audit_detail import outcome


class AssessmentBasisTest(unittest.TestCase):
    def setUp(self):
        self.scope = {"case_id": "case", "tenant_id": "tenant"}
        self.case = {"id": "case", "tenant_id": "tenant", "current_assessment_id": "assessment"}
        self.current = {**self.scope, "id": "assessment"}
        self.run = {**self.scope, "id": "frozen", "kind": "baseline"}
        self.source = {**self.scope, "assessment_id": "assessment", "result_id": "result"}
        self.context = {"schema_version": BASELINE_CONTEXT, "case_id": "case", "tasks": {}}
        self.data = {"cases": [self.case], "case_assessments": [self.current], "case_assessment_sources": [self.source],
                     "runs": [self.run, {**self.run, "id": "later"}], "tasks": [], "task_revisions": [],
                     "artifacts": [{**self.scope, "id": "context", "run_id": "frozen", "kind": "source_snapshot",
                                    "material_state": "complete", "schema_version": BASELINE_CONTEXT,
                                    "captured_at": "2026-01-10T12:00:00Z", "content_json": self.context}],
                     "results": [{**self.scope, "id": "result", "kind": "baseline", "source_run_id": "frozen"}]}

    def task(self, task_id, **changes):
        old = {**self.scope, "task_id": task_id, "id": task_id + "-1", "revision": 1,
               "state": "completed", "result_text": "feedback", "title": task_id}
        new = {**old, "id": task_id + "-2", "revision": 2, **changes}
        self.context["tasks"][task_id] = {"task_id": task_id, "revision": old}
        self.data["tasks"].append({**self.scope, "id": task_id, "current_revision_id": new["id"]})
        self.data["task_revisions"].extend([old, new])
        return old, new

    def test_current_points_to_the_adopted_run_and_ambiguity_is_unverified(self):
        later = {"run_id": "later", "value": {"state": "current", "reasons": []}}
        row = {"run_id": "frozen", "value": {"state": "stale", "reasons": ["scope_changed"]}}
        page = outcome(self.data, {}, [later, row])
        self.assertIn('data-freshness="stale"', page)
        self.assertNotIn("人工反馈已更新", page)
        for records in (None, [later], [row, row], [{"run_id": "frozen", "value": {"state": "current"}}]):
            self.assertEqual(recorded_freshness(records, self.run), ("unverified", []))
        self.data["case_assessment_sources"].append(self.source.copy())
        self.assertIn("无法定位唯一的基础调查来源", outcome(self.data, {}, [later, row]))

    def test_result_and_system_report_sources_must_belong_to_the_case(self):
        self.data["results"][0]["tenant_id"] = "other"
        self.assertIsNone(source_run(self.data, self.case, self.current, [self.source]))
        report = {**self.scope, "id": "report", "run_id": "frozen", "kind": "report_json"}
        self.data["artifacts"].append(report)
        sources = [{**self.scope, "artifact_id": "report"}]
        self.assertIsNone(source_run(self.data, self.case, self.current, sources))
        self.current.update(origin="system", validity="system_only")
        self.assertEqual(source_run(self.data, self.case, self.current, sources), self.run)
        report["case_id"] = "other"
        self.assertIsNone(source_run(self.data, self.case, self.current, sources))

    def test_only_feedback_signature_changes_are_listed(self):
        self.task("unchanged", title="new administrative title")
        old, latest = self.task("corrected", result_scope={"kind": "member"})
        self.assertEqual(feedback_versions(self.data, self.case, self.run, changed=True), ([(old, latest)], False))
        self.data["task_revisions"].remove(old)
        self.assertEqual(feedback_versions(self.data, self.case, self.run, changed=True), ([(old, latest)], False))
        latest["tenant_id"] = "other"
        self.assertEqual(feedback_versions(self.data, self.case, self.run, changed=True), ([], True))

    def test_new_and_reopened_feedback_keep_their_distinct_originals(self):
        _, added = self.task("added")
        self.context["tasks"].pop("added")
        old, reopened = self.task("reopened", state="open", result_text=None)
        self.assertEqual(feedback_versions(self.data, self.case, self.run, changed=True),
                         ([(None, added), (old, reopened)], False))
