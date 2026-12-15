"""Use a dedicated local disposable PG profile. Never contact an actual model."""

import os
from uuid import uuid4

import pytest
from app.socai2.baseline_store import F, StoreError
from app.socai2.investigation_hindsight_contracts import MemoryRefreshRequest
from app.socai2.investigation_memory_contracts import (
    CorrectField,
    FieldRef,
    OpenHumanQuestion,
)
from app.socai2.investigation_war_room_direction_contracts import (
    DirectionChoice,
    DirectionReviewBody,
)
from app.socai2.investigation_war_room_directions import (
    apply_direction_review,
    read_direction_reviews,
)
from pydantic import ValidationError
from socai2_direction_fixture import (
    PATHS,
    DisagreeingPlugin,
    next_packet,
    seed_disputes,
)
from sqlalchemy import func, select
from test_socai2_war_room_investigate_pg import manual_http_site

PG = os.environ.get("SOCAI2_DIRECTION_REVIEW_PG")


def test_explicit_direction_contract():
    valid = {
        "operation_key": uuid4(),
        "option_id": uuid4(),
        "expected_version": 1,
        "decisions": [{"ref": "a", "direction": "unknown", "reason": "尚未核实"}],
        "verdict": "unresolved",
        "answer": "暂不决定",
        "change_reason": "缺少说明",
        "gaps": ["确认范围"],
        "next_step": "查询原记录",
    }
    DirectionReviewBody.model_validate(valid)
    for change in (
        {"source_id": uuid4()},
        {"actor_id": uuid4()},
        {"support": []},
        {"decisions": []},
        {"decisions": valid["decisions"] * 2},
        {"verdict": "refuted"},
        {"gaps": []},
        {"next_step": None},
        {"expected_version": True},
        {"answer": " "},
    ):
        with pytest.raises(ValidationError):
            DirectionReviewBody.model_validate({**valid, **change})


def explicit_body(option, version):
    # These are choices in this controlled simulation, never application defaults.
    choices = {PATHS[0]: "support", PATHS[1]: "counter", PATHS[2]: "unknown"}
    return DirectionReviewBody(
        operation_key=uuid4(),
        option_id=option.option_id,
        expected_version=version,
        decisions=[
            DirectionChoice(
                ref=item.ref,
                direction=choices[item.field.path],
                reason="模拟复核 " + item.ref,
            )
            for item in option.items
        ],
        verdict="unresolved",
        answer="模拟复核后仍有待查项",
        change_reason="两项方向已核，一项待核",
        gaps=["缺少确认"],
        next_step="补充结果",
    )


