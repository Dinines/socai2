"""A completed first check may survive a later C6 transport interruption."""

from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from test_socai2_activity_flow_pg import Gateway
from test_socai2_war_room_investigate_pg import PG, _action, manual_http_site

from app.socai2 import investigation_finalization_proof as proof
from app.socai2.baseline_store import RES, R, StoreError
from app.socai2.investigation_task_memory import _binding
from app.socai2.investigation_war_room_options import candidate_key

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG, reason="requires a dedicated local PG profile"),
]


async def _request(client, path):
    question = await client.post(
        path + "/questions",
        json={"operation_key": str(uuid4()), "proposition": uuid4().hex},
    )
    qid = question.raise_for_status().json()["question_id"]
    pending = await _action(client, path, qid)
    request = await client.post(
        f"{path}/questions/{qid}/investigate",
        json={"operation_key": str(uuid4()), "expected_version": pending["version"]},
    )
    return qid, UUID(request.raise_for_status().json()["task_id"])


def _confirmation(option_id, version):
    return {
        "operation_key": str(uuid4()),
        "option_id": str(option_id),
        "expected_version": version,
        "reason": "已复核本题原件和适用范围。",
        "checks": [],
    }


async def _run_state(store, flow, run_id):
    row = await store.one(
        select(R.c.state).where(
            *store.where(R, R.c.case_id == flow.cid, R.c.id == run_id)
        )
    )
    return row["state"]


async def _judgment(flow):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case = await store.case(flow.cid, lock=False)
        rows = await store.db.execute(
            select(RES.c.id).where(*store.where(RES, RES.c.case_id == flow.cid))
        )
        return case["current_assessment_id"], set(rows.scalars())


@pytest.mark.parametrize("question_timeout", [False, True])
async def test_question_before_interrupted_c6(monkeypatch, tmp_path, question_timeout):
    async with manual_http_site(monkeypatch, tmp_path, with_catalog=True) as site:
        flow, client, path, _ = site
        previous = await _judgment(flow)
        assert previous[0] and previous[1]
        qid, task_id = await _request(client, path)
        url = f"{path}/questions/{qid}/confirm"
        measure, complete = Gateway.measure, Gateway.complete
        during = []

        async def metered(self, wire, stage):
            self.stage = stage
            return await measure(self, wire, stage)

        async def send(self, wire, timeout):
            name = wire.get("response_format", {}).get("json_schema", {}).get("name")
            if question_timeout and name == "investigation_answers":
                raise TimeoutError()
            if self.stage != "C6":
                return await complete(self, wire, timeout)
            status = await _action(client, path, qid)
            assert (
                not status["candidates"]
                and status["candidate_reason"] == "no_candidate"
            )
            progress = status["investigation"]
            during.append(progress["state"])
            if not question_timeout:
                check = await flow.read.read_investigation_task_memory(
                    flow.tenant, flow.cid, task_id, UUID(progress["run_id"])
                )
                key = candidate_key(
                    flow.cid, UUID(qid), status["version"], check.candidate_source
                )
                early = await client.post(
                    url, json=_confirmation(key, status["version"])
                )
                assert early.status_code == 409
            raise TimeoutError()

        monkeypatch.setattr(Gateway, "measure", metered)
        monkeypatch.setattr(Gateway, "complete", send)
        _, _, outcome, result = await flow.dispatch(task_id)
        if question_timeout:
            action = await _action(client, path, qid)
            assert action["investigation"]["state"] == "unknown"
            assert (
                action["candidate_reason"] == "no_candidate"
                and not action["candidates"]
            )
            saved = await flow.read.read_investigation_task_memory(
                flow.tenant, flow.cid, task_id, result["latest_run_id"]
            )
            assert saved.state == "unknown" and saved.candidate_source is None
            return
        assert outcome.outcome == "unknown" and result["status"] == "failed"
        assert during == ["running"]
        run_id = result["latest_run_id"]
        calls = dict(flow.calls)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            with pytest.raises(StoreError, match="analysis_run_outcome_mismatch"):
                await _binding(store, flow.cid, task_id, run_id)
            assert await _run_state(store, flow, run_id) == "unknown"
            steps = proof.RunSteps.__table__
            rows = (
                (
                    await store.db.execute(
                        select(steps)
                        .where(*store.where(steps, steps.c.run_id == run_id))
                        .order_by(steps.c.seq)
                    )
                )
                .mappings()
                .all()
            )
            # A failed earlier stage or a missing routing receipt is not C6-only.
            for other in (
                [
                    {**s, "state": "failed"} if s["stage_code"] == "C3" else s
                    for s in rows
                ],
                [s for s in rows if s["stage_code"] != "C4.routing"],
            ):
                with pytest.raises(StoreError, match="memory_candidate_unavailable"):
                    proof._chronology(other)
        action = await _action(client, path, qid)
        assert await _judgment(flow) == previous
        memory = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
        q = next(q for q in memory.questions if str(q.question_id) == qid)
        assert not q.current_answer
        assert action["candidate_reason"] is None
        assert action["investigation"]["state"] == "checked"
        assert action["investigation"]["stop_reason"] == "case_finalization_incomplete"
        (option,) = action["candidates"]
        assert option["fields"] and not option["required_checks"]
        command = _confirmation(option["option_id"], action["version"])
        # A previously returned option must still be checked at commit time.
        with patch.object(proof, "locally_ended", AsyncMock(return_value=False)):
            blocked = await _action(client, path, qid)
            assert (
                not blocked["candidates"]
                and blocked["candidate_reason"] == "no_candidate"
            )
            assert (
                blocked["investigation"]["stop_reason"] == "memory_candidate_unverified"
            )
            assert (await client.post(url, json=command)).status_code == 409

        receipt = (await client.post(url, json=command)).raise_for_status().json()
        assert receipt["sequence"] == memory.sequence + 1
        assert (
            await client.post(url, json=command)
        ).raise_for_status().json() == receipt
        saved = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
        answer = next(
            q for q in saved.questions if str(q.question_id) == qid
        ).current_answer
        assert answer.confirmation.first_check.task_id == task_id
        assert answer.confirmation.first_check.run_id == run_id
        after = await _action(client, path, qid)
        assert (
            not after["candidates"] and after["candidate_reason"] == "candidate_stale"
        )
        assert after["version"] > action["version"]
        obsolete = {**command, "operation_key": str(uuid4())}
        assert (await client.post(url, json=obsolete)).status_code == 409
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            assert await _run_state(store, flow, run_id) == "unknown"
        assert await _judgment(flow) == previous
        assert dict(flow.calls) == calls
