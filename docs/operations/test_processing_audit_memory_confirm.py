"""Replay synthetic candidate confirmations and render their read-only memory rows."""

import unittest
from copy import deepcopy
from uuid import UUID, uuid4

from processing_audit_memory import render_memory
from processing_audit_memory_data import memory_view
from test_processing_audit_memory_data import artifact, uid
from test_processing_audit_memory_fixture import snapshot


def confirmed(kind):
    data = snapshot()
    opened = [
        c["payload"] for c in memory_view(data)["changes"] if c["kind"] == "opened"
    ]
    from app.socai2 import investigation_answer_store as single
    from app.socai2 import investigation_batch_store as batch

    case, actor = data["cases"][0], uid()
    origin, other = opened[:2]
    origin["scope"].update(kind="whole_case", alert_ids=[uid()])
    other["scope"].update(kind="selected_alerts", alert_ids=[uid()])
    question = origin["question_id"]
    rows = data["artifacts"] = []

    def save(payload, owner=question):
        rows.append(artifact(case, len(rows) + 1, [owner], payload, actor))

    save(origin)
    save(other, other["question_id"])
    first = {
        "kind": "answered",
        "question_id": question,
        "answer": "<previous>",
        "verdict": "supported",
        "change_reason": uid(),
        "support": [
            {
                "alert_id": origin["scope"]["alert_ids"][0],
                "material_id": uid(),
                "path": "/raw_json/first",
                "revision": 1,
                "role": "observation",
            }
        ],
        "counter": [],
        "gaps": [],
        "next_step": None,
        "previous_sequence": None,
    }
    save(first)
    prepared = uuid4()
    store, schema = (
        (single, single.REVIEW_SCHEMA)
        if kind == "single"
        else (batch, batch.RESULT_SCHEMA)
    )
    source = store.analysis_id_for(UUID(case["id"]), prepared)
    result = store.artifact_id(source, schema)
    answer = {**first, "answer": "<approved>", "previous_sequence": len(rows)}
    members = []
    run_id = origin["run_id"]
    if kind == "batch":
        run_id = uid()
        added = [
            {"alert_id": uid(), "material_id": uid(), "revision": 1} for _ in range(2)
        ]
        save(
            {
                "kind": "incident_inflow",
                "operation_key": uid(),
                "incident_id": uid(),
                "scope_revision": 2,
                "added": added,
            }
        )
        checks = []
        for i, row in enumerate(added, 1):
            checks.append(
                {
                    "inflow_sequence": len(rows),
                    "alert_id": row["alert_id"],
                    "field": {
                        **row,
                        "path": f"/raw_json/<member-{i}>",
                        "role": "observation",
                    },
                    "finding": "unrelated" if i == 1 else "counter",
                    "reason": f"<human-{i}>",
                }
            )
            members.append(
                {
                    "alert_id": row["alert_id"],
                    "ref": f"q1.m{i}.1",
                    "model_direction": "unknown" if i == 1 else "counter",
                    "model_reason": f"<model-{i}>",
                }
            )
        scope = deepcopy(origin["scope"])
        scope["alert_ids"].extend(row["alert_id"] for row in added)
        answer.update(
            verdict="unresolved",
            gaps=["<gap>"],
            next_step="<next>&",
            counter=[checks[1]["field"]],
            recheck={
                "run_id": run_id,
                "context_artifact_id": uid(),
                "target_question_id": uid(),
                "target_question_path": "$.questions[0]",
                "scope": scope,
                "scope_revision": 2,
                "material_digest": "a" * 64,
                "checks": checks,
            },
        )
    prior = memory_view(data)
    answer["confirmation"] = {
        "source": {"kind": kind, "analysis_id": str(source)},
        "prepared_artifact_id": str(prepared),
        "result_artifact_id": str(result),
        "run_id": run_id,
        "sequence": prior["sequence"],
        "version": prior["questions"][0]["version"],
        "reason": "<confirmed>&",
        "members": members[::-1],
    }
    save(answer)
    return memory_view(data), {str(prepared): (41, {}), str(result): (42, {})}


def render(view, directory):
    return render_memory(
        view,
        invalid=False,
        directory=directory,
        question_links={},
        time_label=str,
        render_scope=lambda _: "",
    )