async def checks(flow, qid, rid):
    tenant, case, actor = flow.tenant, flow.cid, flow.actor

    async def get(question=qid, cid=case):
        async with flow.read.transaction(tenant, readonly=True) as store:
            return await read_direction_reviews(store, cid, question_id=question)

    async def submit(request, question=qid, cid=case):
        async with flow.service.transaction(tenant) as store:
            await flow.service.actor(store, actor)
            return await apply_direction_review(store, cid, question, request, actor)

    async def status():
        async with flow.read.transaction(tenant, readonly=True) as store:
            row = await store.case(case, lock=False)
            count = await store.db.scalar(
                select(func.count())
                .select_from(F)
                .where(
                    *store.where(
                        F,
                        F.c.case_id == case,
                        F.c.kind.in_(("model_request", "model_response")),
                    )
                )
            )
            return row["current_assessment_id"], count

    # Exact case/question discovery, independent of another question's revision.
    other = await flow.service.write_investigation_memory(
        tenant,
        case,
        OpenHumanQuestion(
            operation_key=uuid4(),
            proposition="另一独立问题",
            next_step="待查",
        ),
        actor=actor,
    )
    (other_id,) = other.affected_question_ids
    other_before = await get(other_id)
    (sibling,) = other_before.questions
    assert sibling.unavailable_reason == "source_unavailable" and sibling.options == []
    assert len((await get(None)).questions) == 2
    current = await flow.read.read_investigation_memory(tenant, case)
    page = await get()
    (item,) = page.questions
    (option,) = item.options
    assert item.unavailable_reason is None and not item.reviews
    assert item.question_id == qid and option.run_id == flow.initial_run
    assert [f.path for f in option.retained_support] == [PATHS[3]]
    assert [f.path for f in option.retained_counter] == [PATHS[4]]
    assert {f.field.path for f in option.items} == set(PATHS[:3])
    assert option.prior_answer_sequence == current.questions[0].current_answer.sequence
    before = await flow.read.read_investigation_refresh(tenant, case, rid)
    assert await get() == page

    preview = explicit_body(option, item.version)
    with pytest.raises(StoreError, match="memory_question_not_found"):
        await get(uuid4())
    with pytest.raises(StoreError, match="memory_question_not_found"):
        await submit(preview, uuid4())
    with pytest.raises(StoreError, match="memory_version_conflict"):
        await submit(preview, other_id)
    for change, code in (
        ({"decisions": preview.decisions[:-1]}, "memory_dispute_coverage"),
        ({"option_id": uuid4()}, "memory_option_stale"),
        ({"expected_version": item.version - 1}, "memory_version_conflict"),
    ):
        with pytest.raises(StoreError, match=code):
            await submit(preview.model_copy(update=change))
    assert await flow.read.read_investigation_memory(tenant, case) == current

    # A second refresh at the same question version retires the first option.
    saved = await next_packet(flow, qid)
    second = await flow.service.refresh_investigation_question(
        tenant,
        case,
        MemoryRefreshRequest(
            operation_key=uuid4(),
            prepared_artifact_id=saved.artifact_id,
            question_id=qid,
        ),
        actor=actor,
        gateway=DisagreeingPlugin(),
    )
    immutable = await flow.read.read_investigation_refresh(
        tenant, case, second.refresh_id
    )
    original_status = await status()
    with pytest.raises(StoreError, match="memory_option_stale"):
        await submit(preview)
    (item,) = (await get()).questions
    (latest,) = item.options
    assert (
        latest.option_id != option.option_id
        and item.version == preview.expected_version
    )
    body = explicit_body(latest, item.version)
    receipt = await submit(body)
    assert receipt.sequence == current.sequence + 1
    assert receipt.operation_key == body.operation_key and receipt.question_id == qid
    assert await submit(body) == receipt
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await submit(body.model_copy(update={"change_reason": "不同意图"}))
    with pytest.raises(StoreError, match="memory_version_conflict"):
        await submit(body.model_copy(update={"operation_key": uuid4()}))
    after = await get()
    (updated,) = after.questions
    (record,) = updated.reviews
    assert after.sequence == receipt.sequence and updated.version == item.version + 1
    assert not updated.options and updated.unavailable_reason is None
    assert record.version == updated.version and record.sequence == receipt.sequence
    assert record.actor_id == actor.user_id and record.option == latest
    for key in ("decisions", "answer", "verdict", "change_reason", "next_step", "gaps"):
        assert getattr(record, key) == getattr(body, key)
    assert (await get(other_id)).questions == other_before.questions
    assert (
        await flow.read.read_investigation_memory(
            tenant, case, sequence=current.sequence
        )
        == current
    )
    state = await flow.read.read_investigation_memory(tenant, case)
    answer = state.questions[0].current_answer
    assert {f.path for f in answer.support} == {PATHS[0], PATHS[3]}
    assert {f.path for f in answer.counter} == {PATHS[1], PATHS[4]}
    packet = await next_packet(flow, qid)
    view = packet.packets[0].view
    assert view["questions"][0]["answer"]["answer"] == body.answer
    uses = {f["path"]: f["uses"] for m in view["materials"] for f in m["fields"]}
    assert [uses[p] for p in PATHS] == [
        ["support"],
        ["counter"],
        ["reviewed_unknown"],
        ["support"],
        ["counter"],
    ]
    # A later correction must not change the original record or its replay key.
    retired = latest.retained_counter[0]
    await flow.service.write_investigation_memory(
        tenant,
        case,
        CorrectField(
            operation_key=uuid4(),
            field=FieldRef(material_id=retired.material_id, path=retired.path),
            reason="模拟更正",
        ),
        actor=actor,
    )
    (final,) = (await get()).questions
    assert final.reviews == updated.reviews and not final.options
    assert await submit(body) == receipt
    assert await flow.read.read_investigation_refresh(tenant, case, rid) == before
    assert (
        await flow.read.read_investigation_refresh(tenant, case, second.refresh_id)
        == immutable
    )
    assert await status() == original_status


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="requires a dedicated isolated PG profile")
async def test_direction_review_pg(monkeypatch, tmp_path):
    async with manual_http_site(
        monkeypatch,
        tmp_path,
        profile=PG,
        member="hindsight",
        with_catalog=True,
    ) as site:
        flow, _, _, _ = site
        await checks(flow, *await seed_disputes(flow))
