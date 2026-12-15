"""Use the real memory graph and frozen synthetic case with offline history lookups."""

from importlib import import_module
from pathlib import Path
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_context_contracts import (
    ContextProfile,
    MemoryContextRequest,
)
from app.socai2.investigation_context_inputs import read_materials, select_questions
from app.socai2.investigation_context_packets import ContextWork
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_context_history import (
    history as history,  # noqa: PLC0414 -- local vector and history doubles
)
from test_socai2_investigation_memory import FrozenRun, answer


@pytest.fixture
async def assemble(history, monkeypatch):
    # API and agents both own an app package. Load the adapter by its full path.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    graph = import_module("agents.app.investigation_v2.memory_graph")
    context = history.context
    question = context.questions[0].model_copy(update={"scope": context.scope})
    context.questions[:] = [question]
    run = FrozenRun(context)
    for row in run.rows:
        topic = history.materials[str(row["alert_id"])]["ocsf_json"]["process"]
        row["ocsf_json"]["process"].update(topic)
    await run.submit(run.question())
    await run.submit(
        answer(
            run.state.questions[0], support=[run.field()], counter=[run.field(row=1)]
        )
    )
    catalog = build_catalog(run.run_id, run.artifact_id, context)
    request = MemoryContextRequest(
        operation_key=uuid4(),
        run_id=run.run_id,
        context_artifact_id=run.artifact_id,
        expected_sequence=run.state.sequence,
        question_ids=[run.state.questions[0].question_id],
    )
    selections = await select_questions(run, run.state, request, context, catalog)
    rows = await read_materials(run, catalog, selections[0].members, context)

    async def prepare(limit=65536, *, use_history=False):
        settings = ContextProfile(
            max_packet_bytes=limit,
            max_concurrency=2,
            use_history=use_history,
            observation_paths=[
                "/ocsf_json/process/name",
                "/ocsf_json/process/cmd_line",
                "/raw_json/flags/0/a~1b~0c",
            ],
        )
        work = ContextWork(
            history, history.tenant, run.state, context, selections, rows, settings
        )
        completed = await graph.run_memory_graph(
            work, max_concurrency=settings.max_concurrency
        )
        packets = work.finish(completed)
        for packet in packets:
            assert packet.bytes_used == len(encoded(packet.view)) <= limit
        return work, packets

    return prepare


async def test_disabled_history_skips_even_an_explicit_source(assemble, monkeypatch):
    monkeypatch.setenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE", "")
    monkeypatch.setattr(
        "app.socai2.investigation_context_packets.recall_history",
        lambda *_: pytest.fail("unexpected history query"),
    )
    work, (packet,) = await assemble(use_history=False)
    assert work.history["status"] == "not_queried"
    assert work.history["gaps"] == [{"reason": "disabled"}]
    assert packet.view["materials"] and not packet.view["history"]


async def test_single_and_split_preserve_both_directions_and_falsey_fields(assemble):
    whole, (only,) = await assemble()
    split, packets = await assemble(only.bytes_used - 1)
    assert len(packets) == 2 and not whole.gaps and not split.gaps
    assert split.sources == whole.sources
    assert all(p.view["questions"] == only.view["questions"] for p in packets)
    members = [item for packet in packets for item in packet.view["materials"]]
    assert members == only.view["materials"]
    current = whole.state.questions[0].current_answer
    assert {
        (split.sources[item["ref"]]["material_id"], field["path"], role)
        for item in members
        for field in item["fields"]
        for role in field["uses"]
    } == {
        (str(ref.material_id), ref.path, direction)
        for direction in ("support", "counter")
        for ref in getattr(current, direction)
    }
    for member in members:
        values = {f["path"]: f["value"] for f in member["fields"]}
        pid = values["/ocsf_json/process/pid"]
        assert type(pid) is int and pid == 0
        assert values["/raw_json/flags/0/a~1b~0c"] is False
    with pytest.raises(StoreError, match="memory_context_incomplete"):
        split.finish([packets[0].number])


async def test_tiny_budget_marks_each_unrendered_source_as_a_gap(assemble):
    work, packets = await assemble(1)
    assert not packets and work.items
    assert {g["ref"] for g in work.gaps if g["reason"] == "packet_budget"} == set(
        work.items
    )
    for ref in work.items:
        assert work.sources[ref]["material_id"] and work.sources[ref]["paths"]


async def test_history_cannot_displace_a_full_packet_of_case_evidence(assemble):
    _, (required,) = await assemble()
    work, packets = await assemble(required.bytes_used, use_history=True)
    assert packets == [required] and not work.gaps
    assert work.history["status"] == "matched" and work.history["deferred"]


async def test_shared_history_card_never_names_alerts_outside_its_packet(assemble):
    _, (required,) = await assemble()
    work, packets = await assemble(required.bytes_used - 1, use_history=True)
    assert len(packets) == 2
    (match,) = work.history["items"]
    assert len(match["alert_ids"]) == 2
    assert any(p.view["history"] for p in packets)
    for packet in packets:
        for card in packet.view["history"]:
            assert card["role"] == "historical_reference"
            assert set(card["alerts"]) == {
                item["alert"]
                for item in packet.view["materials"]
                if item["question"] == card["question"]
            }
