"""Exercise the read-only refresh rows with synthetic exported Case artifacts."""

import json
import re
import unittest
from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

from processing_audit_detail import render_case_detail
from processing_audit_memory_data import memory_view
from read_processing_audit_20261106 import digest, encoded
from test_processing_audit_memory_fixture import snapshot


def with_refreshes(
    *, max_model_calls=1, calls=1, embeddings=None, call_plan=None, stages=None
):
    data = snapshot()
    view = memory_view(data)
    from app.socai2.investigation_hindsight import _result
    from app.socai2.investigation_hindsight_contracts import (
        CLAIM_SCHEMA,
        RESULT_SCHEMA,
        RefreshClaim,
        RefreshReply,
    )
    from app.socai2.investigation_hindsight_store import bank_for, refresh_id_for

    case = data["cases"][0]
    case_id, tenant_id = UUID(case["id"]), UUID(case["tenant_id"])
    question = view["questions"][0]
    qid, version = UUID(question["question_id"]), question["version"]
    bank, model = bank_for(tenant_id, case_id, qid)
    actor, now = uuid4(), datetime.now(UTC)

    def save(identity, schema, body):
        raw = encoded(body)
        return {
            "id": str(identity),
            "tenant_id": case["tenant_id"],
            "case_id": case["id"],
            "incident_id": None,
            "alert_id": None,
            "run_id": None,
            "step_id": None,
            "blob_ref": None,
            "kind": "model_request" if schema == CLAIM_SCHEMA else "model_response",
            "schema_version": schema,
            "content_json": body,
            "size_bytes": len(raw),
            "sha256": digest(raw),
            "material_state": "complete",
            "created_by": str(actor),
            "captured_at": now.isoformat(),
        }

    docs = [uuid4().hex for _ in range(3)]
    units = {doc: [uuid4().hex] for doc in docs}
    old_units, parent = {}, None
    for ordinal, active in enumerate((docs[:2], docs[1:]), 1):
        prepared = uuid4()
        refresh = refresh_id_for(case_id, prepared, qid)
        mapping = {
            f"q1.m1.{i}": {"document_id": doc, "role": "observation", "uses": []}
            for i, doc in enumerate(docs, 1)
            if doc in active
        }
        claim = RefreshClaim(
            operation_key=uuid4(),
            prepared_artifact_id=prepared,
            question_id=qid,
            refresh_id=refresh,
            case_id=case_id,
            run_id=question["origin"]["run_id"],
            sequence=view["sequence"],
            scope_revision=1,
            material_digest=digest(encoded(active)),
            version=version,
            ordinal=ordinal,
            actor_id=actor,
            claimed_at=now,
            parent_refresh_id=parent,
            policy_id="offline",
            limits={
                "max_model_calls": max_model_calls,
                "max_total_tokens": 100,
                "max_output_tokens": 50,
                "context_tokens": 100,
                "deadline_seconds": 10,
                "single_model_timeout_seconds": 10,
            },
            bank_id=bank,
            model_id=model,
            previous_units=old_units,
            projection={
                "question_id": qid,
                "version": version,
                "query": question["origin"]["text"],
                "call_plan": call_plan,
                "documents": {
                    item["document_id"]: json.dumps({"ref": ref})
                    for ref, item in mapping.items()
                },
                "mapping": mapping,
            },
        )
        answer = {
            "question": "q1",
            "verdict": "supported",
            "answer": "<visible>&",
            "checks": [
                {"ref": ref, "direction": "support", "reason": uuid4().hex}
                for ref in mapping
            ],
            "change_reason": uuid4().hex,
            "gaps": [],
            "next_step": None,
        }
        reply = RefreshReply(
            execution="returned",
            content=json.dumps(answer) if ordinal == 1 else "<invalid>",
            units={doc: units[doc] for doc in active},
            facts=[units[doc][0] for doc in (active if ordinal == 1 else active[:1])],
            retired=sorted(old_units.keys() - set(active)),
            usage={
                "model_calls": calls,
                "embedding_calls": embeddings,
                "stages": stages,
                "input_tokens": 20,
                "output_tokens": 20,
            },
        )
        result = _result(claim, reply, current=ordinal == 1, completed_at=now)
        data["artifacts"].append(
            save(refresh, CLAIM_SCHEMA, claim.model_dump(mode="json"))
        )
        data["artifacts"].append(
            save(
                uuid5(refresh, RESULT_SCHEMA),
                RESULT_SCHEMA,
                result.model_dump(mode="json"),
            )
        )
        old_units, parent = reply.units, refresh
    return data


