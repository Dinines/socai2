"""Exercise knowledge lookup through queued alert triage and a separate PG reader."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as pg
from app.models import socai2 as m
from app.socai2 import baseline_enrichment_sources as sources
from response_advice_pg_sources import _add
from sqlalchemy import select, text


async def _submit(flow, title, description):
    alert, material = uuid4(), uuid4()
    async with flow.service.transaction(flow.tenant) as store:
        await _add(
            store,
            m.Alerts.__table__,
            id=alert,
            source_namespace="fusion.v1",
            connector_type="lyc",
            source_identity_key=alert.hex,
            title=title,
            description=description,
            latest_material_id=material,
            event_time=await store.now(),
            event_time_source="source",
        )
        await _add(
            store,
            m.AlertMaterials.__table__,
            id=material,
            alert_id=alert,
            revision=1,
            detection={},
            source_scope={"source": "lyc"},
            material_state="complete",
            retention={},
            ocsf_json={"class_uid": 4001, "connection_info": {"protocol_name": "tcp"}},
        )
    task = await flow.tasks.submit(
        flow.tenant,
        kind="alert_triage",
        subject_id=alert,
        intent="initial",
        source="ingress",
        operation_key=alert,
    )
    return await flow.execute(task["task_id"])


@pytest.mark.skipif(not pg.PG_PROFILE, reason="isolated PG profile required")
async def test_rule_gap_and_no_need(monkeypatch):
    from app.socai2.knowledge_ledger import read_basis

    title = "Connection policy"
    guidance = f"{title} requires checking the destination {uuid4().hex}"
    requests = []
    lookup = AsyncMock(wraps=sources.query_postgres)
    monkeypatch.setattr(sources, "query_postgres", lookup)

    class Gateway(pg.Gateway):
        async def complete(self, wire, timeout):
            response = await super().complete(wire, timeout)
            user = wire["messages"][1]["content"]
            requests.append(user)
            if guidance in user:
                message = response["choices"][0]["message"]
                message["content"] = json.dumps(
                    {**json.loads(message["content"]), "knowledge_ids": ["K1"]}
                )
            return response

    monkeypatch.setenv("SOCAI2_SOURCE_KNOWLEDGE_ENABLED", "true")
    monkeypatch.setattr(pg, "Gateway", Gateway)
    async with pg.isolated_activity_pg(monkeypatch) as engines:
        flow = pg.Flow(*engines, scenario="legacy")
        async with flow.service.transaction(flow.tenant) as store:
            await store.db.execute(
                text("""
                INSERT INTO public.aisoc_kb_documents
                (id,tenant_id,title,content,doc_kind,tags,chunk_index,chunk_total,created_at,updated_at)
                VALUES (:id,:tenant,:title,:content,'runbook',:tags,0,1,now(),now())
                """),
                {
                    "id": uuid4(),
                    "tenant": flow.tenant,
                    "title": title,
                    "content": guidance,
                    "tags": [
                        "knowledge:investigation_guidance",
                        "applies:ocsf.class_uid=4001",
                    ],
                },
            )

        for description, status in [
            (None, "matched"),
            ("Check the destination policy", "no_need"),
        ]:
            rid = await _submit(flow, title, description)
            assert lookup.await_count == 1
            async with flow.read.transaction(flow.tenant, readonly=True) as store:
                steps = m.RunSteps.__table__
                step = await store.one(
                    select(steps.c.id).where(
                        *store.where(
                            steps, steps.c.run_id == rid, steps.c.kind == "stage"
                        )
                    )
                )
                basis = await read_basis(store, rid, step["id"])
                assert [q["status"] for q in basis["queries"]] == [status]
                if description is None:
                    assert guidance in requests[-1] and "K1" in requests[-1]
                    uses = [u for u in basis["uses"] if u["alias"] == "K1"]
                    assert {u["action"] for u in uses} == {"selected", "sent", "cited"}
                    assert len({u["request_id"] for u in uses}) == 1
                    citation = next(u for u in uses if u["action"] == "cited")
                    assert citation["original_id"] and citation["location"]
                else:
                    assert guidance not in requests[-1] and not basis["uses"]
        assert len(requests) == 2
