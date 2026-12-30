"""Direct reads after real feedback and adoption writes in isolated PostgreSQL."""

from dataclasses import replace
from uuid import uuid4

import pytest
import test_socai2_changes_pg as changes
from app.socai2.case_adoption_contracts import HumanAssessmentRequest
from app.socai2.case_allocation_policy import CaseAllocationPolicy
from app.socai2.experience_recommendations import recommendations
from test_socai2_activity_snapshot_pg import _material
from test_socai2_feedback_reviews_pg import REVIEW, client, seen, submit

flow = changes.flow
pytestmark = [pytest.mark.asyncio, changes.reviews]


async def material(f, alert, revision=2, *, original=None):
    async with f.cases.transaction(f.tenant) as store:
        return await _material(
            store,
            alert,
            {
                "detection": {},
                "ocsf_json": {
                    "process": {"name": "worker"},
                    "activity": {"action": "start"},
                },
                "raw_json": {"source": "lyc-review", "uid": str(original or alert)},
            },
            revision,
        )


async def read(f):
    async with f.cases.transaction(f.tenant) as store:
        return (await recommendations(store)).items


async def feedback(api, *alerts, disposition="false_positive"):
    command = submit(*[await seen(api, aid) for aid in alerts], disposition=disposition)
    (await api.post(REVIEW, json=command)).raise_for_status()
    (await api.post(REVIEW, json=command)).raise_for_status()


async def test_independent_feedback_and_conflict(flow):
    f = flow
    a, b, c, d, e = f.moving, f.other, uuid4(), uuid4(), uuid4()
    await f.add(f.old, c, "low")
    await f.add(uuid4(), d, "low")
    await f.add(uuid4(), e, "low")
    for aid in (a, b, c, d, e):
        await material(f, aid, original=a if aid == d else None)
    async with client(f) as api:
        await feedback(api, a, b)
        assert not await read(f)
        await feedback(api, c)
        await feedback(api, d)
        assert not await read(f)
        await feedback(api, e)
        (item,) = await read(f)
        assert item.support == 2 and item.reason == "independent_confirmation"
        assert len(item.sources) == 5 and item.review_status == "pending_review"
        assert await read(f) == [item]
        await feedback(api, d, disposition="true_positive")
        items = {i.conclusion: i for i in await read(f)}
        updated = items["false_positive"]
        assert updated.id == item.id and updated.version != item.version
        assert (
            updated.review_status == "conflicting"
            and updated.counterexamples == items["malicious"].sources
        )
        assert items["malicious"].reason == "important_reversal"
        await material(f, d, 3)
        (remaining,) = await read(f)
        assert remaining.review_status == "pending_review" and remaining.support == 2
        await material(f, e, 3)
        assert not await read(f)


async def test_case_reversal_requires_current_material_and_direction(flow):
    f = flow
    mid = await material(f, f.moving)
    cid = await f.create(incident_ids=[f.old])

    async def assess(verdict):
        async with f.cases.transaction(f.tenant) as store:
            case = await store.case(cid)
        request = HumanAssessmentRequest(
            operation_key=uuid4(),
            expected_assessment_id=case["current_assessment_id"],
            expected_scope_revision=case["scope_revision"],
            human_verdict=verdict,
            reason="已核对活动与变更范围",
            conclusion="依据活动复核",
        )
        return await f.cases.create_human_assessment(
            f.tenant, cid, request, actor=f.actor
        )

    await assess("benign")
    assert not await read(f)
    prior = await assess("false_positive")
    assert not await read(f)
    current = await assess("malicious")
    (item,) = await read(f)
    assert item.support == 1 and item.reason == "important_reversal"
    (source,) = item.sources
    assert (
        source.previous_assessment_id == prior.assessment_id
        and source.previous_verdict == "false_positive"
    )
    assert source.assessment_id == current.assessment_id and source.material_ids == [
        mid
    ]
    await material(f, f.moving, 3)
    assert not await read(f)


async def test_continuation_is_one_activity(flow, monkeypatch):
    f = flow
    policy = replace(CaseAllocationPolicy.load(), max_alerts=1)
    monkeypatch.setattr(CaseAllocationPolicy, "load", staticmethod(lambda: policy))
    for aid in (f.moving, f.other):
        await material(f, aid)
    root = await f.create(alert_ids=[f.moving, f.other])
    async with f.cases.transaction(f.tenant) as store:
        successor = (await store.case(root))["receiving_case_id"]
        assert (
            successor != root
            and (await store.case(successor))["previous_case_id"] == root
        )
    async with client(f) as api:
        await feedback(api, f.moving)
        await feedback(api, f.other)
    assert not await read(f)
