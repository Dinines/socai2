"""Rebind only verified, unchanged packet reviews in an independent frozen context."""

from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2.baseline_store import digest, encoded
from app.socai2.investigation_batch_projection import plan_batches
from app.socai2.investigation_context_contracts import ContextPacket
from app.socai2.investigation_packet_reuse import decide_packets
from test_socai2_investigation_batch_projection import resize
from test_socai2_investigation_batch_service import (
    batched as batched,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    context as context,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    job as job,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    setup as setup,  # noqa: PLC0414
)


@pytest.fixture
def current(batched):
    return batched.model_copy(
        deep=True,
        update={
            "artifact_id": uuid4(),
            "sequence": batched.sequence + 1,
            "run_id": uuid4(),
        },
    )


def compare(current, batched, record):
    frozen = resize(current)
    return decide_packets(
        frozen, plan_batches(frozen), [(batched, record, {1, 2, 3, 4})]
    )


async def test_reordered_packet_and_rebound_alias_preserve_prior(job, batched, current):
    await job.run()
    record = await job.read()
    original = record.model_dump_json()
    first, second, other = current.packets
    q = first.view["questions"][0]["ref"]
    current.sources["q999"] = current.sources.pop(q)
    for packet in (first, second):
        packet.view["questions"][0]["ref"] = "q999"
        for item in packet.view["materials"] + packet.view["history"]:
            item["question"] = current.sources[item["ref"]]["question"] = "q999"
    material = first.view["materials"][0]
    current.sources["m999"] = current.sources.pop(material["ref"])
    material["ref"] = "m999"
    current.packets[:] = [
        second.model_copy(update={"number": 1}),
        first.model_copy(update={"number": 2}),
        other,
    ]
    decisions = compare(current, batched, record)
    assert [decision.step_number for decision in decisions] == [1, 2]
    assert [decision.reason for decision in decisions] == ["verified", "verified"]
    later, earlier = (decision.reuse for decision in decisions)
    assert (later.source_step_number, earlier.source_step_number) == (2, 1)
    assert earlier.source_response_id == record.attempts[0].response_id
    before = record.attempts[0].review.checks[0]
    after = earlier.review.checks[0]
    assert before.ref != after.ref and before.reason == after.reason
    assert earlier.refs == {before.ref: after.ref}
    assert original == record.model_dump_json()


async def test_whole_case_growth_only_checks_additional_packet(job, batched, current):
    await job.run()
    record = await job.read()
    clone = deepcopy(current.packets[0].view)
    clone["history"] = []
    material = clone["materials"][0]
    owner = current.sources[material["question"]]
    new_id = str(uuid4())
    owner["scope"]["alert_ids"].append(new_id)
    owner["pending_inflow_sequences"].append(current.sequence)
    owner["version"] += 1
    current.sources["m999"] = {
        **current.sources[material["ref"]],
        "alert_id": new_id,
        "alert": "a999",
        "material_id": str(uuid4()),
        "inflow_sequence": current.sequence,
        "uses": {},
        "citations": [],
    }
    material.update(ref="m999", alert="a999", new_alert_pending=True)
    for field in material["fields"]:
        field["uses"] = []
    current.packets.append(ContextPacket(number=4, bytes_used=1, view=clone))
    decisions = compare(current, batched, record)
    assert [d.reason for d in decisions] == ["verified", "verified", "new_or_changed"]
    assert decisions[-1].reuse is None


@pytest.mark.parametrize(
    "fault",
    ["usage", "request", "schema", "review", "response", "direction", "reference"],
)
async def test_invalid_origin_or_ambiguous_prose_rechecks_one_packet(
    job, batched, current, fault
):
    step = job.plan.steps[0]
    row = job.actions[step.number][step.question]
    if fault == "reference":
        row["gaps"] = [step.field_refs[0]]
    elif fault == "direction":
        row["checks"][step.field_refs[0]]["direction"] = "unknown"
    await job.run()
    record = await job.read()
    first = record.attempts[0]
    if fault == "usage":
        first.response["usage"]["total_tokens"] += 1
    elif fault in {"request", "schema"}:
        wire = first.request["wire"]
        if fault == "request":
            wire["messages"][1]["content"] = uuid4().hex
        else:
            wire["response_format"]["json_schema"]["schema"] = {}
        first.request["measurement"].update(
            body_sha256=digest(wire), wire_bytes=len(encoded(wire))
        )
    elif fault == "review":
        first.review.gaps.append(uuid4().hex)
    elif fault == "response":
        first.response["content"] = uuid4().hex
    elif fault == "reference":
        material = current.packets[0].view["materials"][0]
        current.sources["m999"] = current.sources.pop(material["ref"])
        material["ref"] = "m999"
    rejected, accepted = compare(current, batched, record)
    assert rejected.reuse is None
    assert rejected.reason == (
        "reference_changed" if fault == "reference" else "prior_unverified"
    )
    assert accepted.reason == "verified"


@pytest.mark.parametrize(
    "change",
    [
        "pending",
        "answer",
        "window",
        "uses",
        "inflow",
        "history",
        "revision",
        "observation_type",
    ],
)
async def test_matching_paths_cannot_hide_changed_inputs(job, batched, current, change):
    if change == "inflow":
        for ctx in (batched, current):
            member = next(
                m
                for m in ctx.packets[1].view["materials"]
                if not any(f["uses"] for f in m["fields"])
            )
            member["new_alert_pending"] = True
            ctx.sources[member["ref"]]["inflow_sequence"] = ctx.sequence
            ctx.sources[member["question"]]["pending_inflow_sequences"] = [ctx.sequence]
            ctx.packets[:] = resize(ctx).packets
    await job.run()
    record = await job.read()
    packets = current.packets[:2]
    affected = {1, 2}
    first = packets[0].view["materials"][0]
    source = current.sources[first["ref"]]
    if change in {"pending", "answer"}:
        amendment = uuid4().hex
        for packet in packets:
            q = packet.view["questions"][0]
            if change == "pending":
                q["pending"] = [amendment]
            else:
                q["answer"]["answer"] = amendment
    elif change == "window":
        current.sources[first["question"]]["scope"]["window_end"] = uuid4().hex
    elif change == "uses":
        affected = {1}
        field = first["fields"][0]
        field["uses"] = ["counter"]
        source["uses"][field["path"]] = field["uses"]
    elif change == "inflow":
        affected = {2}
    elif change == "history":
        affected = {p.number for p in packets if p.view["history"]}
        for item in current.history["items"]:
            item["reference"]["content_sha256"] = uuid4().hex
    elif change == "revision":
        for item in current.sources.values():
            if item.get("alert_id") == source["alert_id"]:
                item["revision"] += 1
                for citation in item["citations"]:
                    citation["revision"] = item["revision"]
    elif change == "observation_type":
        affected = set()
        for packet in current.packets:
            for item in packet.view["materials"]:
                for field in item["fields"]:
                    if type(field["value"]) is int:
                        field["value"] = float(field["value"])
                        if packet.number <= 2:
                            affected.add(packet.number)
    decisions = compare(current, batched, record)
    expected = (
        "new_or_changed"
        if change in {"revision", "observation_type"}
        else "context_changed"
    )
    assert affected
    assert [d.reason for d in decisions] == [
        expected if d.step_number in affected else "verified" for d in decisions
    ]
