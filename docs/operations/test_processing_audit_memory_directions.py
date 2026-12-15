"""Direct HTML checks for a saved human answer with disputed field directions."""

import unittest
from copy import deepcopy
from uuid import UUID, uuid5

from processing_audit_memory import render_memory
from processing_audit_memory_data import memory_view
from test_processing_audit_memory_data import artifact, uid
from test_processing_audit_memory_fixture import snapshot


def reviewed_view(kind):
    data = snapshot()
    case, actor = data["cases"][0], uid()
    opened = [
        c["payload"] for c in memory_view(data)["changes"] if c["kind"] == "opened"
    ]
    data["artifacts"] = [
        artifact(case, index, [p["question_id"]], p, actor)
        for index, p in enumerate(opened, 1)
    ]
    question = opened[0]["question_id"]
    observation = {
        "alert_id": opened[0]["scope"]["alert_ids"][0],
        "role": "observation",
        "revision": 1,
        "material_id": uid(),
    }
    positive = {**observation, "path": "/raw_json/<positive>"}
    negative = {**observation, "path": "/raw_json/<negative>"}
    first = {
        "kind": "answered",
        "question_id": question,
        "verdict": "supported",
        "answer": "<prior>",
        "change_reason": uid(),
        "support": [positive],
        "counter": [negative],
        "previous_sequence": None,
        "gaps": [],
        "next_step": None,
    }
    prior = len(opened) + 1
    data["artifacts"].append(artifact(case, prior, [question], first, actor))
    previous = memory_view(data)
    from app.socai2.investigation_answer_store import (
        REVIEW_SCHEMA,
        analysis_id_for,
        followup_id_for,
    )
    from app.socai2.investigation_hindsight_contracts import RESULT_SCHEMA
    from app.socai2.investigation_hindsight_store import refresh_id_for

    case_id, prepared = UUID(case["id"]), UUID(uid())
    source = (
        followup_id_for(case_id, analysis_id_for(case_id, prepared))
        if kind == "followup"
        else refresh_id_for(case_id, prepared, UUID(question))
    )
    result = uuid5(source, REVIEW_SCHEMA if kind == "followup" else RESULT_SCHEMA)
    basis = {
        "source": {"kind": kind, "source_id": str(source)},
        "question_id": question,
        "sequence": prior,
        "version": previous["questions"][0]["version"],
        "prepared_artifact_id": str(prepared),
        "result_artifact_id": str(result),
        "prior_answer_sequence": prior,
        "items": [
            {
                "ref": "q1.m1.1",
                "field": positive,
                "prior_direction": "support",
                "model_direction": "counter",
                "model_reason": "<model-one>",
            },
            {
                "ref": "q1.m1.2",
                "field": negative,
                "prior_direction": "counter",
                "model_direction": "support",
                "model_reason": "<model-two>",
            },
        ],
    }
    revised = {
        **first,
        "answer": "<revised>",
        "verdict": "unresolved",
        "support": [],
        "counter": [],
        "previous_sequence": prior,
        "gaps": [uid()],
        "next_step": "<next>&",
        "direction_review": {
            "basis": basis,
            "decisions": [
                {"ref": "q1.m1.2", "direction": "context", "reason": "<human-two>"},
                {"ref": "q1.m1.1", "direction": "unknown", "reason": "<human-one>"},
            ],
        },
    }
    data["artifacts"].append(artifact(case, prior + 1, [question], revised, actor))
    return memory_view(data), str(result), prior


def render(view, result_id=None):
    return render_memory(
        view,
        invalid=False,
        directory={result_id: (41, {})} if result_id else {},
        question_links={},
        time_label=str,
        render_scope=lambda _: "",
    )


class DirectionReviewPageTest(unittest.TestCase):
    def test_source_prior_and_pairing_by_ref_in_both_locations(self):
        for kind, title in (("followup", "模型补核"), ("refresh", "Hindsight 刷新")):
            with self.subTest(kind=kind):
                view, result_id, prior = reviewed_view(kind)
                before = deepcopy(view)
                html = render(view, result_id)
                self.assertEqual(view, before)
                self.assertEqual(html.count("data-direction-review="), 2)
                self.assertNotIn(
                    "data-direction-review",
                    html.split('id="memory-question-2"')[1].split("</article>")[0],
                )
                for position, anchor in (
                    ("current", 'id="memory-question-1"'),
                    ("change", f'id="memory-change-{prior + 1}"'),
                ):
                    body = (
                        html.split(anchor)[1]
                        .split(
                            f'<details data-direction-review="{kind}" data-review-position="{position}">'
                        )[1]
                        .split("</details>")[0]
                    )
                    self.assertIn(f"人工方向复核 · {title}", body)
                    self.assertIn('href="#artifact-41">查看来源原件', body)
                    self.assertIn(f'href="#memory-change-{prior}"', body)
                    self.assertIn("&lt;prior&gt;", body)
                    self.assertIn("未决下一步", body)
                    self.assertIn("&lt;next&gt;&amp;", body)
                    one, two = body.split("data-direction-ref=")[1:]
                    self.assertIn('data-prior-direction="support"', one)
                    self.assertIn('data-model-direction="counter"', one)
                    self.assertIn('data-human-direction="unknown"', one)
                    self.assertIn("/raw_json/&lt;positive&gt;", one)
                    self.assertIn("&lt;model-one&gt;", one)
                    self.assertIn("&lt;human-one&gt;", one)
                    self.assertNotIn("&lt;human-two&gt;", one)
                    self.assertIn("人工判断 · 背景", two)
                    self.assertIn("/raw_json/&lt;negative&gt;", two)
                    self.assertIn("&lt;model-two&gt;", two)
                    self.assertIn("&lt;human-two&gt;", two)

    def test_no_inferred_original_or_unmatched_human_decision(self):
        view, _, _ = reviewed_view("refresh")
        self.assertIn("查看来源原件未记录", render(view))
        review = view["questions"][0]["current_answer"]["direction_review"]
        review["decisions"].pop()
        first = render(view).split('id="memory-question-1"')[1].split("</article>")[0]
        self.assertIn("人工方向复核记录无法逐项核对", first)
        self.assertNotIn("data-human-direction", first)
        self.assertNotIn("data-direction-review", render(memory_view(snapshot())))
