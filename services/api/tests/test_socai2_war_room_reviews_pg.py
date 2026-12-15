"""Exercise the native HTTP endpoints against a disposable, private PostgreSQL database."""

import os
from uuid import uuid4

import pytest
from app.socai2.investigation_stage_report import StageReportRequest
from investigation_http.adapters.identity import BusinessContext
from investigation_http.main import app
from socai2_direction_fixture import seed_disputes
from test_socai2_activity_flow_pg import Flow
from test_socai2_war_room_investigate_pg import manual_http_site

PROFILE = os.environ.get("SOCAI2_WAR_ROOM_REVIEWS_PG")


async def _prepare(flow):
    current = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    request = StageReportRequest(
        operation_key=uuid4(),
        run_id=flow.initial_run,
        context_artifact_id=flow.original.questions[0].origin.context_artifact_id,
        expected_sequence=current.sequence,
    )

    async def submit():
        return await flow.service.prepare_investigation_stage_report(
            flow.tenant,
            flow.cid,
            request,
            actor=flow.actor,
        )

    receipt = await submit()
    assert await submit() == receipt
    return str(receipt.report_id)


async def _assessment(flow):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        return (await store.case(flow.cid, lock=False))["current_assessment_id"]


def _review(question):
    (option,) = question["options"]
    assert len(option["retained_support"]) == len(option["retained_counter"]) == 1
    assert len(option["items"]) == 3
    return {
        "operation_key": str(uuid4()),
        "option_id": option["option_id"],
        "expected_version": question["version"],
        "decisions": [
            {"ref": item["ref"], "direction": direction, "reason": uuid4().hex}
            for item, direction in zip(
                option["items"], ["support", "counter", "unknown"], strict=True
            )
        ],
        "verdict": "unresolved",
        "answer": uuid4().hex,
        "change_reason": uuid4().hex,
        "gaps": [uuid4().hex],
        "next_step": uuid4().hex,
    }


async def _reject_invalid_requests(flow, client, url, body):
    assert (
        await client.post(url, json=body | {"actor_id": str(uuid4())})
    ).status_code == 422
    assert (await client.post(url, json=body | {"source": {}})).status_code == 422
    assert (
        await client.post(url, json=body | {"decisions": body["decisions"][:-1]})
    ).status_code == 422
    assert (
        await client.post(url, json=body | {"option_id": str(uuid4())})
    ).status_code == 409
    assert (
        await client.post(url, json=body | {"expected_version": 1})
    ).status_code == 409
    context = app.state.business_context
    try:
        app.state.business_context = BusinessContext(flow.tenant, uuid4(), uuid4().hex)
        assert (await client.post(url, json=body)).status_code == 403
    finally:
        app.state.business_context = context


async def _reject_cross_case(flow, client, base, first, qid, body):
    another = Flow(
        flow.service.sessions.kw["bind"],
        flow.read.sessions.kw["bind"],
        flow.tenant,
        flow.actor,
        "exception",
    )
    await another.baseline()
    other = base.replace(str(flow.cid), str(another.cid))
    before = (await client.get(other)).raise_for_status().json()
    assert (
        await client.get(other + "/stage-reports", params={"report_id": first})
    ).status_code == 404
    assert (
        await client.get(other + "/direction-reviews", params={"question_id": qid})
    ).status_code == 404
    url = other + f"/questions/{qid}/direction-reviews"
    assert (await client.post(url, json=body)).status_code == 404
    assert (await client.get(other)).raise_for_status().json() == before


