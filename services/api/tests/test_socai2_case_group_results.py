"""Activity outcomes are context, not an extra set of direct evidence."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.socai2 import case_group_results as results
from app.socai2 import case_group_synthesis as groups
from app.socai2.baseline_store import StoreError, digest
from app.socai2.case_group_execution import run_stage
from app.socai2.case_group_plan import _ordered
from test_socai2_case_group_synthesis import PARTS, _answer, _case, _checked


def sample(values=(0, False)):
    path = "/detection/detail/outcome"
    records, members, versions, activity = [], {}, {}, {}
    for i, value in enumerate(values):
        aid, alias = str(i), chr(65 + i)
        versions[aid] = "1"
        field = {"role": "source_label", "value": value}
        activity[aid] = {"group_key": "same", "material_id": aid, "revision": 1, "gaps": [],
                         "fields": {path: field}}
        members[alias] = {"alert_id": aid, "material_id": aid, "revision": 1,
                          "partition": digest(["same", versions[aid], field])}
        ref = {"type": "alert_material", "role": field["role"], "id": aid,
               "source_path": "$.detection.detail.outcome"}
        records.append({"id": f"T{i}", "alert_ids": [aid], "ref": ref, "value": value})
    frozen = {"fingerprint": digest(activity), "members": activity, "policy": {"result_path": path}}
    return {"members": members}, {"records": records, "frozen_results": (frozen, versions)}


@pytest.mark.parametrize("values", [(0, False, False, False), (False, 0, 0, 0)])
def test_first_group_keeps_comparable_majority_regardless_of_digest(values):
    ctx, data = sample(values)
    for alias, member in ctx["members"].items():
        member.update(object_key=None, event_time=alias)
    ctx["relations"] = [{"left": "B", "right": "D", "strength": "strong"}]
    before = _ordered(ctx)
    comparison = results.comparison(ctx, data)
    ctx["result_comparison"] = comparison
    assert _ordered(ctx) == (["B", "D", "C", "A"], {"B", "C", "A"})
    ctx["members"] = dict(reversed(ctx["members"].items()))
    assert _ordered(ctx) == (["B", "D", "C", "A"], {"B", "C", "A"})
    comparison["scopes"][0]["partitions"][0].pop("representative")
    assert _ordered(ctx) == before
    ctx["result_comparison"] = {**results.comparison(ctx, data), "missing": ["A"]}
    assert _ordered(ctx) == before


def test_equal_sized_comparable_partitions_keep_the_previous_order():
    ctx, data = sample((False, 0, False, 0))
    for alias, member in ctx["members"].items():
        member.update(object_key=None, event_time=alias)
    ctx["relations"] = []
    before = _ordered(ctx)
    ctx["result_comparison"] = results.comparison(ctx, data)
    assert _ordered(ctx) == before


def test_typed_results_have_one_stable_representative_and_all_member_links():
    ctx, data = sample([0, False, False])
    expected = results.comparison(ctx, data)
    data["records"].reverse()
    ctx["members"] = dict(reversed(ctx["members"].items()))
    assert results.comparison(ctx, data) == expected
    left, right = expected["scopes"][0]["partitions"]
    assert left["members"] == ["A"] and right["members"] == ["B", "C"]
    assert left["representative"]["source_id"] == "T0"
    assert right["representative"]["source_id"] == "T1"
    assert "T2" not in "".join(results.describe(expected))
    data["records"] = [r for r in data["records"] if r["id"] != "T1"]
    updated = results.comparison(ctx, data)
    assert updated["scopes"][0]["partitions"][1]["representative"]["source_id"] == "T2"


def test_equal_or_separate_activities_do_not_trigger_comparison():
    assert results.comparison(*sample([0, 0])) is None
    ctx, data = sample()
    item = data["frozen_results"][0]["members"]["0"]
    item["group_key"] = "another"
    ctx["members"]["A"]["partition"] = digest(["another", "1", next(iter(item["fields"].values()))])
    assert results.comparison(ctx, data) is None
    assert results.describe(None) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["C3", "C6"])
async def test_original_request_does_not_start_an_activity_lookup(stage):
    original = ({"judgment": "pending"}, None, "first", "response")
    owner = SimpleNamespace(call=AsyncMock(return_value=original))
    messages = [{"role": "user", "content": "核对活动范围"}]
    prepared = {"messages": messages, "case_group_data": {"activity": {}}}
    with patch.object(results, "capture_activity", new=AsyncMock()) as read:
        result = await run_stage(owner, "owner", "case", "run", "step", stage, prepared, None, None,
                                 output_format={}, output_for=None)
    assert result is original
    assert owner.call.await_count == 1 and not read.await_count
    assert prepared == {"messages": messages}


@pytest.mark.parametrize("issue", ["hidden", "field", "role", "material", "scope", "value", "ambiguous"])
def test_ineligible_representative_keeps_a_gap(issue):
    ctx, data = sample()
    row = data["records"][0]
    if issue == "hidden":
        data["records"].remove(row)
    elif issue == "ambiguous":
        data["records"].append(deepcopy(row))
    elif issue == "field":
        row["ref"]["source_path"] += "_other"
    elif issue == "role":
        row["ref"]["role"] = "observation"
    elif issue == "material":
        row["ref"]["id"] = "different"
    elif issue == "scope":
        row["alert_ids"].append("1")
    else:
        row["value"] = False
    result = results.comparison(ctx, data)
    left, right = result["scopes"][0]["partitions"]
    assert left == {"members": ["A"], "gap": "result_not_visible"}
    assert right["representative"]["member"] == "B"
    assert "T0" not in "".join(results.describe(result))


def test_revision_mismatch_stays_unknown():
    ctx, data = sample()
    ctx["members"]["A"]["revision"] += 1
    contrast = results.comparison(ctx, data)
    assert contrast["missing"] == ["A"] and not contrast["scopes"]
    assert "不能" in results.describe(contrast)[0]


@pytest.mark.asyncio
async def test_fingerprint_mismatch_uses_no_current_scope_fallback():
    policy = {"version": "v1", "window_seconds": 120, "result_path": "/detection/detail/outcome",
              "group_paths": ["/detection/name"], "scope_paths": ["/ocsf_json/device/uid"],
              "object_paths": ["/ocsf_json/user/uid"], "count_threshold": 2, "max_wait_seconds": 30}
    original = SimpleNamespace(update_context={"activity_policy": policy})
    store = SimpleNamespace(read_context=AsyncMock(return_value=original))
    with patch.object(results, "capture_activity", new=AsyncMock(return_value={"fingerprint": "changed"})) as read:
        assert await results.frozen_results(store, "C", "R", {"fingerprint": "old"}) is None
        assert read.await_count == 1 and read.await_args.kwargs["case_context"] is original
    assert results.comparison({}, {})["gap"] == "activity_snapshot_unavailable"


def test_comparison_does_not_change_local_input_or_authorize_citations():
    ctx = groups.group_context("C3", _case())
    local = groups.prepare_part(ctx, 1, PARTS[0])
    checked = _checked(ctx, PARTS, counter=True)
    before = groups.synthesis_input(ctx, PARTS, checked)
    ctx["result_comparison"] = results.comparison(*sample())
    assert groups.prepare_part(ctx, 1, PARTS[0]) == local
    after = groups.synthesis_input(ctx, PARTS, checked)
    assert before["source_map"] == after["source_map"] and before["relations"] == after["relations"]
    for data in (after, groups.synthesis_input(ctx, PARTS)):
        assert "A [T0]" in data["messages"][1]["content"] and "B [T1]" in data["messages"][1]["content"]
    for key in ("support_ids", "counter_ids", "source_ids", "evidence_ids", "source_refs"):
        raw = {"group_checks": _answer(after["relations"]), "output": {key: ["T0"]}}
        with pytest.raises(StoreError) as reject:
            groups.check_synthesis(json.dumps(raw), ctx, checked)
        assert reject.value.code == "case_group_unseen_source"
