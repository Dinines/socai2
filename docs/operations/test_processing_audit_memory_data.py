"""Offline checks for a native, single-Case memory projection."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4

from processing_audit_memory_data import memory_view
from read_processing_audit_20261106 import digest, encoded


def uid():
    return str(uuid4())


def artifact(case, sequence, affected, payload, actor=None):
    change = {
        "case_id": case["id"],
        "affected_question_ids": affected,
        "payload": {
            **payload,
            "actor_id": actor,
            "sequence": sequence,
            "recorded_at": "2026-12-12T01:00:00Z",
        },
    }
    body = encoded(change)
    return {
        "id": uid(),
        "tenant_id": case["tenant_id"],
        "case_id": case["id"],
        "run_id": None,
        "step_id": None,
        "kind": "source_snapshot",
        "schema_version": "socai2.investigation-memory.v1",
        "material_state": "complete",
        "content_json": change,
        "created_by": actor,
        "captured_at": "2026-12-12T09:00:00+08:00",
        "size_bytes": len(body),
        "sha256": digest(body),
    }


class MemoryProjection(unittest.TestCase):
    def setUp(self):
        self.case = {"id": uid(), "tenant_id": uid()}
        self.actor, self.first, self.other, alert = uid(), uid(), uid(), uid()
        self.field = {"material_id": uid(), "path": "/raw_json/observed"}
        self.bound = {
            **self.field,
            "alert_id": alert,
            "revision": 1,
            "role": "observation",
        }
        self.opened = {
            "kind": "opened",
            "question_id": self.first,
            "run_id": uid(),
            "context_artifact_id": uid(),
            "question_key": "question-one",
            "text": "原问题",
            "source_path": "$.questions[0]",
            "evidence_requirements": [],
            "proposition": "命题",
            "next_step": "核对",
            "scope": {
                "kind": "whole_case",
                "alert_ids": [alert],
                "object_keys": [],
                "window_start": None,
                "window_end": None,
                "limitations": [],
            },
        }
        self.answer = {
            "kind": "answered",
            "question_id": self.first,
            "answer": "第一次答复",
            "change_reason": "原件核对",
            "verdict": "supported",
            "support": [self.bound],
            "counter": [],
            "gaps": [],
            "next_step": None,
            "previous_sequence": None,
        }
        self.rows = [
            artifact(self.case, 1, [self.first], self.opened, self.actor),
            artifact(
                self.case,
                2,
                [self.other],
                {
                    **self.opened,
                    "question_id": self.other,
                    "question_key": "question-two",
                    "source_path": "$.questions[1]",
                },
                self.actor,
            ),
            artifact(self.case, 3, [self.first], self.answer, self.actor),
        ]
        self.data = {"cases": [self.case], "artifacts": self.rows}

    def test_legacy_needs_no_app(self):
        with patch(
            "builtins.__import__", side_effect=AssertionError("unexpected import")
        ):
            self.assertIsNone(
                memory_view({"artifacts": [{"schema_version": "legacy"}]})
            )
            self.assertIsNone(memory_view({}))

    def test_numeric_sequence_and_only_affected_questions_before_and_after(self):
        for sequence in range(4, 10):
            self.rows.append(
                artifact(
                    self.case,
                    sequence,
                    [self.first],
                    {
                        "kind": "assigned",
                        "question_id": self.first,
                        "assignee_id": uid(),
                    },
                    self.actor,
                )
            )
        self.rows.append(
            artifact(
                self.case,
                10,
                [self.first],
                {
                    "kind": "corrected",
                    "field": self.field,
                    "reason": "更正依据",
                },
                self.actor,
            )
        )
        correction_id = self.rows[-1]["id"]
        self.rows.append(
            {"schema_version": "other", "content_json": {"raw_json": "not exported"}}
        )
        self.rows.reverse()
        original = deepcopy(self.data)
        view = memory_view(self.data)
        self.assertEqual(self.data, original)
        self.assertNotIn("not exported", json.dumps(view))
        self.assertEqual(view["sequence"], 10)
        history = view["changes"]
        self.assertEqual([step["sequence"] for step in history], list(range(1, 11)))
        self.assertEqual(history[0]["before"], [])
        self.assertEqual(history[0]["after"][0]["applicability"], "unanswered")
        self.assertEqual(
            history[2]["after"][0]["current_answer"], history[2]["payload"]
        )
        assigned = history[3]
        self.assertIsNone(assigned["before"][0]["assignee_id"])
        self.assertEqual(
            assigned["after"][0]["assignee_id"], assigned["payload"]["assignee_id"]
        )
        self.assertEqual(
            assigned["before"][0]["version"], assigned["after"][0]["version"]
        )
        last = history[-1]
        self.assertEqual(last["artifact_id"], correction_id)
        self.assertEqual(last["affected_question_ids"], [self.first])
        self.assertEqual(last["before"], history[-2]["after"])
        self.assertEqual(last["after"], [view["questions"][0]])
        self.assertEqual(last["after"][0]["applicability"], "needs_review")
        self.assertIsNone(last["after"][0]["current_answer"])
        self.assertEqual(last["after"][0]["previous_answer_sequences"], [3])
        self.assertEqual(view["questions"][1], history[1]["after"][0])
        self.assertEqual(view["corrections"], [last["payload"]])

    def test_service_revision_keeps_bound_field_and_inflow(self):
        self.rows.append(
            artifact(
                self.case,
                4,
                [self.first],
                {
                    "kind": "material_revision",
                    "service_name": "worker",
                    "service_version": "1",
                    "changes": [
                        {
                            "previous": self.bound,
                            "material_id": uid(),
                            "revision": 2,
                            "reason": "changed",
                        }
                    ],
                },
            )
        )
        self.rows.append(
            artifact(
                self.case,
                5,
                [self.first, self.other],
                {
                    "kind": "incident_inflow",
                    "incident_id": uid(),
                    "operation_key": uid(),
                    "scope_revision": 2,
                    "service_name": "worker",
                    "service_version": "1",
                    "added": [
                        {"alert_id": uid(), "material_id": None, "revision": None}
                    ],
                },
            )
        )
        view = memory_view(self.data)
        revision, inflow = view["changes"][-2:]
        self.assertEqual(view["material_revisions"], [revision["payload"]])
        self.assertEqual(revision["after"][0]["pending_revision_sequences"], [4])
        self.assertEqual(view["inflows"], [inflow["payload"]])
        self.assertEqual(inflow["after"], view["questions"])
        self.assertEqual(view["questions"][1]["pending_inflow_sequences"], [5])

    def test_scope_integrity_and_sequence_fail_closed(self):
        for key, bad in (
            ("id", self.rows[0]["id"]),
            ("tenant_id", uid()),
            ("case_id", uid()),
            ("run_id", uid()),
            ("kind", "model_response"),
            ("sha256", "0" * 64),
            ("created_by", uid()),
            ("captured_at", "2026-12-12T09:00:00Z"),
            ("content_json", None),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                memory_view(
                    {
                        **self.data,
                        "artifacts": self.rows[:2] + [{**self.rows[2], key: bad}],
                    }
                )
        with self.assertRaises(ValueError):
            memory_view({**self.data, "cases": [self.case, self.case]})
        with self.assertRaises(ValueError):
            memory_view({**self.data, "artifacts": self.rows[1:]})
        with self.assertRaises(ValueError):
            memory_view(
                {**self.data, "artifacts": self.rows + [{**self.rows[2], "id": uid()}]}
            )
        self.rows[2] = artifact(self.case, 3, [self.other], self.answer, self.actor)
        with self.assertRaises(ValueError):
            memory_view(self.data)
