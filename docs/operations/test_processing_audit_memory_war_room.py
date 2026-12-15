"""Compare the 4177 War Room to the committed projection, from synthetic memory only."""

import re
import unittest
from html import escape

from processing_audit_memory import _owner_labels
from processing_audit_memory_data import memory_view
from test_processing_audit_memory import page
from test_processing_audit_memory_fixture import snapshot


def room_page(data):
    html = page(data)
    room = html.split('id="memory-war-room"', 1)[1].split("</section>", 1)[0]
    return html, room


def card(room, number):
    return room.split(f'data-war-question="{number}"', 1)[1].split("</article>", 1)[0]


class WarRoomPageTest(unittest.TestCase):
    def test_current_owners_comparison_counts_and_evidence_match_saved_memory(self):
        data = snapshot()
        view = memory_view(data)
        projection = view["war_room"]
        html, room = room_page(data)
        self.assertLess(
            html.index('id="memory-war-room"'), html.index('id="memory-changes"')
        )
        self.assertIn('href="#memory-war-room"', html)
        self.assertIn('name="war-filter" value="all" checked', room)
        self.assertIn('name="war-filter" value="changed"', room)
        self.assertIn(f'data-since-sequence="{projection["since_sequence"]}"', room)
        self.assertIn(f'data-sequence="{projection["sequence"]}"', room)
        for key, count in projection["counts"].items():
            self.assertIn(f'data-war-count="{key}">{count}<', room)
        self.assertEqual(room.count("data-war-change="), len(projection["changes"]))
        for change in projection["changes"]:
            self.assertIn(
                f'data-war-change="{change["sequence"]}" data-war-kind="{change["kind"]}"',
                room,
            )
        owners = _owner_labels(view["changes"])
        for index, question in enumerate(projection["questions"], 1):
            body = card(room, index)
            now = question["current"]
            self.assertIn(f'data-war-status="{now["status"]}"', body)
            self.assertIn(
                f'data-war-unassigned="{str(now["assignee_id"] is None).lower()}"', body
            )
            self.assertIn(
                f'data-war-changed="{str(bool(question["change_sequences"])).lower()}"',
                body,
            )
            self.assertIn(
                f'data-war-action="{str(question["action_required"]).lower()}"', body
            )
            self.assertIn(f'href="#memory-question-{index}"', body)
            self.assertIn(escape(question["text"]), body)
            if now["assignee_id"]:
                self.assertIn(owners[now["assignee_id"]], body)
            else:
                self.assertIn("未分派", body)
        self.assertIn('data-war-kind="assigned"', room)
        self.assertIn('data-war-kind="incident_inflow"', room)
        self.assertIn('data-war-counter="1"', card(room, 1))
        self.assertIn("data-war-answer", card(room, 1))
        self.assertIn("data-war-previous", card(room, 1))
        self.assertNotRegex(room, r"[0-9a-f]{8}-[0-9a-f]{4}-")
        for ref in re.findall(r'href="#(memory-[a-z0-9-]+)"', room):
            self.assertEqual(html.count(f'id="{ref}"'), 1)

    def test_new_alert_shared_by_two_questions_pauses_old_answers(self):
        data = snapshot()
        projection = memory_view(data)["war_room"]
        inflow = next(
            c for c in projection["changes"] if c["kind"] == "incident_inflow"
        )
        data["artifacts"] = data["artifacts"][: inflow["sequence"]]
        _, room = room_page(data)
        self.assertIn(f'data-war-count="added_alerts">{inflow["added_count"]}<', room)
        self.assertEqual(room.count('data-war-kind="incident_inflow"'), 1)
        for n in (1, 2):
            row = card(room, n)
            self.assertIn('data-war-action="true"', row)
            self.assertIn(f'href="#memory-change-{inflow["sequence"]}">新告警待核', row)
            self.assertIn("data-war-previous", row)
            self.assertNotIn("data-war-counter", row)
            self.assertNotIn("data-war-answer", row)
        self.assertIn("换版待核", card(room, 1))

    def test_no_questions_and_no_memory_are_distinct(self):
        data = snapshot()
        data["artifacts"] = data["artifacts"][:1]
        _, room = room_page(data)
        self.assertIn('data-war-count="total">0<', room)
        self.assertIn("未影响已登记问题", room)
        self.assertNotIn("data-war-question", room)
        self.assertNotIn('href="#memory-change-0"', room)
        data["artifacts"] = []
        html = page(data)
        self.assertNotIn('id="memory-war-room"', html)
        self.assertNotIn('href="#memory-war-room"', html)
