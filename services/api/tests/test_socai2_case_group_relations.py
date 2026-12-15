"""Conservation of source roles, directions and scope across staged Case checks."""

import json
from copy import deepcopy

import pytest
from app.socai2 import case_group_relations as relations
from app.socai2 import case_group_synthesis as groups
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.case_group_execution import _relation_parser
from jsonschema import Draft202012Validator
from test_socai2_case_group_synthesis import PARTS, _answer, _case, _checked


def test_partition_keeps_both_orientations_of_each_pair_and_every_relation():
    edges = [
        {"id": str(i), "left": a, "right": b}
        for i, (a, b) in enumerate(["AB", "CD", "BA", "CD", "AC", "DC", "EF"])
    ]
    assert not relations.partition([])
    assert not relations.partition([edges[0], edges[2]])
    assert relations.partition(edges) == [["0", "1", "2", "3", "5"], ["4", "6"]]


def _review(stage):
    ctx = groups.group_context(stage, _case())
    checked = _checked(ctx, PARTS, counter=True)
    ids = [e["id"] for e in ctx["relations"]]
    packet = relations.relation_input(ctx, PARTS, ids, checked)
    answer = {"group_checks": _answer(packet["relations"])}
    return ctx, checked, ids, packet, answer


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_verified_index_is_not_an_independent_source_or_second_decision(stage):
    ctx, checked, ids, packet, answer = _review(stage)
    planning = relations.relation_input(ctx, PARTS, ids)
    assert relations.binding(ctx, packet) == relations.binding(ctx, planning)
    assert len(encoded(packet["messages"])) <= len(encoded(planning["messages"])) + planning["extra_bytes"]
    assert set(packet["source_map"]) <= set(planning["source_envelope"])
    Draft202012Validator(packet["output_format"]["json_schema"]["schema"]).validate(answer)
    checks = relations.check_packet(json.dumps(answer), packet["relations"])
    final = groups.synthesis_input(ctx, PARTS, checked, segmented=True, relation_checks=checks)
    bound = groups.synthesis_input(ctx, PARTS, segmented=True)
    flat = groups.synthesis_input(ctx, PARTS, checked)
    assert len(encoded(final["messages"])) <= len(encoded(bound["messages"])) + bound["extra_bytes"]
    assert final["source_map"] == flat["source_map"] and final["relations"] == flat["relations"]
    for edge in final["relations"]:
        assert edge["counter_ids"] and edge["pending"]
        assert set(edge["source_ids"] + edge["counter_ids"] + edge["context_ids"]) <= packet["source_map"].keys()
    with pytest.raises(StoreError, match="case_group_relation_unplanned"):
        groups.check_synthesis(json.dumps(answer), ctx, checked, relation_checks=checks)
    with pytest.raises(StoreError, match="case_group_unseen_source"):
        groups.check_synthesis(json.dumps({"support_ids": ids}), ctx, checked, relation_checks=checks)
    with pytest.raises(StoreError, match="case_group_relation_missing"):
        groups.synthesis_input(ctx, PARTS, checked, segmented=True, relation_checks=[])


@pytest.mark.parametrize("defect", ["missing", "duplicate", "foreign", "swapped", "lost_counter",
                                     "additional", "direction", "wrong_packet", "truncated", "extra_field"])
def test_unverified_relationships_cannot_reach_the_final_index(defect):
    _, _, _, packet, answer = _review("C6")
    checks = answer["group_checks"] = deepcopy(answer["group_checks"])
    edge = checks[0]
    if defect == "missing":
        checks.pop()
    elif defect == "duplicate":
        checks.append(deepcopy(edge))
    elif defect == "foreign":
        edge["source_ids"][0] = "outside"
    elif defect == "swapped":
        edge["source_ids"].reverse()
    elif defect == "lost_counter":
        edge["counter_ids"] = []
    elif defect == "additional":
        edge["counter_ids"] = [*edge["counter_ids"], "outside"]
    elif defect == "direction":
        edge.update(decision="supported", gap="none")
    elif defect == "wrong_packet":
        edge["id"] = "outside"
    elif defect == "extra_field":
        answer["support_ids"] = ["outside"]
    prepared = {"received_finish_reason": "length" if defect == "truncated" else "stop"}
    with pytest.raises(AnalysisRejected, match="case_group_relation_"):
        _relation_parser(prepared, packet["relations"])(json.dumps(answer))
