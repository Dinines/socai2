"""Case delivery distinguishes omitted duties from unresolved, signed work."""
from uuid import uuid4

import pytest
from app.socai2.baseline_context import Omission
from app.socai2.baseline_delivery_contract import Delivery
from app.socai2.baseline_delivery_projection import execution_gaps, make_publication
from app.socai2.baseline_enrichment_sources import SOURCES
from app.socai2.baseline_graph_projection import LIMITATIONS, SCHEMA
from test_socai2_c6_units import mother as signed_response
from test_socai2_c6_units import receive

# Use the existing receiver fixture, including its actual source and question checks.
mother = signed_response


@pytest.fixture
def closed(mother):
    _, base, context, comparison = mother
    received = receive(mother)
    assert received["delivery"]["state"] == "complete"
    value = Delivery.model_validate(received["full_delivery"])
    context = context.model_copy(update={"omissions": [
        Omission(section="case", source_id=context.case_id, reason="description_not_provided"),
        Omission(section="tasks", source_id=None, reason="no_current_completed_feedback"),
    ]})
    members = {aid: {"read_state": "read"} for aid in context.scope.alert_ids}
    graph = {
        "type": "graph_snapshot", "schema_version": SCHEMA, "state": "completed",
        "graph_artifact_id": str(uuid4()), "delivery_state": "partial", "omissions": {},
        "coverage": {str(a): {"anchor_retained": True, "material_state": "available"} for a in members},
        "limitations": [*LIMITATIONS, "query_binding_does_not_prove_alert_membership",
                        "empty_query_does_not_disprove_relationship",
                        "missing_or_omitted_edge_does_not_disprove_relationship"],
    }
    prepared = {
        **base, "c6_delivery": received, "omissions": [
            {"reason": "same_fact_already_visible"}, {"reason": "configured_backend_field"},
            {"reason": "configured_c3_empty_optional"}, {"reason": "configured_empty_optional"}],
        "source_states": [{"source": s, "outcome": "empty", "truncated": False} for s in SOURCES],
    }
    prepared["source_states"][0].update(outcome="not_applicable", reason="no_supported_frozen_objects")
    return value, context, members, prepared, comparison, graph, uuid4(), None


def test_unresolved_is_complete_without_removing_caveats(closed):
    closed[3]["omissions"].extend([
        {"reason": "history_catalog_only"}, {"reason": "same_prose_not_independent_evidence"},
    ])
    initial, notes = make_publication(*closed)
    assert initial.delivery_state == "complete"
    assert any(q.state == "unresolved" for q in initial.questions)
    assert {"open_questions_or_followups", "final_model_input_omitted_fields", "frozen_context_has_omissions",
            "source_graph_partial_external_topology_not_queried"} <= set(notes)
    closed[3]["omissions"].append({"reason": "input_guard"})
    restricted, notes = make_publication(*closed)
    assert restricted.delivery_state == "partial" and "final_input_loss_or_unknown_omission" in notes
    for name in ("validation_state", "business_verdict", "conclusion", "conclusion_state", "questions", "terminal_state"):
        assert getattr(initial, name) == getattr(restricted, name)


def test_missing_input_and_unrecognized_omissions_stay_partial(closed):
    _, context, _, prepared, _, graph, *_ = closed
    prepared["omissions"].append({"reason": "unspecified"})
    assert make_publication(*closed)[0].delivery_state == "partial"
    prepared["omissions"].pop()
    context.omissions.append(Omission(section="current_assessment", source_id=uuid4(), reason="assessment_scope_outdated"))
    assert make_publication(*closed)[0].delivery_state == "partial"
    context.omissions.pop()
    state = prepared["source_states"].pop()
    assert make_publication(*closed)[0].delivery_state == "partial"
    prepared["source_states"].append({**state, "outcome": "unavailable"})
    assert make_publication(*closed)[0].delivery_state == "partial"
    prepared["source_states"][-1] = {**state, "query_scope_complete": False}
    assert make_publication(*closed)[0].delivery_state == "partial"
    prepared["source_states"][-1] = state
    graph["omissions"]["whole_relation_bundle_exceeds_graph_limit"] = 1
    assert make_publication(*closed)[0].delivery_state == "partial"
    graph["omissions"].clear()
    graph["coverage"].popitem()
    assert make_publication(*closed)[0].delivery_state == "partial"


def test_unread_and_not_analyzed_differ_from_reviewed_but_open(closed):
    analysis = closed[0].analysis
    member = analysis.members[0]
    for state, expected in [("unresolved", "complete"), ("not_analyzed", "partial")]:
        analysis.members[0] = member.model_copy(update={"state": state, "limitations": ["pending"]})
        result, _ = make_publication(*closed)
        assert result.delivery_state == expected
        assert next(m for m in result.members if m.alert_id == member.alert_id).assessment_state == state
    analysis.members[0] = member
    closed[2][member.alert_id]["read_state"] = "not_read"
    assert make_publication(*closed)[0].delivery_state == "partial"


def test_actual_stage_receipts_required_even_when_final_answer_exists(closed):
    graph = closed[5]
    signed = {"delivery": {"state": "complete"}, "missing_units": [], "invalid_units": []}
    initial = {"state": "completed", "basis": {"stage_delivery": signed},
               "analysis": {"followups": [{"mode": "human"}]}}
    route = {"followup_index": 0, "mode": "human", "state": "handoff"}
    dispatch = {"initial_state": "completed", "routes": [route]}
    group = {"state": "accepted", "response_id": str(uuid4()), "checked_parts": 2,
             "part_response_ids": [str(uuid4()), str(uuid4())], "unreviewed_members": [],
             "relation_protocol": "v3", "unreviewed_relations": [], "checked_relation_ids": [str(uuid4())],
             "relation_response_ids": [str(uuid4())]}
    final = {"stage_delivery": signed, "case_group_result": group, "followup_dispatch": dispatch}

    def check(*steps):
        gaps = tuple(execution_gaps(initial, final, graph, steps))
        return make_publication(*closed, gaps=gaps)[0].delivery_state

    assert check() == "complete"
    assert check({"state": "unknown"}) == "partial"
    assert check({"state": "failed"}) == "partial"
    group["unreviewed_relations"].append(str(uuid4()))
    assert check() == "partial"
    group["unreviewed_relations"].clear()
    group["state"] = "synthesis_incomplete"
    assert check() == "partial"
    group["state"] = "accepted"
    route.update(state="failed")
    assert check() == "partial"
    route.update(state="handoff")
    final["followup_dispatch"] = None
    assert check() == "partial"
    final["followup_dispatch"] = dispatch
    assert check() == "complete"
    final["stage_delivery"] = {**signed, "invalid_units": [{}]}
    assert check() == "partial"
    final["stage_delivery"] = signed
    initial["basis"].clear()
    assert check() == "partial"