class ConfirmationPageTest(unittest.TestCase):
    def test_confirmed_origin_follows_the_original_answer_across_assignment_changes(self):
        from test_processing_audit_memory_batches import fixture

        view, directory = confirmed("batch")
        q = view["questions"][0]
        answer = q["current_answer"]
        info = answer["confirmation"]
        data, _ = fixture()
        other = memory_view(data)
        item, = other["batches"][other["questions"][0]["question_id"]]
        item.update(plan_id=info["source"]["analysis_id"], prepared_id=info["prepared_artifact_id"],
                    result_id=info["result_artifact_id"], run_id=info["run_id"],
                    sequence=info["sequence"], version=info["version"])
        item["final"].update(question_id=q["question_id"], version=info["version"])
        item["final"]["answer"].update({k: answer[k] for k in ("verdict", "answer", "change_reason", "gaps", "next_step")})
        unrelated = dict(item, plan_id=uid())
        view["batches"] = {q["question_id"]: [unrelated, item]}
        before = deepcopy(q)
        q["assignment_version"] += 1
        q["assignee_id"] = uid()
        view["sequence"] += 1
        view["changes"].append({
            "kind": "assigned", "sequence": view["sequence"], "recorded_at": "", "artifact_id": uid(),
            "affected_question_ids": [q["question_id"]], "before": [before], "after": [q],
            "payload": {"kind": "assigned", "actor_id": uid(), "assignee_id": q["assignee_id"]},
        })

        def current():
            return render(view, directory).split('id="memory-question-1"')[1].split("</article>")[0]

        html = current()
        self.assertLess(html.index('class="memory-now"'), html.index('class="answer-origin"'))
        self.assertLess(html.index('class="answer-origin"'), html.index('class="analysis-history"'))
        origin = html.split('class="answer-origin"')[1].split("</div>")[0]
        self.assertIn(f'问题版本 v{info["version"]}', origin)
        self.assertIn(f'问题版本 v{before["version"]}', origin)
        self.assertIn(f'href="#memory-change-{answer["sequence"]}"', origin)
        self.assertIn('href="#memory-batch-1-2"', origin)
        self.assertIn('id="memory-batch-1-2"', html)
        self.assertIn("尚无定论", origin)
        for key in ("plan_id", "prepared_id", "result_id", "version", "run_id", "sequence", "freshness"):
            with self.subTest(key=key):
                wrong = "stale" if key == "freshness" else None
                view["batches"][q["question_id"]] = [dict(item, **{key: wrong})]
                self.assertNotIn('href="#memory-batch-', current())
                self.assertIn('data-confirm-position="current"', current())
        view["batches"][q["question_id"]] = [item, item]
        self.assertNotIn('href="#memory-batch-', current())

    def test_single_and_batch_display_confirmation_only_for_original_question(self):
        for kind, origin in (("single", "单包"), ("batch", "分批")):
            with self.subTest(kind=kind):
                view, directory = confirmed(kind)
                before = deepcopy(view)
                html = render(view, directory)
                self.assertEqual(before, view)
                self.assertEqual(html.count("data-candidate-confirmation="), 2)
                self.assertNotIn('href="#memory-batch-', html)
                self.assertIn("单包核查形成候选" if kind == "single" else "未能核对对应的分批核查记录", html)
                other = html.split('id="memory-question-2"')[1].split("</article>")[0]
                self.assertNotIn("data-candidate-confirmation", other)
                self.assertNotIn("插件生成", html)
                for position, anchor in (
                    ("current", 'id="memory-question-1"'),
                    ("change", f'id="memory-change-{view["sequence"]}"'),
                ):
                    marker = f'data-candidate-confirmation="{kind}" data-confirm-position="{position}"'
                    block = (
                        html.split(anchor)[1].split(marker)[1].split("</details>")[0]
                    )
                    for label in (
                        f"人工确认候选 · {origin}",
                        "生成时仅为候选，未自动采用",
                        'href="#artifact-41">取材原件',
                        'href="#artifact-42">候选原件',
                        'href="#memory-change-3"',
                        "人工确认理由",
                        "&lt;confirmed&gt;&amp;",
                    ):
                        self.assertIn(label, block)
                    if kind == "single":
                        self.assertIn('data-confirm-verdict="supported"', block)
                        self.assertNotIn("data-confirm-ref", block)
                    else:
                        self.assertIn('data-confirm-verdict="unresolved"', block)
                        self.assertIn("已确认，仍未决", block)
                        self.assertIn("&lt;gap&gt;", block)
                        self.assertIn("&lt;next&gt;&amp;", block)
                        self.assertIn('href="#memory-change-4"', block)
                        for i in (1, 2):
                            entry = block.split(f'data-confirm-ref="q1.m{i}.1"')[
                                1
                            ].split("data-confirm-ref")[0]
                            for label in (
                                f"&lt;member-{i}&gt;",
                                f"&lt;model-{i}&gt;",
                                f"&lt;human-{i}&gt;",
                            ):
                                self.assertIn(label, entry)
                        self.assertIn(
                            'data-model-direction="unknown" data-human-finding="unrelated"',
                            block,
                        )
                        self.assertIn("模型原判断 · 无法判断", block)
                        self.assertIn("人工独立核查 · 无关", block)

    def test_old_answer_and_missing_confirmation_sources_are_not_inferred(self):
        self.assertNotIn(
            "data-candidate-confirmation", render(memory_view(snapshot()), {})
        )
        view, _ = confirmed("batch")
        view["questions"][0]["current_answer"]["confirmation"]["members"].pop()
        current = (
            render(view, {}).split('id="memory-question-1"')[1].split("</article>")[0]
        )
        self.assertIn("候选原件未记录", current)
        self.assertIn("确认记录无法逐项核对", current)
        self.assertNotIn("data-human-finding", current)
