"""Render synthetic, decoded batch records. No database, model or SDK is required."""

import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from processing_audit_memory import render_memory
from processing_audit_memory_data import memory_view
from test_processing_audit_memory_fixture import snapshot


def fixture(*, interrupted=False, rejected=False, stale=False, recheck_reason=None):
    data = snapshot()
    view = memory_view(data)
    from app.socai2.baseline_store import digest, encoded
    from app.socai2.investigation_batch_contracts import (
        CLAIM_SCHEMA,
        REQUEST_SCHEMA,
        RESPONSE_SCHEMA,
        RESULT_SCHEMA,
        BatchAttempt,
        BatchClaim,
    )
    from app.socai2.investigation_batch_store import (
        KINDS,
        analysis_id_for,
        artifact_id,
        summarize,
        summary_payload,
    )

    first, second = view["questions"][:2]
    case = data["cases"][0]
    prepared, actor = uuid4(), uuid4()
    analysis = analysis_id_for(UUID(case["id"]), prepared)
    clock = datetime.now(UTC)
    deadline = clock + timedelta(minutes=1)
    directory = {str(prepared): (1, {})}
    refs = ["q1.m1.1", "q1.m2.1", "q2.m3.1"]
    mapping, steps, attempts = {}, [], []
    decisions = []
    continuation = None
    if recheck_reason:
        previous_prepared = uuid4()
        previous = analysis_id_for(UUID(case["id"]), previous_prepared)
        # A repeated continuation points to the actual observation, not the
        # intermediate analysis that already carried it once.
        original = analysis_id_for(UUID(case["id"]), uuid4())
        original_response = artifact_id(original, RESPONSE_SCHEMA, 4)
        directory.update(
            {
                str(original): (4, {}),
                str(original_response): (5, {}),
                str(previous): (6, {}),
                str(previous_prepared): (7, {}),
            }
        )
        continuation = {
            "previous_analysis_id": previous,
            "previous_prepared_artifact_id": previous_prepared,
            "previous_run_id": uuid4(),
            "previous_sequence": view["sequence"] - 1,
            "decisions": decisions,
        }

    def save(index, schema, body, number=None):
        identity = artifact_id(analysis, schema, number)
        directory[str(identity)] = (index, {})
        payload = {"analysis_id": str(analysis), **body}
        if number is not None:
            payload["step_number"] = number
        data["artifacts"].append(
            {
                "id": str(identity),
                "schema_version": schema,
                "kind": KINDS[schema],
                "tenant_id": case["tenant_id"],
                "case_id": case["id"],
                "created_by": str(actor),
                "captured_at": clock.isoformat(),
                "material_state": "complete",
                "content_json": payload,
                "size_bytes": len(encoded(payload)),
                "sha256": digest(payload),
            }
        )
        return identity

    checks = []
    for i, ref in enumerate(refs, 1):
        direction = "counter" if i == 2 else "support"
        mapping[ref] = {
            "question": ref.split(".")[0],
            "path": f"/raw_json/<path-{i}>",
            "packet_number": i,
            "uses": [direction],
            "role": "observation",
        }
        checks.append({"ref": ref, "direction": direction, "reason": f"<reason-{i}>"})

    def add(question, phase, numbers):
        n = len(steps) + 1
        identity = {
            "question": "q1" if question is first else "q2",
            "question_id": question["question_id"],
            "version": question["version"],
        }
        fields = [refs[i - 1] for i in numbers]
        steps.append(
            {
                **identity,
                "number": n,
                "phase": phase,
                "packet_numbers": numbers,
                "field_refs": fields,
                "purpose": f"<purpose-{n}>",
                "prompt_question": f"<question-{n}>",
                "inputs": ["<input>", "role"],
                "outputs": ["<output>"],
            }
        )
        review = {"checks": [checks[i - 1] for i in numbers]}
        if phase == "packet":
            review.update(finding=f"<local-{n}>", gaps=[f"<gap-{n}>"])
            if recheck_reason and n == 1:
                decisions.append(
                    {
                        "step_number": n,
                        "reason": "verified",
                        "reuse": {
                            "source_analysis_id": original,
                            "source_step_number": 4,
                            "source_response_id": original_response,
                            "refs": {"q1.m9.1": fields[0]},
                            "review": review,
                        },
                    }
                )
                return
            if recheck_reason:
                decisions.append({"step_number": n, "reason": recheck_reason})
        else:
            answer = {
                "question": identity["question"],
                "verdict": "unresolved",
                "answer": f"<answer-{n}>",
                "change_reason": "<change>",
                "checks": review["checks"],
                "gaps": ["<gap>"],
                "next_step": "<next>",
            }
            review["answer"] = answer
            if phase == "synthesis":
                review["relations"] = [
                    {"refs": fields, "finding": "conflicting", "reason": "<relation>"}
                ]
        if (interrupted and n > 2) or (rejected and n == 3):
            return
        request = {
            "wire": {},
            "measurement": {"body_sha256": digest({})},
            "policy_id": "offline",
            "deadline_at": deadline.isoformat(),
        }
        request_id = save(n * 10, REQUEST_SCHEMA, {"request": request}, n)
        if interrupted and n == 2:
            return
        if rejected and n == 2:
            review["checks"][0]["direction"] = "support"
            review["issues"] = [f"direction_conflict:{fields[0]}"]
        response = {"execution": "returned", "error": None}
        response_id = save(
            n * 10 + 1, RESPONSE_SCHEMA, {"response": response, "review": review}, n
        )
        attempts.append(
            BatchAttempt(
                step_number=n,
                request_id=request_id,
                response_id=response_id,
                request=request,
                response=response,
                review=review,
            )
        )

    add(first, "packet", [1])
    add(first, "packet", [2])
    add(first, "synthesis", [1, 2])
    add(second, "whole", [3])
    claim = BatchClaim(
        analysis_id=analysis,
        operation_key=uuid4(),
        case_id=case["id"],
        run_id=uuid4(),
        actor_id=actor,
        prepared_artifact_id=prepared,
        sequence=view["sequence"],
        scope_revision=1,
        material_digest=digest(mapping),
        started_at=clock,
        deadline_at=deadline,
        policy_id="offline",
        plan={"steps": steps, "mapping": mapping},
        continuation=continuation,
    )
    save(2, CLAIM_SCHEMA, claim.model_dump(mode="json"))
    if not interrupted:
        record = summarize(claim, attempts, "stale" if stale else "current", [], clock)
        save(3, RESULT_SCHEMA, summary_payload(record))
    return data, directory


