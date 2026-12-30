"""Read back task, run, immutable report and stage cohorts in isolated PostgreSQL."""

from uuid import uuid4

import pytest
from app.socai2 import statistics_investigations as investigations
from app.socai2.case_management import manage_case, read_management
from app.socai2.case_management_contracts import CaseCloseRequest
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_core import aggregate
from test_socai2_activity_flow_pg import PG_PROFILE
from test_socai2_proactive_http_pg import (
    create_proactive,
    proactive_body,
    proactive_http,  # noqa: F401
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required"),
]


async def _page(flow, cutoff=None, **kwargs):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        cutoff = cutoff or await store.now()
        query = StatisticsQuery(as_of=cutoff, **kwargs)
        facts = await investigations.load(store, query, cutoff)
        return aggregate("investigations", investigations, facts, query, cutoff)


async def test_investigation_statistics(proactive_http):  # noqa: F811
    flow, client = proactive_http
    await flow.baseline()
    receipt = await create_proactive(client, proactive_body())
    first = await _page(flow, metric="cases", dimension="origin")
    assert {g.key for g in first.groups} == {"incident", "proactive"}
    assert {i.key for i in first.items} == {str(flow.cid), receipt["case_id"]}
    task = await flow.tasks.submit(
        flow.tenant,
        kind="case_investigation",
        subject_id=flow.cid,
        intent="rerun",
        source="user",
        submitted_by=flow.actor.user_id,
        operation_key=uuid4(),
    )
    rerun = await flow.execute(task["task_id"])
    before = await read_management(flow.service, flow.tenant, flow.cid)
    await manage_case(
        flow.service,
        flow.tenant,
        flow.cid,
        CaseCloseRequest(
            operation_key=uuid4(), expected_row_version=before.case.row_version
        ),
        flow.actor,
        action="case_closed",
    )
    page = await _page(flow, dimension="stage")
    metrics = page.summary
    for name in ("cases", "works", "attempts", "runs"):
        assert metrics[name].value == 2
    for name in ("backlog_cases", "closed_cases", "initial_works", "rerun_works"):
        assert metrics[name].value == 1
    assert metrics["closure_seconds"].valid == metrics["initial_seconds"].valid == 1
    assert metrics["closure_rate"].value == 0.5
    assert metrics["completion_rate"].value == 1
    assert any(g.key and g.metrics["stage_seconds"].valid for g in page.groups)
    runs = await _page(flow, metric="runs")
    assert {i.key for i in runs.items} == {str(flow.initial_run), str(rerun)}
    assert all(
        "report_artifact_id" in i.refs and "result_id" in i.refs for i in runs.items
    )
    past = await _page(flow, first.as_of, source_namespace=runs.items[0].source)
    assert past.summary["cases"].value == past.summary["runs"].value == 1
    assert past.summary["closed_cases"].value == 0


async def test_accepted_continuation_is_not_execution(proactive_http):  # noqa: F811
    flow, _ = proactive_http
    await flow.baseline()
    task = await flow.tasks.submit(
        flow.tenant,
        kind="case_investigation",
        subject_id=flow.cid,
        intent="check",
        source="periodic",
        operation_key=uuid4(),
    )
    page = await _page(flow, dimension="work_type", group="continuation")
    assert page.summary["continuation_works"].value == 1
    assert page.items[0].refs["work_id"] == str(task["task_id"])
    assert page.summary["attempts"].value == page.summary["runs"].value == 0
