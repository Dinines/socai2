"""A supplement belongs to one question and cannot change its adopted answer."""

import unittest
from copy import deepcopy
from uuid import UUID, uuid4

from processing_audit_detail import render_case_detail
from processing_audit_memory_data import memory_view
from read_processing_audit_20261106 import digest, encoded
from test_processing_audit_memory_fixture import snapshot


def supplement():
    data = snapshot()
    view = memory_view(data)
    from app.socai2.investigation_answer_store import (
        KINDS,
        REQUEST_SCHEMA,
        RESPONSE_SCHEMA,
        REVIEW_SCHEMA,
        analysis_id_for,
        artifact_id,
        followup_id_for,
    )

    case = data["cases"][0]
    q = view["questions"][0]
    case_id, prepared = UUID(case["id"]), uuid4()
    parent = analysis_id_for(case_id, prepared)
    child = followup_id_for(case_id, parent)

    def save(identity, schema, **values):
        content = {"analysis_id": str(identity), **values}
        raw = encoded(content)
        data["artifacts"].append(
            {
                "id": str(artifact_id(identity, schema)),
                "case_id": case["id"],
                "tenant_id": case["tenant_id"],
                "kind": KINDS[schema],
                "schema_version": schema,
                "material_state": "complete",
                "content_json": content,
                "size_bytes": len(raw),
                "sha256": digest(raw),
            }
        )

    claim = {
        "prepared_artifact_id": str(prepared),
        "run_id": q["origin"]["run_id"],
        "sequence": view["sequence"],
        "mapping": {
            "f1": {"question": "q1", "path": "/<field>", "uses": ["checked_counter"]},
            "f2": {"question": "q1", "path": "/other", "uses": []},
        },
    }
    question = {
        "question": "q1",
        "question_id": q["question_id"],
        "version": q["version"],
        "status": "rejected",
        "answer": None,
        "issues": ["direction_conflict:f1", "missing_check:f2"],
    }
    # The model agrees with its first answer but still contradicts the case.
    check = {"ref": "f1", "direction": "support"}
    changes = [
        {
            "question": "q1",
            "ref": "f1",
            "issue": "direction_conflict",
            "before": {**check, "reason": "<first>"},
            "after": {**check, "reason": "<second>&"},
            "status": "disputed",
        },
        {
            "question": "q1",
            "ref": "f2",
            "issue": "missing_check",
            "before": None,
            "after": None,
            "status": "missing",
        },
    ]
    save(parent, REQUEST_SCHEMA, **claim)
    save(parent, RESPONSE_SCHEMA, response={})
    save(parent, REVIEW_SCHEMA, questions=[question])
    save(child, REQUEST_SCHEMA, parent_analysis_id=str(parent), **claim)
    save(child, RESPONSE_SCHEMA, response={})
    save(child, REVIEW_SCHEMA, questions=[question], changes=changes, freshness="stale")
    return data


class FollowupPageTest(unittest.TestCase):
    def test_reasons_direction_and_links_are_local_to_the_correct_question(self):
        data = supplement()
        before = deepcopy(data)
        html = render_case_detail(key="k", title="t", batch="b", data=data, extras={})
        self.assertEqual(data, before)
        first = html.split('id="memory-question-1"')[1].split("</article>")[0]
        second = html.split('id="memory-question-2"')[1].split("</article>")[0]
        self.assertNotIn("data-followup-status", second)
        self.assertIn('data-followup-status="disputed"', first)
        self.assertIn('data-followup-status="missing"', first)
        self.assertNotIn('data-followup-status="checked"', first)
        for label in (
            "当时题版",
            "题级核验未通过",
            "/&lt;field&gt;",
            "返回时已过期，仅留历史",
            "未自动采用",
            "案内既有方向　反证",
            "异议未解决",
            "补核前 · 支持",
            "补核后 · 支持",
            "&lt;first&gt;",
            "&lt;second&gt;&amp;",
        ):
            self.assertIn(label, first)
        self.assertNotIn("<second>", first)
        for index in (len(data["artifacts"]) - 4, len(data["artifacts"]) - 1):
            self.assertIn(f'href="#artifact-{index}"', first)
            self.assertIn(f'id="artifact-{index}"', html)

    def test_incomplete_cross_case_or_corrupt_records_do_not_replace_memory(self):
        data = supplement()
        expected = memory_view({**data, "artifacts": data["artifacts"][:-6]})
        for index, update in ((-4, {"case_id": str(uuid4())}), (-1, {"sha256": ""})):
            damaged = deepcopy(data)
            damaged["artifacts"][index].update(update)
            self.assertEqual(memory_view(damaged), expected)
        self.assertEqual(
            memory_view({**data, "artifacts": data["artifacts"][:-1]}), expected
        )
