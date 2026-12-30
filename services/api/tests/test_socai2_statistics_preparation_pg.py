"""Reconcile standalone receipts with the same reports as execution steps."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_joint_runs_pg as joint
import test_socai2_proactive_evidence as evidence
import test_socai2_proactive_http_pg as proactive
from app.socai2 import investigation_plan, knowledge_config, statistics_knowledge
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_core import aggregate
from test_socai2_statistics_investigations_pg import _page as investigations
from test_socai2_statistics_models_pg import _page as models

joint_pair = joint.joint_pair
proactive_http = proactive.proactive_http
pytestmark = proactive.pytestmark


async def test_increment_work(proactive_http, monkeypatch):
    await proactive.test_manual_scope_after_first_run_queues_increment(
        proactive_http, monkeypatch
    )
    flow, _ = proactive_http
    page = await investigations(flow)
    assert page.summary["works"].value == 2
    assert page.summary["initial_works"].value == 1
    assert page.summary["increment_works"].value == 1
    assert page.summary["rerun_works"].value == 0
    await flow.tasks.submit(
        flow.tenant,
        kind="case_investigation",
        subject_id=flow.cid,
        intent="rerun",
        source="user",
        submitted_by=flow.actor.user_id,
        operation_key=uuid4(),
    )
    page = await investigations(flow)
    assert page.summary["works"].value == 3
    assert (
        page.summary["increment_works"].value == page.summary["rerun_works"].value == 1
    )


@pytest.mark.parametrize("mode", ["ok", "malformed", "timeout", "unavailable"])
async def test_joint_receipts(joint_pair, mode):
    flow, peer, _ = joint_pair
    rid = await joint.submit(flow, await joint.selection(flow, peer))
    await joint.process(flow, mode)
    page = await models(flow, dimension="stage", group="joint_review")
    if mode == "unavailable":
        assert page.total == 0
        return
    (item,) = page.items
    assert item.refs["joint_run_id"] == str(rid)
    if mode == "timeout":
        assert page.summary["model_calls"].unknown == 1
        return
    assert page.summary["model_calls"].value == 1
    assert page.summary["failed_calls"].value == int(mode == "malformed")
    assert page.summary["latency_seconds"].unknown == 1


@pytest.mark.parametrize("execution", ["returned", "not_sent", "unknown", "failed"])
async def test_plan_call(proactive_http, monkeypatch, execution):
    flow, client = proactive_http
    await proactive.create_proactive(client, proactive.proactive_body())

    async def prepare(*args, **kwargs):
        return None, {"wire": {"model": "planner"}}

    async def execute(*args):
        if execution == "failed":
            return {"execution": "failed", "request_dispatched": True}
        return {
            "execution": execution,
            "content": "{}" if execution == "returned" else None,
        }

    monkeypatch.setattr(knowledge_config, "configured", lambda: False)
    monkeypatch.setattr(investigation_plan, "prepare_call", prepare)
    monkeypatch.setattr(investigation_plan, "execute_call", execute)
    await investigation_plan.prepare_next(
        flow.service,
        flow.tenant,
        lake=SimpleNamespace(profile=SimpleNamespace(scopes=[])),
        policy=joint.ModelPolicy(
            enabled=True, max_total_tokens=100000, deadline_seconds=60
        ),
    )
    page = await models(flow, dimension="stage", group="investigation_plan")
    if execution == "not_sent":
        assert page.total == 0
        return
    if execution == "unknown":
        assert page.summary["model_calls"].unknown == 1
        return
    assert page.summary["model_calls"].value == page.summary["failed_calls"].value == 1
    assert page.summary["unknown_token_calls"].value == 1
    assert page.summary["latency_seconds"].unknown == 1


async def test_preparation_guidance(proactive_http, monkeypatch):
    await evidence.test_log_only_scope_and_knowledge(proactive_http, monkeypatch)
    flow, _ = proactive_http
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        cutoff = await store.now()
        query = StatisticsQuery(
            as_of=cutoff, dimension="stage", group="proactive_preparation"
        )
        facts = await statistics_knowledge.load(store, query, cutoff)
        page = aggregate("knowledge", statistics_knowledge, facts, query, cutoff)
    assert page.summary["queries"].value == page.summary["hits"].value == 1
    assert page.summary["cited"].value == page.summary["adopted"].value == 0
    assert (
        await models(flow, dimension="stage", group="investigation_plan")
    ).total == 0
