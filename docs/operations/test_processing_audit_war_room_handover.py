"""Verify the read-only handover against the frozen memory projection."""

import re
import unittest
from html import escape

from processing_audit_memory import KINDS, _owner_labels
from processing_audit_memory_data import memory_view
from processing_audit_war_room import render_war_room
from test_processing_audit_memory_fixture import snapshot
from test_processing_audit_memory_war_room import room_page


def render(view):
    return render_war_room(
        view["war_room"],
        numbers={q["question_id"]: i for i, q in enumerate(view["questions"], 1)},
        owners=_owner_labels(view["changes"]),
        kinds=KINDS,
        time_label=str,
    )


def panels(html):
    before, rest = html.split("data-war-progress>", 1)[1].split(
        "data-war-next-list>", 1
    )
    todo, owners = rest.split("data-war-assignments>", 1)
    return before, todo, owners.split('class="war-counts"', 1)[0]


class HandoverTest(unittest.TestCase):
    def test_same_snapshot_references_and_presented_order(self):
        data = snapshot()
        view = memory_view(data)
        room = view["war_room"]
        index = room["handover"]
        html, block = room_page(data)
        progress, todo, assignments = panels(block)
        for part, key in (
            (progress, "progress_sequences"),
            (assignments, "assignment_sequences"),
        ):
            seqs = index[key]
            self.assertTrue(seqs)
            self.assertEqual(
                re.findall(r'data-war-entry="(\d+)"', part),
                [str(n) for n in [seqs[-1], *seqs[:-1]]],
            )
            if len(seqs) > 1:
                self.assertIn(f" · {len(seqs) - 1}</summary>", part)
        numbers = {q["question_id"]: i for i, q in enumerate(view["questions"], 1)}
        self.assertEqual(
            re.findall(r'data-war-followup="(\d+)"', todo),
            [str(numbers[qid]) for qid in index["followup_question_ids"]],
        )
        for qid in index["affected_question_ids"]:
            self.assertIn(f'href="#memory-question-{numbers[qid]}"', progress)
        self.assertIn('href="#case-path"', block)
        self.assertIn('href="#case-results"', block)
        for ref in re.findall(r'href="#([a-z0-9-]+)"', block):
            self.assertEqual(html.count(f'id="{ref}"'), 1)
        self.assertIn("方向相同", progress)
        self.assertNotIn("未变", progress)

    def test_multi_question_inflow_suspended_answers_and_missing_next_step(self):
        data = snapshot()
        inflow = next(
            c
            for c in memory_view(data)["war_room"]["changes"]
            if c["kind"] == "incident_inflow"
        )
        data["artifacts"] = data["artifacts"][: inflow["sequence"]]
        _, block = room_page(data)
        progress, todo, _ = panels(block)
        self.assertEqual(progress.count(f'data-war-entry="{inflow["sequence"]}"'), 1)
        for n in (1, 2):
            self.assertIn(f'href="#memory-question-{n}"', progress)
            self.assertIn(f'data-war-followup="{n}"', todo)
        self.assertIn("待复核", todo)
        self.assertNotIn("#memory-basis-", todo)
        self.assertNotIn("data-war-current", todo)
        self.assertIn("未记录下一步", todo)
        self.assertIn("其余待跟进问题 · 1", todo)

    def test_first_same_and_changed_direction_link_to_previous_answer_outside_interval(
        self,
    ):
        view = memory_view(snapshot())
        room = view["war_room"]
        change = next(c for c in room["changes"] if c["answer_change"])
        answer = change["answer_change"]
        previous = answer["previous_answer_sequence"]
        self.assertLessEqual(previous, room["since_sequence"])
        prior_link = f'href="#memory-change-{previous}">上次答复'
        progress, _, _ = panels(render(view))
        self.assertIn(prior_link, progress)
        self.assertIn("方向相同", progress)
        answer.update(
            comparison="changed_verdict",
            previous_verdict="supported",
            verdict="unresolved",
        )
        progress, _, _ = panels(render(view))
        self.assertIn(prior_link, progress)
        self.assertIn("方向改变", progress)
        self.assertIn("支持 → 尚无定论", progress)
        answer.update(
            comparison="first", previous_answer_sequence=None, previous_verdict=None
        )
        progress, _, _ = panels(render(view))
        self.assertIn("首次答复 · 尚无定论", progress)
        self.assertNotIn("上次答复", progress)

    def test_only_assignments_then_empty_interval_preserves_outstanding_work(self):
        view = memory_view(snapshot())
        room = view["war_room"]
        index = room["handover"]
        room["changes"] = [c for c in room["changes"] if c["kind"] == "assigned"]
        index.update(progress_sequences=[], affected_question_ids=[])
        for q in room["questions"]:
            q["change_sequences"] = [
                s for s in q["change_sequences"] if s in index["assignment_sequences"]
            ]
        progress, todo, assignments = panels(render(view))
        self.assertIn("本段无新增调查进展", progress)
        self.assertNotIn("data-war-entry", progress)
        self.assertIn("分派", assignments)
        self.assertIn("data-war-entry", assignments)
        self.assertIn("data-war-followup", todo)
        room.update(changes=[], since_sequence=room["sequence"])
        index["assignment_sequences"] = []
        for q in room["questions"]:
            q["change_sequences"] = []
        empty, followup, owners = panels(render(view))
        self.assertEqual(progress, empty)
        self.assertEqual(todo, followup)
        self.assertIn("本段无分派变化", owners)

    def test_followup_obeys_projected_order_links_current_basis_and_escapes_notes(self):
        view = memory_view(snapshot())
        room = view["war_room"]
        q = next(q for q in room["questions"] if q["current"]["answer_sequence"])
        q.update(
            action_required=True,
            pending_reasons=["<pending>"],
            disputed=["<review>"],
            next_step="<next>",
        )
        room["handover"]["followup_question_ids"] = [
            x["question_id"] for x in reversed(room["questions"])
        ]
        room["changes"][-1]["reason"] = "<reason>"
        block = render(view)
        _, todo, _ = panels(block)
        self.assertLess(
            todo.index('data-war-followup="2"'), todo.index('data-war-followup="1"')
        )
        self.assertIn(f'href="#memory-basis-{q["current"]["answer_sequence"]}"', todo)
        self.assertIn(f'href="#memory-change-{q["current"]["answer_sequence"]}"', todo)
        self.assertIn(escape(q["current"]["answer"]), todo)
        self.assertIn(f"{len(q['counter'])} 条反证", todo)
        for raw in ("<pending>", "<review>", "<next>", "<reason>"):
            self.assertIn(escape(raw), block)
            self.assertNotIn(raw, block)

    def test_no_questions_and_unaffected_entry(self):
        data = snapshot()
        data["artifacts"] = data["artifacts"][:1]
        _, block = room_page(data)
        progress, todo, _ = panels(block)
        self.assertIn("未影响已登记问题", progress)
        self.assertNotIn("#memory-question-", progress)
        self.assertIn("当前没有待跟进的题目", todo)
        self.assertNotIn("data-war-followup", todo)

    def test_legacy_projection_keeps_counts_questions_and_archive(self):
        view = memory_view(snapshot())
        room = view["war_room"]
        del room["handover"]
        for change in room["changes"]:
            del change["answer_change"]
        html = render(view)
        self.assertNotIn("data-war-handover", html)
        self.assertNotIn("方向相同", html)
        self.assertIn("比较起点", html)
        self.assertIn("data-war-count", html)
        self.assertIn('name="war-filter"', html)
        self.assertEqual(html.count("data-war-question="), len(room["questions"]))
        self.assertEqual(html.count("data-war-change="), len(room["changes"]))