def render(data):
    return render_case_detail(key="k", title="t", batch="b", data=data, extras={})


def plan():
    return [
        {
            "stage": stage,
            "purpose": f"<{stage}>",
            "question": f"核查 {stage}？",
            "inputs": ["<input>", "scope"],
            "outputs": ["ref", "<output>"],
        }
        for stage in (
            "embed",
            "search",
            "recall",
            "select",
            "document",
            "synthesis",
            "extract",
        )
    ]


class RefreshPageTest(unittest.TestCase):
    def test_order_receipts_and_escaped_reply_stay_with_the_question(self):
        data = with_refreshes()
        data["artifacts"][-4:] = reversed(data["artifacts"][-4:])
        before = deepcopy(data)
        html = render(data)
        self.assertEqual(data, before)
        first = html.split('id="memory-question-1"')[1].split("</article>")[0]
        second = html.split('id="memory-question-2"')[1].split("</article>")[0]
        self.assertNotIn("data-refresh-status", second)
        self.assertNotIn("data-refresh-plan", first)
        self.assertLess(
            first.index('data-refresh-status="candidate"'),
            first.index('data-refresh-status="history"'),
        )
        for label in (
            "不改正式题答",
            "题版 v",
            "已返回",
            "来源完整",
            "核验通过",
            "返回时通过时效核对",
            "来源不完整",
            "核验未通过",
            "返回时已过期",
            "未引用该字段",
            "答复格式无法解析",
            "插件生成 1/1 次（原限额） · 嵌入次数未知",
            "沿用 0 · 新增 2 · 撤回 0",
            "沿用 1 · 新增 1 · 撤回 1",
            "<details><summary>查看答复原文</summary>",
            "&lt;visible&gt;&amp;",
            "&lt;invalid&gt;",
        ):
            self.assertIn(label, first)
        self.assertNotIn("<invalid>", first)
        for index in range(len(data["artifacts"]) - 4, len(data["artifacts"])):
            self.assertIn(f'href="#artifact-{index}"', first)
            self.assertIn(f'id="artifact-{index}"', html)

    def test_plugin_usage_is_separate_and_preserves_explicit_zero(self):
        data = with_refreshes(max_model_calls=None, calls=3, embeddings=0)
        first = render(data).split('id="memory-question-1"')[1].split("</article>")[0]
        self.assertEqual(
            first.count("插件生成 3 次 · 嵌入 0 次 · 不计入主调查调用次数"), 2
        )
        self.assertNotIn("/None", first)
        self.assertNotIn("原限额", first)

    def test_plan_and_actual_order_are_distinct_and_stay_with_the_question(self):
        stages = ["embed", "search", "embed", "document", "extract"]
        data = with_refreshes(
            max_model_calls=None, calls=3, embeddings=2, call_plan=plan(), stages=stages
        )
        html = render(data)
        first = html.split('id="memory-question-1"')[1].split("</article>")[0]
        second = html.split('id="memory-question-2"')[1].split("</article>")[0]
        self.assertNotIn("data-refresh-plan", second)
        self.assertEqual(
            first.count("插件生成 3 次 · 嵌入 2 次 · 不计入主调查调用次数"), 2
        )
        sections = first.split(
            "<details data-refresh-plan><summary>本轮调用计划</summary>"
        )[1:]
        self.assertEqual(len(sections), 2)
        for section in sections:
            body = section.split("</details>")[0]
            self.assertIn("实际请求顺序", body)
            self.assertEqual(re.findall(r'data-request-stage="(\w+)"', body), stages)
            self.assertEqual(
                re.findall(r'data-plan-stage="(\w+)"', body),
                [step["stage"] for step in plan()],
            )
            self.assertIn("目的　&lt;document&gt;", body)
            self.assertIn("回答的问题　核查 document？", body)
            self.assertIn("输入字段　&lt;input&gt;、scope", body)
            self.assertIn("输出字段　ref、&lt;output&gt;", body)
            self.assertNotIn("<input>", body)
        self.assertIn("请求原件", first)
        self.assertIn("答复原件", first)

    def test_offline_review_is_bound_to_saved_reply_and_does_not_change_it(self):
        data = with_refreshes()
        request, result = data["artifacts"][-4:-2]
        receipt = result["content_json"]["receipt"]
        ref = next(iter(request["content_json"]["projection"]["mapping"]))
        review = {
            "result_sha256": result["sha256"],
            "receipt": {**receipt, "status": "needs_review"},
            "issues": ["historical_direction_conflict:" + ref],
            "historical_comparison": {
                "answer_sequence": request["content_json"]["sequence"] - 1,
                "directions": {ref: "counter"},
            },
        }
        extras = {"receipts": {"hindsight-review": {receipt["refresh_id"]: review}}}

        def page():
            return render_case_detail(key="k", title="t", batch="b", data=data, extras=extras)

        html = page()
        self.assertIn('data-refresh-status="candidate"', html)
        self.assertEqual(html.count('data-offline-status="needs_review"'), 1)
        self.assertIn("此前标注为反证", html)
        self.assertEqual(html.count("插件生成 1/1 次"), 2)
        review["result_sha256"] = "0" * 64
        self.assertNotIn("data-offline-status", page())
        self.assertIn('data-refresh-status="candidate"', page())

    def test_no_steps_are_inferred_from_a_plan_or_usage_counts(self):
        data = with_refreshes(max_model_calls=None, call_plan=plan())
        data["artifacts"].pop()
        first = render(data).split('id="memory-question-1"')[1].split("</article>")[0]
        self.assertEqual(first.count("<strong>实际请求顺序</strong>　未记录"), 2)
        self.assertNotIn("data-request-stage", first)
        self.assertIn("执行未知", first)

    def test_unknown_generation_does_not_hide_confirmed_embedding_count(self):
        data = with_refreshes(max_model_calls=None, calls=None, embeddings=2)
        first = render(data).split('id="memory-question-1"')[1].split("</article>")[0]
        self.assertIn("插件生成次数未知 · 嵌入 2 次 · 不计入主调查调用次数", first)
        self.assertNotIn("插件生成 0 次", first)

    def test_missing_result_keeps_unknown_execution_without_guessing_counts(self):
        data = with_refreshes()
        data["artifacts"].pop()
        last = (
            render(data)
            .split('data-refresh-status="unavailable"')[1]
            .split("</article>")[0]
        )
        for label in (
            "执行未知",
            "未记录完成回执",
            "未核验",
            "答复原件未记录",
            "字段文档变动未核实",
            "插件生成次数未知（当时上限 1 次） · 嵌入次数未知",
        ):
            self.assertIn(label, last)
        self.assertNotIn("沿用", last)
        self.assertNotIn("生成 0/", last)
        self.assertNotIn("查看答复原文", last)

    def test_untrusted_pairs_do_not_hide_the_other_refresh_or_formal_memory(self):
        data = with_refreshes()
        expected = memory_view({**data, "artifacts": data["artifacts"][:-2]})
        for position, key in (
            (-2, "tenant_id"),
            (-1, "case_id"),
            (-1, "sha256"),
            (-2, "created_by"),
        ):
            damaged = deepcopy(data)
            damaged["artifacts"][position][key] = str(uuid4())
            self.assertEqual(memory_view(damaged), expected)
        data["artifacts"].append(deepcopy(data["artifacts"][-1]))
        self.assertEqual(memory_view(data), expected)
