"""Exact cross-packet deduplication keeps member identities and evidence directions."""

import json
from copy import deepcopy

import pytest
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.investigation_batch_projection import (
    plan_batches,
    prepare_batch_input,
    review_batch,
)
from app.socai2.investigation_compression import check_compression, share_observations
from pydantic import ValidationError
from test_socai2_investigation_batch_projection import (
    batched as batched,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import (
    context as context,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import (
    local_reviews,
    resize,
    response_for,
)
from test_socai2_investigation_batch_projection import (
    profile as profile,  # noqa: PLC0414
)


def repeated(batched):
    """Two distinct members have identical long, supported observations."""
    copy = batched.model_copy(deep=True)
    head, tail, other = copy.packets
    first = head.view["materials"][0]
    split, second = tail.view["materials"]
    assert split["alert"] == first["alert"] != second["alert"]
    tail.view["materials"].remove(split)
    del copy.sources[split["ref"]]
    value = "α🙂" * 160
    path = first["fields"][0]["path"]
    for material in (first, second):
        field = deepcopy(first["fields"][0])
        field["value"] = value
        material["fields"] = [field]
        source = copy.sources[material["ref"]]
        source.update(
            paths=[path],
            uses={path: field["uses"]},
            citations=[
                {
                    **{k: source[k] for k in ("alert_id", "material_id", "revision")},
                    "role": field["role"],
                    "path": path,
                }
            ],
        )
    for item in other.view["materials"]:
        for field in item["fields"]:
            if field["path"] == path:
                field["value"] = value
    for card in tail.view["history"]:
        card["alerts"] = [second["alert"]]
    return resize(copy)


def original_and_compact(context):
    plan = plan_batches(context)
    synthesis = plan.steps[2]
    assert synthesis.phase == "synthesis"
    assert synthesis.inputs[-2:] == ["shared_values", "value_ref"]
    old = plan.model_copy(deep=True)
    del old.steps[2].inputs[-2:]
    assert plan_batches(context, recorded=old) == old
    reviews = local_reviews(plan)
    original, old_schema, old_index = prepare_batch_input(
        context, old, old.steps[2], reviews
    )
    messages, schema, index = prepare_batch_input(context, plan, synthesis, reviews)
    assert old_index is None and schema == old_schema
    return original, messages, index, plan, reviews


def test_shared_values_keep_each_reference_and_exact_legacy_replay(batched):
    context = repeated(batched)
    frozen = context.model_dump_json()
    original, messages, meta, plan, reviews = original_and_compact(context)
    assert context.model_dump_json() == frozen
    assert (
        meta.before_bytes
        == len(encoded(original))
        > meta.after_bytes
        == len(encoded(messages))
    )
    (group,) = meta.groups
    step = plan.steps[2]
    assert (
        group.refs == step.field_refs and not meta.direct_refs and not meta.locator_refs
    )
    view = json.loads(messages[-1]["content"])
    table = view.pop("shared_values")
    assert list(table) == [group.key]
    for part in view["packets"]:
        for material in part["materials"]:
            for field in material["fields"]:
                field["value"] = table[field.pop("value_ref")]
    assert encoded(view) == encoded(json.loads(original[-1]["content"]))
    response = response_for(plan, step)
    assert not review_batch(json.dumps(response), plan, step, reviews).issues
    response[step.question]["relations"][0]["refs"][0] = group.key
    assert review_batch(json.dumps(response), plan, step, reviews).issues


@pytest.mark.parametrize("mode", ["messages", "input"])
def test_saved_index_is_bound_to_the_measured_request(batched, mode):
    context = repeated(batched)
    _, messages, meta, plan, _ = original_and_compact(context)
    step = plan.steps[2]
    request = {"wire": {mode: messages}, "compression": meta.model_dump(mode="json")}
    check_compression(request, step)
    for cause in (
        "removed",
        "count",
        "key",
        "subset",
        "duplicated",
        "swapped",
        "misplaced",
    ):
        bad = deepcopy(request)
        target = step
        record = bad["compression"]
        if cause == "removed":
            del bad["compression"]
        elif cause == "count":
            record["before_bytes"] += 1
        elif cause == "key":
            record["groups"][0]["key"] += "x"
        elif cause == "subset":
            record["groups"][0]["refs"].pop()
        elif cause == "duplicated":
            record["locator_refs"].append(step.field_refs[0])
        elif cause == "swapped":
            record["groups"][0]["refs"].reverse()
        else:
            target = plan.steps[0]
        with pytest.raises((StoreError, ValidationError)):
            check_compression(bad, target)


def project(user):
    return share_observations(
        [
            {"role": "system", "content": "s"},
            {"role": "user", "content": encoded(user).decode()},
        ],
        deepcopy(user),
    )


@pytest.mark.parametrize(
    "changed",
    [
        "exception",
        "counter",
        "unknown",
        "pending",
        "role",
        "purpose",
        "path",
        "withdrawn",
        "version",
        "short",
        "typed",
        "split",
    ],
)
def test_only_matching_whole_support_is_shared(batched, changed):
    original, _, _, _, _ = original_and_compact(repeated(batched))
    user = json.loads(original[1]["content"])
    a, b = (p["materials"][0] for p in user["packets"])
    item = b["fields"][0]
    if changed == "exception":
        item["value"] += "!"
    elif changed in {"counter", "unknown"}:
        # Even two identical counterexamples or unknowns remain inline.
        for row in (a, b):
            row["fields"][0]["direction"] = changed
    elif changed == "pending":
        b["new_alert_pending"] = True
    elif changed == "role":
        item["role"] = "source_label"
    elif changed == "purpose":
        item["uses"] = ["checked_support"]
    elif changed == "path":
        item["path"] += "/x"
    elif changed in {"withdrawn", "version"}:
        for row in (a, b):
            row["fields"][0]["uses"] = [
                "paused" if changed == "withdrawn" else "replacement_pending"
            ]
    elif changed == "short":
        for row in (a, b):
            row["fields"][0]["value"] = "ok"
    elif changed == "typed":
        for m, value in ((a, False), (b, 0)):
            m["fields"].append(
                {**m["fields"][0], "path": "/raw_json/flag", "value": value}
            )
    elif changed == "split":
        user["packets"][1]["materials"].append(deepcopy(a))
    messages, meta = project(user)
    assert meta is None and encoded(json.loads(messages[1]["content"])) == encoded(user)


def test_single_exception_and_locators_stay_outside_shared_group(batched):
    original, _, _, _, _ = original_and_compact(repeated(batched))
    user = json.loads(original[1]["content"])
    template = user["packets"][0]["materials"][0]
    extra = deepcopy(template)
    extra["alert"] = "a3"
    field = extra["fields"][0]
    field.update(direction="counter", ref="q1.m3.1", value=field["value"][:-1])
    background = {**field, "ref": "q1.m3.2", "direction": "context", "uses": []}
    del background["value"]
    extra["fields"].append(background)
    user["packets"][1]["materials"].append(extra)
    messages, meta = project(user)
    assert meta.direct_refs == [field["ref"]] and meta.locator_refs == [
        background["ref"]
    ]
    compact = json.loads(messages[1]["content"])
    assert compact["packets"][1]["materials"][-1] == extra
    assert compact["question"] == user["question"]
    for before, after in zip(user["packets"], compact["packets"], strict=True):
        assert before["gaps"] == after["gaps"] and before["finding"] == after["finding"]
