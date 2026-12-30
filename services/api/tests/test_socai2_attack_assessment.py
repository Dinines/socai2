import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_response_advice_tasks_pg as pg
from app.socai2 import case_attack_assessment as path
from app.socai2.baseline_executor import BaselineExecutor
from app.socai2.case_attack_chain import DRAFT, ChainSnapshot
from app.socai2.case_attack_store import _save
from app.socai2.case_service import CaseService
from test_socai2_case_attack import build
from test_socai2_response_advice_case_pg import prepare

database = pg.database


def connection():
    def activity(ip, when):
        return {
            "class_uid": 4001,
            "time": when,
            "device": {"ip": ip},
            "src_endpoint": {"ip": "192.0.2.1", "port": 12000},
            "dst_endpoint": {"ip": "192.0.2.2", "port": 443},
            "activity": {"action": "connect"},
            "connection_info": {"uid": "flow-test", "protocol_name": "TCP"},
        }

    return build(activity("192.0.2.1", 1000), activity("192.0.2.2", 2000))


def findings():
    return {
        "activities": [
            {
                "activity": "A1",
                "stage": "access",
                "entry": True,
                "key_activity": False,
                "reason": "需核对入口",
                "counter": "授权未知",
            }
        ],
        "possible_propagation": [
            {
                "communication": "R1",
                "reason": "目的端活动待核实",
                "counter": "可能是授权通信",
            }
        ],
    }


def test_directed_connection_is_separate_from_hypothesis():
    graph = connection()
    (edge,) = graph.relations
    assert edge.kind == "communication" and edge.directed and not edge.inferred
    assert len(edge.evidence) == 2
    path.apply(graph, path.Assessment.model_validate(findings()))
    assert graph.hypotheses[0].entry
    assert [r.kind for r in graph.relations] == ["communication", "propagation"]
    assert graph.relations[1].inferred and graph.relations[1].review == "pending"


@pytest.mark.asyncio
@pytest.mark.skipif(not pg.PROFILE, reason="isolated advice profile required")
async def test_path_assessment_is_saved_with_selected_draft(database, monkeypatch):
    tenant, owner, _, reader = database
    service = CaseService(owner)
    cid, rid, _, _ = await prepare(owner, tenant)
    executor = BaselineExecutor(service, tenant)
    draft_id, summary_id = uuid4(), uuid4()
    async with service.transaction(tenant) as store:
        run = await store.run(cid, rid)
        context_id, _ = await store.read_context_record(cid, rid)
        draft = ChainSnapshot(
            context_id=context_id,
            graph_id=None,
            graph_state="absent",
            graph_snapshot_id=summary_id,
            evidence_key="test",
            process=connection(),
        )
        await _save(store, run, draft_id, draft, DRAFT, [context_id])

    async def budget(store, run, stage):
        from app.socai2.baseline_contracts import Limits

        return [], None, Limits.model_validate(run["limits"]), await store.now(), False

    async def gateway(*args, **kwargs):
        assert set(json.loads(args[3][1]["content"])["relations"]) == {"R1"}
        return None, {"wire": {}, "measurement": {"reserved_total_tokens": 100}}

    async def execute(*args):
        return {"execution": "returned", "content": json.dumps(findings())}

    monkeypatch.setattr(executor, "budget_state", budget)
    monkeypatch.setattr(path, "prepare_call", gateway)
    monkeypatch.setattr(path, "execute_call", execute)
    await path.assess(executor, SimpleNamespace(case_id=cid, run_id=rid), summary_id)
    async with CaseService(reader).transaction(tenant, readonly=True) as store:
        sources = []
        await path.attach(store, run, {"id": draft_id}, draft, sources)
        assert sources and draft.process.hypotheses[0].counter
        assert draft.process.relations[-1].inferred