def page(data, directory):
    view = memory_view(data)
    html = render_memory(
        view,
        invalid=False,
        directory=directory,
        question_links={},
        time_label=str,
        render_scope=lambda _: "",
    )
    return [
        html.split(f'id="memory-question-{n}"')[1].split("</article>")[0]
        for n in (1, 2)
    ]


class BatchPageTest(unittest.TestCase):
    def test_steps_originals_relations_and_whole_answer_stay_question_local(self):
        data, directory = fixture()
        before = deepcopy(data)
        first, second = page(data, directory)
        self.assertEqual(data, before)
        self.assertEqual(first.count('data-batch-phase="packet"'), 2)
        self.assertEqual(first.count('data-batch-phase="synthesis"'), 1)
        self.assertEqual(first.count('data-batch-execution="returned"'), 3)
        self.assertEqual(first.count("data-batch-plan"), 3)
        for text in (
            "本题 2 批 · 计划 3 步 · 请求原件 3 份 · 已返回 3 步",
            "局部发现仅供综合",
            "分批核查已汇总为候选",
            "结果返回时通过时效核对",
            '<details class="analysis-history"><summary>历史分析与执行细节</summary>',
            "候选判断 · 尚无定论",
            "此前方向　支持",
            "本批判断 · 反证",
            'data-batch-ref="q1.m2.1"',
            "&lt;path-2&gt;",
            "&lt;reason-2&gt;",
            "&lt;local-1&gt;",
            "&lt;gap-2&gt;",
            'data-batch-relation="conflicting"',
            "第 1 批 q1.m1.1、第 2 批 q1.m2.1",
            "&lt;relation&gt;",
            "&lt;answer-3&gt;",
            "&lt;gap&gt;",
            "&lt;next&gt;",
            "&lt;purpose-1&gt;",
            "&lt;question-1&gt;",
            "&lt;input&gt;、role",
            "&lt;output&gt;",
        ):
            self.assertIn(text, first)
        for index in (1, 2, 3, 10, 11, 20, 21, 30, 31):
            self.assertIn(f'href="#artifact-{index}"', first)
        self.assertNotIn("插件生成", first)
        self.assertNotIn("data-batch-continuation", first)
        self.assertNotIn("q2.m3", first)
        self.assertIn('data-batch-phase="whole"', second)
        self.assertIn("单批整题候选", second)
        self.assertNotIn("q1.m1", second)
        self.assertNotIn("data-batch-relation", second)

    def test_reused_checks_point_to_original_response_and_never_count_as_new(self):
        data, directory = fixture(recheck_reason="new_or_changed")
        first, second = page(data, directory)
        self.assertIn("data-batch-continuation", first)
        self.assertNotIn("data-batch-continuation", second)
        self.assertIn(
            "沿用 1 批 · 需重查 1 批 · 本轮请求原件 2 份 · 已返回 2 步", first
        )
        self.assertEqual(first.count('data-batch-execution="returned"'), 2)
        self.assertEqual(first.count('data-batch-execution="reused"'), 1)
        reused, fresh = first.split('data-batch-decision="verified"')[1].split(
            'data-batch-decision="new_or_changed"'
        )
        for label in (
            "沿用原核查",
            "本轮未再次调用模型",
            "data-batch-reuse-source",
            "原核查步骤 4",
            "data-batch-ref-map",
            "q1.m9.1 → q1.m1.1",
            'data-batch-ref="q1.m1.1"',
            "&lt;reason-1&gt;",
            "&lt;local-1&gt;",
            "本批判断 · 支持",
            'href="#artifact-4">原分析计划',
            'href="#artifact-5">原核查答复',
        ):
            self.assertIn(label, reused)
        self.assertNotIn("请求原件", reused)
        self.assertNotIn("本步调用计划", reused)
        self.assertIn("本批材料新增或发生变化", fresh)
        self.assertIn('href="#artifact-6">上次分析计划', first)
        self.assertIn('href="#artifact-7">上次取材原件', first)
        self.assertIn('href="#artifact-20">请求原件', fresh)
        self.assertIn("分批核查已汇总为候选", first)

    def test_carry_over_does_not_complete_an_interrupted_continuation(self):
        data, directory = fixture(recheck_reason="reference_changed", interrupted=True)
        first, _ = page(data, directory)
        self.assertIn(
            "沿用 1 批 · 需重查 1 批 · 本轮请求原件 1 份 · 已返回 0 步", first
        )
        self.assertIn("旧引用无法完整对应本轮字段", first)
        self.assertIn("综合未完成", first)
        self.assertIn('data-batch-execution="unknown"', first)
        self.assertNotIn("候选判断", first)

    def test_interrupted_request_and_absent_synthesis_are_not_completed(self):
        data, directory = fixture(interrupted=True)
        first, _ = page(data, directory)
        self.assertIn('data-batch-status="incomplete"', first)
        self.assertIn("计划 3 步 · 请求原件 2 份 · 已返回 1 步", first)
        self.assertIn('data-batch-execution="unknown"', first)
        self.assertIn(
            'data-batch-phase="synthesis" data-batch-execution="not_recorded"', first
        )
        self.assertIn("综合未完成", first)
        self.assertIn("&lt;local-1&gt;", first)
        self.assertNotIn("候选判断", first)
        for index in (3, 21, 30, 31):
            self.assertNotIn(f'href="#artifact-{index}"', first)

    def test_bad_local_direction_blocks_only_its_own_synthesis(self):
        data, directory = fixture(rejected=True)
        first, second = page(data, directory)
        self.assertIn('data-batch-status="rejected"', first)
        self.assertIn("方向与既有依据不符", first)
        self.assertEqual(first.count("data-batch-conflict"), 1)
        self.assertNotIn("data-batch-conflict", second)
        self.assertIn("综合未完成", first)
        self.assertNotIn("候选判断", first)
        self.assertIn("单批整题候选", second)

    def test_late_answers_only_show_as_history(self):
        data, directory = fixture(stale=True)
        for question in page(data, directory):
            self.assertIn("返回时已过期，仅留历史", question)
            self.assertNotIn("候选判断", question)

    def test_malformed_batch_does_not_damage_existing_memory(self):
        data, directory = fixture()
        data["artifacts"][-1]["tenant_id"] = str(uuid4())
        first, second = page(data, directory)
        self.assertNotIn("data-batch-status", first + second)
        self.assertIn("原题、依据与复核记录", first)