@pytest.mark.skipif(
    not PROFILE, reason="requires a dedicated local War Room PG profile"
)
@pytest.mark.asyncio
async def test_direction_decision_preserves_formal_history_and_frozen_stages(
    monkeypatch, tmp_path
):
    async with manual_http_site(
        monkeypatch,
        tmp_path,
        profile=PROFILE,
        member="warroom",
        with_catalog=True,
    ) as (flow, client, base, _):
        reports, reviews = base + "/stage-reports", base + "/direction-reviews"
        assessment = await _assessment(flow)
        assert (await client.get(reports)).raise_for_status().json() == {
            "case_id": str(flow.cid),
            "reports": [],
            "report": None,
        }
        first = await _prepare(flow)
        qid, _ = await seed_disputes(flow)
        manual = (
            (
                await client.post(
                    base + "/questions",
                    json={"operation_key": str(uuid4()), "proposition": uuid4().hex},
                )
            )
            .raise_for_status()
            .json()
        )
        second = await _prepare(flow)
        original = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
        current = (await client.get(reports)).raise_for_status().json()
        previous = (
            (await client.get(reports, params={"report_id": first}))
            .raise_for_status()
            .json()
        )
        assert [item["report_id"] for item in current["reports"]] == [second, first]
        assert previous["reports"] == current["reports"]
        assert (
            previous["report"]["report_id"] == first
            and current["report"]["report_id"] == second
        )
        assert (
            previous["report"]["publication"]
            == current["report"]["publication"]
            == "draft"
        )
        assert len(previous["report"]["questions"]) == 1
        prior, free = current["report"]["questions"]
        assert (
            prior["answer_sequence"]
            != previous["report"]["questions"][0]["answer_sequence"]
        )
        assert (
            free["answer"] is free["answer_sequence"] is None
            and free["status"] == "unanswered"
        )
        assert not free["support"] and not free["counter"]
        assert (
            await client.get(reports, params={"report_id": uuid4()})
        ).status_code == 404
        assert (
            await client.get(reports, params={"tenant_id": uuid4()})
        ).status_code == 422
        assert (
            await client.get(reviews, params={"question_id": [qid, qid]})
        ).status_code == 422
        assert (
            await client.get(reviews, params={"question_id": uuid4()})
        ).status_code == 404
        questions = (await client.get(reviews)).raise_for_status().json()["questions"]
        assert {q["question_id"] for q in questions} == {
            str(qid),
            manual["question_id"],
        }
        free = next(q for q in questions if q["question_id"] == manual["question_id"])
        assert (
            not free["options"] and free["unavailable_reason"] == "source_unavailable"
        )
        params = {"question_id": qid}
        page = (await client.get(reviews, params=params)).raise_for_status().json()
        (question,) = page["questions"]
        assert question["question_id"] == str(qid) and not question["reviews"]
        body = _review(question)
        url = base + f"/questions/{qid}/direction-reviews"
        await _reject_invalid_requests(flow, client, url, body)
        await _reject_cross_case(flow, client, base, first, qid, body)
        assert (
            await flow.read.read_investigation_memory(flow.tenant, flow.cid) == original
        )
        receipt = (await client.post(url, json=body)).raise_for_status().json()
        assert receipt == {
            "case_id": str(flow.cid),
            "question_id": str(qid),
            "operation_key": body["operation_key"],
            "sequence": original.sequence + 1,
        }
        assert (await client.post(url, json=body)).raise_for_status().json() == receipt
        assert (
            await client.post(url, json=body | {"answer": uuid4().hex})
        ).status_code == 409
        assert (
            await client.post(url, json=body | {"operation_key": str(uuid4())})
        ).status_code == 409
        updated = (await client.get(reviews, params=params)).raise_for_status().json()
        (revised,) = updated["questions"]
        (record,) = revised["reviews"]
        assert not revised["options"] and record["option"] == question["options"][0]
        assert record["actor_id"] == str(flow.actor.user_id)
        assert record["sequence"] == updated["sequence"] == receipt["sequence"]
        assert record["version"] == revised["version"] == question["version"] + 1
        for field in (
            "verdict",
            "answer",
            "change_reason",
            "gaps",
            "next_step",
            "decisions",
        ):
            assert record[field] == body[field]
        stored = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
        assert stored.sequence == receipt["sequence"]
        answer = stored.questions[0].current_answer
        assert (
            answer.sequence == receipt["sequence"] and answer.answer == body["answer"]
        )
        assert stored.questions[1] == original.questions[1]
        assert len(answer.support) == len(answer.counter) == 2
        assert (await client.get(reports)).raise_for_status().json() == current
        assert (
            await client.get(reports, params={"report_id": first})
        ).raise_for_status().json() == previous
        assert await _assessment(flow) == assessment
