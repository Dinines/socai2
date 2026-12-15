"""Cross-run selection uses old answers only while they remain applicable."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_context import pending_request, read_context
from app.socai2.investigation_context_contracts import (
    ContextProfile,
    MemoryContextRequest,
    PendingContextRequest,
    PreparedContext,
)
from app.socai2.investigation_context_inputs import read_materials, select_questions
from app.socai2.investigation_context_packets import ContextWork
from app.socai2.investigation_continuations import build_continuations, read_plan
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_inflow import run as run  # noqa: PLC0414
from test_socai2_investigation_memory import answer
from test_socai2_investigation_recheck import LinkedRuns
from test_socai2_investigation_recheck import linked as linked  # noqa: PLC0414
from test_socai2_investigation_replacement import pending as pending  # noqa: PLC0414


async def prepare_pair(runs, *, limit=65536):
    target = runs.target
    request = MemoryContextRequest(
        operation_key=uuid4(),
        run_id=target.run_id,
        context_artifact_id=target.artifact_id,
        expected_sequence=runs.state.sequence,
        question_ids=[runs.state.questions[0].question_id],
    )
    context = target.context
    catalog = build_catalog(request.run_id, request.context_artifact_id, context)
    selected = await select_questions(runs, runs.state, request, context, catalog)
    rows = await read_materials(runs, catalog, selected[0].members, context)
    profile = ContextProfile(
        max_packet_bytes=limit,
        max_concurrency=1,
        use_history=False,
        observation_paths=["/ocsf_json/process/pid"],
    )
    work = ContextWork(None, uuid4(), runs.state, context, selected, rows, profile)
    batches = work.plan(await work.required(), await work.recall())
    for n in batches:
        work.render(n)
    packets = work.finish(batches)
    return work, packets


async def test_new_arrivals_have_distinct_pending_sources_without_reusing_answer(
    linked,
):
    work, (packet,) = await prepare_pair(linked)
    assert not work.gaps
    (q,) = packet.view["questions"]
    assert q["applicability"] == "needs_review"
    assert "answer" not in q
    src = work.sources[q["ref"]]
    assert src["answer_sequence"] is None
    assert (
        src["previous_answer_sequences"]
        == linked.state.questions[0].previous_answer_sequences
    )
    added = {str(m.alert_id): b.sequence for b in linked.state.inflows for m in b.added}
    members = packet.view["materials"]
    assert {
        work.sources[m["ref"]]["alert_id"]: work.sources[m["ref"]]["inflow_sequence"]
        for m in members
        if m.get("new_alert_pending")
    } == added
    assert any("paused" in field["uses"] for m in members for field in m["fields"])
    assert not any("support" in field["uses"] for m in members for field in m["fields"])

    await linked.submit(linked.request())
    work, (packet,) = await prepare_pair(linked)
    assert not work.gaps
    (q,) = packet.view["questions"]
    assert q["answer"]["answer"] == linked.state.questions[0].current_answer.answer
    assert all("new_alert_pending" not in m for m in packet.view["materials"])
    assert work.sources[q["ref"]]["pending_inflow_sequences"] == []


async def test_only_explicit_continuation_can_use_previous_question(linked):
    linked.target.context.update_context.pop("question_continuation")
    with pytest.raises(StoreError, match="memory_recheck_link"):
        await prepare_pair(linked)


async def test_changed_material_only_exposes_new_field_as_pending(pending):
    work, (packet,) = await prepare_pair(pending)
    assert not work.gaps
    (q,) = packet.view["questions"]
    assert "answer" not in q
    current = {str(row["alert_id"]): row for row in pending.target.rows}
    expected = {
        (r.previous.alert_id, r.previous.path)
        for r in pending.state.questions[0].pending_revision_fields
    }
    observed = set()
    for m in packet.view["materials"]:
        source = work.sources[m["ref"]]
        row = current[source["alert_id"]]
        assert source["material_id"] == str(row["id"])
        for field in m["fields"]:
            key = row["alert_id"], field["path"]
            if key not in expected:
                assert field["uses"] == []
                continue
            assert field["uses"] == ["replacement_pending"]
            assert (
                field["value"]
                == row["ocsf_json"]["process"][field["path"].split("/")[-1]]
            )
            observed.add(key)
    assert observed == expected


async def test_readback_checks_saved_identity_hash_and_packet_sizes(linked):
    work, packets = await prepare_pair(linked)
    snapshot = PreparedContext(
        artifact_id=uuid4(),
        case_id=linked.state.case_id,
        run_id=linked.target.run_id,
        context_artifact_id=linked.target.artifact_id,
        sequence=linked.state.sequence,
        scope_revision=linked.target.context.case["scope_revision"],
        actor_id=linked.original.actor_id,
        captured_at=datetime.now(UTC),
        profile=work.profile,
        mode="single",
        coverage="complete",
        sources=work.sources,
        packets=packets,
        gaps=work.gaps,
        history=work.history,
    )
    body = snapshot.model_dump(mode="json")
    row = {
        "material_state": "complete",
        "blob_ref": None,
        "content_json": body,
        "size_bytes": len(encoded(body)),
        "sha256": digest(body),
        "created_by": snapshot.actor_id,
        "captured_at": snapshot.captured_at,
    }
    store = Mock(where=lambda table, *clauses: clauses, one=AsyncMock(return_value=row))
    assert await read_context(store, snapshot.case_id, snapshot.artifact_id) == snapshot
    with pytest.raises(StoreError, match="memory_context_invalid"):
        await read_context(store, snapshot.case_id, uuid4())
    body["packets"][0]["bytes_used"] += 1
    with pytest.raises(StoreError, match="memory_context_invalid"):
        await read_context(store, snapshot.case_id, snapshot.artifact_id)
    row.update(size_bytes=len(encoded(body)), sha256=digest(body))
    with pytest.raises(StoreError, match="memory_context_invalid"):
        await read_context(store, snapshot.case_id, snapshot.artifact_id)


async def test_split_omitted_support_is_not_attributed_to_included_counter(run):
    await run.submit(run.question())
    long = run.field("/ocsf_json/process/name")
    short = run.field()
    limit = 4096
    run.rows[0]["ocsf_json"]["process"]["name"] = uuid4().hex * (limit // 16)
    await run.submit(answer(run.state.questions[0], support=[long], counter=[short]))
    work, packets = await prepare_pair(LinkedRuns(run, run, []), limit=limit)
    (gap,) = work.gaps
    assert gap["reason"] == "packet_budget"
    blocked = work.sources[gap["ref"]]
    assert [ref["path"] for ref in blocked["citations"]] == [long.path]
    assert blocked["uses"] == {long.path: ["support"]}
    (included,) = [
        work.sources[m["ref"]]
        for p in packets
        for m in p.view["materials"]
        if work.sources[m["ref"]]["material_id"] == str(short.material_id)
    ]
    assert [ref["path"] for ref in included["citations"]] == [short.path]
    assert included["uses"] == {short.path: ["counter"]}


async def test_run_only_request_requires_a_valid_pending_plan(linked):
    state, target = linked.state, linked.target
    request = PendingContextRequest(operation_key=uuid4(), run_id=target.run_id)
    with pytest.raises(StoreError, match="memory_continuation_not_found"):
        pending_request(request, target.artifact_id, target.context, state)

    context = target.context.model_copy(update={"update_context": {}})
    plan = await build_continuations(linked, state, context)
    context.update_context["memory_continuations"] = plan.model_dump(mode="json")
    with pytest.raises(StoreError, match="memory_continuation_blocked"):
        pending_request(request, target.artifact_id, context, state)

    original = state.questions[0]
    context.questions[1] = context.questions[1].model_copy(
        update={"id": original.question_key}
    )
    plan = await build_continuations(linked, state, context)
    frozen = plan.model_dump(mode="json")
    context.update_context["memory_continuations"] = frozen
    assert pending_request(
        request, target.artifact_id, context, state
    ) == MemoryContextRequest(
        run_id=target.run_id,
        operation_key=request.operation_key,
        expected_sequence=state.sequence,
        context_artifact_id=target.artifact_id,
        question_ids=[original.question_id],
    )
    frozen["case_id"] = str(uuid4())
    with pytest.raises(StoreError, match="memory_recheck_link"):
        read_plan(context)
    frozen["case_id"] = str(state.case_id)
    frozen["entries"].append(frozen["entries"][0])
    with pytest.raises(StoreError, match="memory_recheck_link"):
        read_plan(context)
