"""Exercise the real projection, HTML generation and the saved audit directory."""

import re
import tempfile
import unittest
from html import escape
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4, uuid5

from processing_audit_detail import render_case_detail
from processing_audit_memory_data import memory_view
from test_processing_audit_memory_data import artifact
from test_processing_audit_memory_fixture import snapshot
from update_processing_audit import existing, update


def page(data):
    return render_case_detail(key="key", title="title", batch="batch", data=data, extras={})


def with_steps(data):
    case = data["cases"][0]
    owner = {"tenant_id": case["tenant_id"], "case_id": case["id"]}
    rid, sid, source, target = (str(uuid4()) for _ in range(4))
    data["runs"].append({**owner, "kind": "baseline", "id": rid, "state": "failed"})
    data["run_steps"].append({
        "id": sid, "tenant_id": case["tenant_id"], "run_id": rid, "seq": 1, "kind": "stage",
        "stage_code": "C2", "name": "step", "state": "failed", "input_artifact_id": source,
        "output_artifact_id": target,
    })
    for identity in (source, target):
        data["artifacts"].append({
            **owner, "run_id": rid, "step_id": sid, "kind": "source_snapshot",
            "id": identity, "content_json": {"id": identity},
        })
    return data


class MemoryPageTest(unittest.TestCase):
    def test_manual_question_and_followup_have_no_catalog_origin(self):
        case = {"id": str(uuid4()), "tenant_id": str(uuid4())}
        actor = str(uuid4())
        rows = []
        parent = None
        for kind in ("manual", "followup"):
            key = str(uuid4())
            qid = str(uuid5(UUID(case["id"]), f"war-room-question:{key}"))
            opened = {
                "kind": "opened", "question_id": qid, "source_kind": kind,
                "operation_key": key, "first_assignee_id": actor,
                "parent_question_id": parent, "parent_version": 1 if parent else None,
                "run_id": None, "context_artifact_id": None, "question_key": None,
                "source_path": None, "scope": None, "evidence_requirements": [],
                "text": kind, "proposition": kind,
            }
            rows.append(artifact(case, len(rows) + 1, [qid], opened, actor))
            rows.append(artifact(case, len(rows) + 1, [qid], {
                "kind": "assigned", "question_id": qid, "assignee_id": actor,
            }, actor))
            parent = qid
        body = page({"cases": [case], "runs": [], "run_steps": [], "artifacts": rows})
        current, history = body.split('id="memory-current"', 1)[1].split('id="memory-history"', 1)
        for area in (current, history):
            self.assertIn("人工自由提问", area)
            self.assertIn('人工追问 · <a href="#memory-question-1">原题 1</a> · 发起时题版 v1', area)
            self.assertNotIn("来源未核对", area)
            self.assertNotIn("查看该轮原题", area)
        self.assertNotIn("原题范围", current)
        self.assertNotIn(f"{qid} · {qid}", current)

    def test_legacy_catalog_question_keeps_the_frozen_origin_and_scope(self):
        data = snapshot()
        origin = memory_view(data)["questions"][0]["origin"]
        body = page(data)
        self.assertIn(f'来源未核对 · 轮次 {origin["run_id"]} · 工件 {origin["context_artifact_id"]}', body)
        self.assertIn("原题范围", body)
        self.assertNotIn("人工自由提问", body)

    def test_every_saved_prefix_and_question_links(self):
        data = snapshot()
        for i in range(1, len(data["artifacts"]) + 1):
            partial = {**data, "artifacts": list(reversed(data["artifacts"][:i]))}
            view = memory_view(partial)
            body = page(partial)
            latest = body.split('id="memory-changes"', 1)[1].split("</section>", 1)[0]
            self.assertIn(f'id="memory-change-{i}"', latest)
            self.assertIn('href="#artifact-0"', latest)
            self.assertEqual(latest.count('class="memory-pair"'), len(view["changes"][-1]["affected_question_ids"]))
            self.assertEqual(body.count("data-memory-kind="), i)
            for ref in re.findall(r'href="#(memory-[a-z0-9-]+)"', body):
                self.assertEqual(body.count(f'id="{ref}"'), 1)
            if not view["questions"]:
                self.assertIn("本次没有记录受影响的问题", latest)
            current = body.split('id="memory-current"', 1)[1].split("</section>", 1)[0]
            if view["changes"][-1]["kind"] == "opened":
                self.assertIn(f"<summary>#{i} · 新增调查问题 · ", latest)
                self.assertIn("此前未记录这个问题", latest)
                self.assertIn(f'href="#memory-change-{i}">#{i} 新增调查问题</a>', current)
            for field, label in (("pending_revision_fields", "待核原字段"), ("paused_fields", "暂停使用")):
                self.assertEqual(label in current, any(q[field] for q in view["questions"]))
            for number, question in enumerate(view["questions"], 1):
                card = current.split(f'id="memory-question-{number}"', 1)[1].split("</article>", 1)[0]
                previous = question["previous_answer_sequences"]
                if question["applicability"] == "needs_review" and previous:
                    seq = previous[-1]
                    self.assertIn(f'当前无有效回答　<a href="#memory-change-{seq}">查看上次回答 #{seq}</a>', card)
                else:
                    self.assertNotIn("查看上次回答", card)
            preview, basis = latest.split(f'<details class="memory-basis" id="memory-basis-{i}">')
            self.assertIn("核查依据与来源", basis)
            self.assertIn("变化原件", preview)
            if view["changes"][-1]["kind"] == "incident_inflow":
                for fragment in (preview, basis):
                    self.assertIn("调查范围", fragment)
                    self.assertNotIn("事件范围", fragment)
                for member in view["changes"][-1]["payload"]["added"]:
                    self.assertNotIn(member["alert_id"], preview)
                    self.assertIn(member["alert_id"], basis)
        self.assertIn("已核新告警与替代版", body)
        self.assertIn("复核后回答", body)
        self.assertIn("更正原因", body)
        self.assertIn("分派给", latest)
        for q in view["questions"]:
            for item in q["checked_members"] + q["checked_replacements"]:
                self.assertIn(escape(item["reason"]), body)
                self.assertIn(escape(item["field"]["path"]), body)
        self.assertNotIn("接手", body)

    def test_compare_by_question_id_and_escape_text(self):
        data = snapshot()
        view = memory_view(data)
        change = next(c for c in view["changes"] if len(c["affected_question_ids"]) > 1)
        change["before"].reverse()
        for row in change["before"] + change["after"]:
            row["next_step"] = "<" + row["question_id"] + ">"
        with patch("processing_audit_detail.memory_view", return_value=view):
            body = page(data)
        pair = body.split(f'id="memory-change-{change["sequence"]}"', 1)[1].split("</details>", 1)[0]
        for qid, block in zip(change["affected_question_ids"], pair.split('class="memory-pair">')[1:], strict=True):
            self.assertEqual(block.count(escape(f"<{qid}>")), 2)
            self.assertNotIn(f"<{qid}>", block)

    def test_missing_and_corrupt_memory_keep_run_inputs_and_outputs(self):
        data = snapshot()
        data["artifacts"][0]["sha256"] = "0" * 64
        for originals, expected in (([], "未记录调查记忆"), (data["artifacts"], "调查记忆无法核对")):
            body = page(with_steps({**data, "runs": [], "run_steps": [], "artifacts": list(originals)}))
            self.assertIn(expected, body)
            self.assertNotIn('id="memory-current"', body)
            self.assertNotIn("Invalid investigation memory history", body)
            self.assertIn('href="#step-0"', body)
            for i in range(len(originals), len(originals) + 2):
                self.assertIn(f'data-target="artifact-{i}"', body)
                self.assertIn(f'id="artifact-{i}"', body)

    def test_separate_batch_roundtrip_keeps_old_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = root / "site"
            index = site / "index.html"
            data = snapshot()

            def load(folder):
                selected = data if folder.name == "new" else {**data, "artifacts": []}
                yield folder.name, "key", data["cases"][0]["id"], "title", selected, {}

            self.assertEqual(update([root / "old"], site, load_cases=load), (1, 1))
            old = next(iter(existing(index).values()))
            original = (site / old["detail"]).read_bytes()
            self.assertEqual(update([root / "new"], site, load_cases=load), (1, 2))
            records = existing(index)
            self.assertEqual(records[old["id"]], old)
            self.assertEqual(original, (site / old["detail"]).read_bytes())
            new = next(r for r in records.values() if r["batch"] == "new")
            self.assertIn('id="memory-current"', (site / new["detail"]).read_text())
            self.assertIn('data-section="case-path"', index.read_text())
