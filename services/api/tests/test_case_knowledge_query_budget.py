"""Knowledge budget applies to distinct, frozen searches and their true scope."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from app.socai2.incident_model_boundary import query_items
from app.socai2.knowledge_config import Profile, selectors
from app.socai2.knowledge_query_plan import pending_scopes, select_queries
from app.socai2.knowledge_source import prepare_plan, query
from app.socai2.program_facts import query_outcome, query_result_text
from test_case_purpose_knowledge import PROFILE, TENANT, FakeVectors, Service


def question(name, members, state="open"):
    return SimpleNamespace(id=name, state=state, scope=SimpleNamespace(alert_ids=members))


class BudgetTests(IsolatedAsyncioTestCase):
    async def test_budget_applies_after_merging_and_uses_the_frozen_comparison(self):
        profile = Profile.model_validate_json(PROFILE.read_bytes())
        members = [str(uuid4()) for _ in range(6)]
        materials = {}
        alerts = {}
        for i, member in enumerate(members):
            material_id = uuid4()
            topic = f"process-{min(i, 4)}"
            alerts[member] = SimpleNamespace(material={"id": str(material_id)},
                alert={"title": topic, "source_namespace": "lyc-budget"})
            materials[material_id] = {"id": material_id, "ocsf_json": {"process": {"name": topic}}}
        previous = SimpleNamespace(alerts={k: alerts[k] for k in members[:4]})
        previous.alerts[members[1]] = SimpleNamespace(material={"id": str(uuid4())})
        comparison, original = uuid4(), uuid4()
        store = SimpleNamespace(read_material=AsyncMock(side_effect=lambda cid, rid, mid: materials[mid]),
                                read_context_record=AsyncMock(return_value=(original, previous)))
        context = SimpleNamespace(alerts=alerts, scope=SimpleNamespace(window_start=datetime.now(UTC)),
            questions=[question("member_relationships", [members[0]], "unresolved"), question("impact", members)],
            update_context={"comparison_context": {"previous_run_id": str(comparison)}})
        cid, rid = uuid4(), uuid4()
        with patch("app.socai2.knowledge_source.load", return_value=(profile, "frozen")):
            selected, plan = await prepare_plan(store, context, cid, rid)
            self.assertEqual((plan["candidate_count"], len(selected), len(plan["deferred_queries"])), (15, 12, 3))
            store.read_context_record.assert_awaited_once_with(cid, comparison)
            self.assertEqual(plan["previous_context_artifact_id"], str(original))
            self.assertEqual(plan["changed_material_alert_ids"], [members[1]])
            self.assertEqual(set(plan["added_alert_ids"]), set(members[4:]))
            self.assertEqual(plan["pending_question_scopes"], {"member_relationships": [members[0]]})
            merged = next(k for k in selected if members[4] in k["alert_ids"])
            self.assertEqual(set(merged["alert_ids"]), set(members[4:]))
            self.assertEqual({s["material_id"] for s in merged["source_paths"]}, {alerts[m].material["id"] for m in members[4:]})
            self.assertTrue(any(k["purpose"] == "investigation_guidance" and members[0] in k["alert_ids"] for k in selected[:2]))
            self.assertTrue(any(set(k["alert_ids"]) == set(members[4:]) for k in selected[:2]))
            vector = FakeVectors([])
            _, _, meta = await query(Service([]), TENANT,
                {"parameters": {"selectors": selected, "knowledge_query_plan": plan}}, vectors=vector)
            actual = {q["object_key"] for q in meta["queries"]}
            self.assertEqual(actual, {k["object_key"] for k in selected})
            self.assertTrue(actual.isdisjoint(q["object_key"] for q in plan["deferred_queries"]))
            self.assertTrue(all(q["outcome"] == "empty" for q in meta["queries"]))
            context.alerts = {k: alerts[k] for k in members[:4]}
            store.read_context_record.reset_mock()
            selected, plan = await prepare_plan(store, context, cid, rid)
            original_keys = selectors(context, {m: materials[UUID(a.material["id"])]
                                               for m, a in context.alerts.items()}, profile)
            self.assertEqual([k["object_key"] for k in selected], [k["object_key"] for k in original_keys])
            self.assertEqual((len(selected), plan["deferred_queries"]), (12, []))
            store.read_context_record.assert_not_awaited()

    def test_pending_scopes_preserve_question_ownership_and_exclusions(self):
        context = SimpleNamespace(questions=[question("first", ["old", "new"]), question("second", ["new"]),
            question("done", ["new"], "answered"), question("coverage", ["old"], "not_attempted")],
            update_context={"previous_analysis_material": {"units": [
                {"kind": "answer", "identity": "first", "value": {"state": "unresolved"}, "applicable_alert_ids": ["old", "removed"]},
                {"kind": "questions", "identity": "done", "value": {"state": "unresolved"}, "applicable_alert_ids": ["new"]}]},
                "question_continuation": {"target_question_id": "second", "source_scope": {"alert_ids": ["old", "new"]}}})
        self.assertEqual(pending_scopes(context), {"first": {"old"}, "second": {"new"}})
        keys = [{"object_key": aid, "purpose": "investigation_guidance", "alert_ids": [aid], "source_paths": [],
                 "question_scopes": [{"question_id": "first", "alert_ids": [aid]}]} for aid in ["other", "old", "new"]]
        selected, deferred = select_queries(keys, 2, priority_members={"new"}, pending={"first": {"old"}})
        self.assertEqual([k["object_key"] for k in selected], ["new", "old"])
        self.assertEqual([k["object_key"] for k in deferred], ["other"])

    def test_partial_search_zero_hits_and_whole_source_skips_are_distinct(self):
        receipt = {"tool_name": "knowledge", "state": "completed", "returned_rows": 0, "query_scope_complete": False,
                   "actual_args": {"parameters": {"knowledge_query_plan": {"deferred_queries": []}}}}
        self.assertEqual(query_outcome(receipt), "partial_empty")
        render = {"query_receipt_fields": ["tool_name", "state", "returned_rows"],
                  "query_scope_backend_fields": [], "query_selector_backend_fields": []}
        _, _, visible, _ = next(query_items(None, {"id": uuid4(), "content_json": receipt}, render))
        self.assertIn("已查范围无结果，部分范围未查", query_result_text(visible, {}))
        self.assertNotIn("knowledge_query_plan", visible["other_parameters"])
        self.assertEqual(query_outcome({**receipt, "state": "skipped"}), "not_queried")
        self.assertEqual(query_outcome({**receipt, "truncated": True}), "unknown")
        self.assertEqual(query_outcome({"state": "completed", "returned_rows": 0}), "empty")
