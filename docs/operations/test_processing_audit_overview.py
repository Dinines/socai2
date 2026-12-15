"""Scoped checks for the six business steps in a generated Case detail."""

import unittest

from processing_audit_detail import render_case_detail


def detail(**tables):
    data = {"cases": [{"id": "case"}], **tables}
    return render_case_detail(key="", title="", batch="", data=data, extras={})


class CaseOverviewTest(unittest.TestCase):
    def test_missing_is_explicit_and_design_precedes_execution(self):
        page = detail()
        design, saved = page.split("<h3>本案记录</h3>")
        self.assertLess(design.index("01 接收与辨重"), design.index("04 办理分流"))
        self.assertLess(design.index("04 办理分流"), design.index("06 处置与结案"))
        trace = saved.split("</section>")[0]
        for absent in ("分诊未记录", "诊断未记录", "调查未记录", "处置关联未记录", "状态未记录"):
            self.assertIn(absent, trace)
        self.assertNotIn("已完成", trace)
        self.assertIn('id="flow-map"', saved)

    def test_run_links_and_evidence_are_scoped_and_delivery_is_not_closure(self):
        page = detail(
            alerts=[{"id": "a"}],
            incidents=[{"id": "i"}],
            incident_alerts=[{"incident_id": "i", "alert_id": "a"}],
            case_incidents=[{"case_id": "case", "incident_id": "i"}],
            response_links=[{"case_id": "other"}],
            runs=[
                {"id": "r1", "kind": "alert_basic", "alert_id": "a", "state": "failed"},
                {"id": "r2", "kind": "incident_diagnosis", "incident_id": "i", "state": "cancelled"},
                {"id": "r3", "kind": "baseline", "case_id": "case", "state": "completed"},
                {"id": "r4", "kind": "incident_diagnosis", "incident_id": "other", "state": "completed"},
            ],
            run_steps=[{
                "id": "s", "run_id": "r3", "stage_code": "C6", "kind": "stage", "seq": 1,
                "state": "skipped", "name": "closing", "input_artifact_id": "input", "output_artifact_id": "output",
            }],
            artifacts=[{"id": name, "kind": "source_snapshot", "run_id": "r3"} for name in ("input", "output")],
        )
        trace = page.split("<h3>本案记录</h3>")[1].split("</section>")[0]
        self.assertIn("成员关系 1 条", trace)
        self.assertIn("分诊 · 失败</a> · 步骤未记录", trace)
        self.assertIn("诊断 · 已取消", trace)
        self.assertNotIn("诊断 · 已完成", trace)
        self.assertIn('href="#run-2" data-path-run>调查 · 已完成</a> · 1 条步骤', trace)
        self.assertIn("处置关联未记录", trace)
        self.assertNotIn("已结案", trace)
        self.assertIn('data-path-target="run-2"', page)
        self.assertIn("C6 最终交付 · 已跳过", page)
        for target in ("step-0", "artifact-0", "artifact-1"):
            self.assertIn(f'id="{target}"', page)
            self.assertIn(f'href="#{target}"', page)
