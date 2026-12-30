from uuid import UUID, uuid4

import pytest
import test_socai2_response_advice_tasks_pg as pg
from app.socai2.baseline_store import StoreError
from app.socai2.case_adoption_contracts import HumanAssessmentRequest
from app.socai2.case_attack_chain import ChainReviewRequest
from app.socai2.case_report_editions import editions, original, read
from app.socai2.case_report_review import ReviewReport, review
from app.socai2.case_service import CaseService
from test_socai2_response_advice_case_pg import prepare

database = pg.database
pytestmark = pg.pytestmark


async def test_review_selected_chain_and_assessment(database):
    tenant, owner, writer, reader = database
    cid, rid, actor, report = await prepare(owner, tenant)
    case = CaseService(owner)
    graph = await case.build_graph(tenant, cid, rid)
    await case.publish(
        tenant,
        cid,
        rid,
        report.model_copy(
            update={"graph_artifact_id": UUID(graph["graph_artifact_id"])}
        ),
    )
    view = await case.read_attack_chain(tenant, cid)
    result_id = view.chain.result_id
    async with CaseService(reader).transaction(tenant, readonly=True) as store:
        base = await original(store, cid, result_id)

    async def revise(decision="confirm", **fields):
        current = await case.read_attack_chain(tenant, cid)
        request = ChainReviewRequest(
            operation_key=uuid4(),
            assessment_id=current.assessment_id,
            run_id=rid,
            version_id=current.chain.version_id,
            decision=decision,
            reason="核对活动及证据",
            **fields,
        )
        await case.review_attack_chain(tenant, cid, request, actor=actor)
        return (await case.read_attack_chain(tenant, cid)).chain

    added = await revise(add_activity={"action": "补充活动"})
    linked = await revise(
        add_relation={
            "left": added.process.activities[0].id,
            "right": added.process.activities[-1].id,
            "kind": "propagation",
        },
    )
    body = ReviewReport(
        operation_key=uuid4(),
        run_id=rid,
        original_id=base.report_id,
        chain_version_id=linked.version_id,
        reason="复核路径",
        impact="人工补充范围",
        conclusion="核实依赖关系",
    )

    async def submit(request):
        async with CaseService(writer).transaction(tenant) as store:
            return await review(store, cid, result_id, request, actor)

    first = await submit(body)
    assert any(
        line.startswith("已确认传播")
        for s in first.sections
        if s.key == "paths"
        for line in s.items
    )
    broken = await revise("exclude", item_id=linked.process.relations[0].id)

    async def assess(previous):
        request = HumanAssessmentRequest(
            operation_key=uuid4(),
            expected_assessment_id=previous,
            expected_scope_revision=broken.scope_revision,
            human_verdict="needs_review",
            conclusion="判断需进一步复核",
            reason="路径不再成立",
        )
        return (
            await case.create_human_assessment(tenant, cid, request, actor=actor)
        ).assessment_id

    aid = await assess(view.assessment_id)
    second = await submit(
        body.model_copy(
            update={
                "operation_key": uuid4(),
                "chain_version_id": broken.version_id,
                "assessment_id": aid,
            }
        )
    )
    assert second.pending and second.changes and second.assessment_id == aid
    sections = {s.key: s for s in second.sections}
    assert len(sections) == 9
    assert str(aid) in sections["overview"].refs
    assert any(body.impact in text for text in sections["impact"].items)
    assert not any(line.startswith("已确认传播") for line in sections["paths"].items)
    assert any("断链" in line for line in sections["paths"].items)
    assert all(
        any("待核" in line for line in sections[key].items)
        for key in ("overview", "impact", "recommendations")
    )
    assert set(sections["evidence"].refs) >= {
        str(broken.version_id),
        added.process.activities[0].id,
        linked.process.relations[0].id,
    }
    assert set(sections["timeline"].refs) >= {
        node.id for node in added.process.activities
    }
    await assess(aid)
    assert await submit(body) == first
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await submit(body.model_copy(update={"reason": "另一次核对"}))
    for field, value in [
        ("run_id", uuid4()),
        ("original_id", second.report_id),
        ("assessment_id", view.assessment_id),
        ("chain_version_id", None),
        ("chain_version_id", uuid4()),
    ]:
        with pytest.raises(StoreError):
            await submit(
                body.model_copy(update={"operation_key": uuid4(), field: value})
            )
    async with CaseService(reader).transaction(tenant, readonly=True) as store:
        assert await original(store, cid, result_id) == base
        assert await read(store, cid, result_id, first.report_id) == first
        assert await editions(store, cid, result_id) == [base, first, second]
