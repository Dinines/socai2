"""Exercise the native manual first-check binding using only an in-memory export."""

import unittest
from copy import deepcopy
from uuid import UUID, uuid4, uuid5

from processing_audit_memory_data import memory_view
from read_processing_audit_20261106 import digest, encoded
from test_processing_audit_memory_data import artifact, uid


def first_scope():
    tenant, cid, actor, key, alert, mat = (uid() for _ in range(6))
    run, manifest, context, task, attempt, activity = (uid() for _ in range(6))
    qid = str(uuid5(UUID(cid), f"war-room-question:{key}"))
    case = {"tenant_id": tenant, "id": cid}
    owner = {"tenant_id": tenant, "case_id": cid}
    title = "核对原始范围"
    opened = {
        "kind": "opened", "question_id": qid, "source_kind": "manual", "text": title,
        "operation_key": key, "first_assignee_id": actor, "proposition": title,
        "run_id": None, "context_artifact_id": None, "question_key": None,
        "source_path": None, "scope": None, "evidence_requirements": [],
    }
    assigned = {"kind": "assigned", "question_id": qid, "assignee_id": actor}
    rows = [artifact(case, 1, [qid], opened, actor), artifact(case, 2, [qid], assigned, actor)]
    data = {"cases": [case], "artifacts": rows}
    # Load the application through the same lazy import as the offline reader.
    memory_view(data)
    from app.socai2 import baseline_context as c1
    from app.socai2 import investigation_answer_store as single
    from app.socai2.investigation_recheck import material_digest

    bound = {"run_id": run, "task_id": task, "attempt_id": attempt}
    receipt = {**bound, "context_artifact_id": context, "sequence": 2}
    data.update(
        runs=[{**owner, "id": run, "kind": "baseline", "input_artifact_id": manifest, "scope_revision": 1}],
        activities=[{"id": activity, "tenant_id": tenant, "subject_case_id": cid,
                     "action": "war_room_first_scope", "operation_id": qid}],
        activity_targets=[{**owner, "activity_id": activity, "result_state": "succeeded",
                           "after_value": {"operation_receipt": receipt}}],
    )
    pointers = material_digest([(alert, mat)])
    entry = {
        "question_id": qid, "question_version": 1, "scope_revision": 1,
        "source_run_id": None, "source_context_artifact_id": None, "source_question_id": None,
        "source_question_path": None, "target_question_id": qid, "manual_text": title,
        "target_question_path": "$.update_context.first_check.questions[0]", "blocked_reason": None,
    }
    plan = {**bound, "case_id": cid, "sequence": 2, "questions": [entry],
            "accepted_hash": "a" * 64, "material_digest": pointers}
    scope = {"kind": "whole_case", "alert_ids": [alert], "object_keys": [],
             "window_start": None, "window_end": None, "limitations": []}
    frozen = {
        "schema_version": c1.SCHEMA, "case_id": cid, "case": {"scope_revision": 1}, "scope": scope,
        "captured_at": rows[0]["captured_at"], "update_context": {"first_check": plan},
        "alerts": {alert: {
            "alert": {"id": alert, "latest_material_id": mat}, "membership": {"alert_id": alert},
            "material": {"id": mat, "revision": 1, "material_state": "complete", "has_raw": True},
            "source_refs": [], "objects": [], "triage": None, "feedback": None, "limitations": [],
        }},
        "incidents": {}, "tasks": {}, "current_assessment": None, "assessment_members": [],
        "assessment_sources": [], "prior_results": {}, "adopted_task_revisions": {}, "adopted_artifacts": {},
        "questions": [], "omissions": [], "citation_roles": {f"$.alerts.{alert}.material": "source_label"},
    }
    inputs = {"projection_version": c1.PROJECTION, "source_materials": [{"type": "artifact", "id": context}]}
    for identity, kind, content in ((manifest, "input_snapshot", inputs), (context, "source_snapshot", frozen)):
        rows.append({**owner, "id": identity, "run_id": run, "kind": kind, "material_state": "complete",
                     "schema_version": content.get("schema_version", c1.PROJECTION),
                     "content_json": content, "sha256": digest(encoded(content))})
    prepared = uuid4()
    analysis = single.analysis_id_for(UUID(cid), prepared)
    answer = {
        "kind": "answered", "question_id": qid, "verdict": "unresolved", "answer": "证据不足",
        "change_reason": "需核对", "gaps": ["缺少上下文"], "next_step": "核对依据",
        "previous_sequence": None, "support": [], "counter": [],
        "confirmation": {
            "source": {"kind": "single", "analysis_id": str(analysis)}, "prepared_artifact_id": str(prepared),
            "result_artifact_id": str(single.artifact_id(analysis, single.REVIEW_SCHEMA)),
            "run_id": run, "sequence": 2, "version": 1, "reason": "保留缺口",
            "first_check": {**bound, "case_id": cid, "question_id": qid, "source_run_id": None,
                            "source_context_artifact_id": None, "context_artifact_id": context,
                            "scope_revision": 1, "material_digest": pointers},
        },
    }
    rows.append(artifact(case, 3, [qid], answer, actor))
    return data


class FirstScopeTest(unittest.TestCase):
    def test_binding_appears_at_the_saved_sequence_before_confirmation(self):
        data = first_scope()
        frozen = deepcopy(data)
        before = memory_view({**data, "artifacts": data["artifacts"][:-1]})
        after = memory_view(data)
        self.assertEqual(data, frozen)
        self.assertIsNone(after["changes"][0]["after"][0]["origin"]["run_id"])
        self.assertEqual(after["changes"][:2], before["changes"])
        original, = before["questions"]
        confirmed, = after["questions"]
        self.assertEqual((original["version"], confirmed["version"]), (1, 2))
        self.assertEqual(original["origin"], confirmed["origin"])
        self.assertEqual(confirmed["origin"]["run_id"], data["runs"][0]["id"])
        self.assertEqual(confirmed["current_answer"]["verdict"], "unresolved")

    def test_no_guessing_when_the_binding_or_context_is_invalid(self):
        source = first_scope()
        for problem in ("absent", "duplicate", "different_attempt", "wrong_context", "late", "corrupt",
                        "wrong_question_version", "wrong_material", "wrong_proof"):
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                data = deepcopy(source)
                target, = data["activity_targets"]
                receipt = target["after_value"]["operation_receipt"]
                if problem == "absent":
                    data["activities"].clear()
                elif problem == "duplicate":
                    data["activity_targets"].append(target)
                elif problem == "different_attempt":
                    receipt["attempt_id"] = uid()
                elif problem == "wrong_context":
                    receipt["context_artifact_id"] = uid()
                elif problem == "late":
                    receipt["sequence"] = 3
                elif problem == "corrupt":
                    data["artifacts"][-2]["sha256"] = "0" * 64
                elif problem == "wrong_proof":
                    row = data["artifacts"][-1]
                    row["content_json"]["payload"]["confirmation"]["first_check"]["attempt_id"] = uid()
                    row["sha256"] = digest(encoded(row["content_json"]))
                else:
                    row = data["artifacts"][-2]
                    plan = row["content_json"]["update_context"]["first_check"]
                    if problem == "wrong_material":
                        plan["material_digest"] = "0" * 64
                    else:
                        plan["questions"][0]["question_version"] = 2
                    row["sha256"] = digest(encoded(row["content_json"]))
                memory_view(data)
