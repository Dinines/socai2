"""Exercise member reuse and one joint lookup with independently read PG evidence."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as pg
from app.models import socai2 as m
from app.socai2 import baseline_enrichment_sources as sources
from app.socai2.knowledge_fulltext import METHOD
from app.socai2.knowledge_ledger import read_basis
from response_advice_pg_sources import _add
from sqlalchemy import select, text


async def _document(flow, title):
    content = f"{title} guidance {uuid4().hex}"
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
                "content": content,
                "tags": [
                    "knowledge:investigation_guidance",
                    "applies:ocsf.class_uid=4001",
                ],
            },
        )
    return content


async def _member(flow, title, *, opposite=False):
    aid, mid = uuid4(), uuid4()
    async with flow.service.transaction(flow.tenant) as store:
        if not flow.members:
            await _add(
                store,
                m.Incidents.__table__,
                id=flow.iid,
                source_namespace="fusion.v1",
                source_incident_id=str(flow.iid),
                title=title,
            )
        await _add(
            store,
            m.Alerts.__table__,
            id=aid,
            source_namespace="fusion.v1",
            connector_type="lyc",
            source_identity_key=aid.hex,
            title=title,
            description="Connection succeeded" if opposite else None,
            latest_material_id=mid,
            event_time=await store.now(),
            event_time_source="source",
        )
        await _add(
            store,
            m.AlertMaterials.__table__,
            id=mid,
            alert_id=aid,
            revision=1,
            detection={},
            source_scope={"source": "lyc"},
            material_state="complete",
            retention={},
            ocsf_json={
                "class_uid": 4001,
                "src_endpoint": {"ip": flow.src},
                "dst_endpoint": {"ip": flow.dst},
                "connection_info": {"protocol_name": "tcp"},
                "status_id": 1 if opposite else 2,
            },
        )
        await _add(
            store,
            m.AlertObjects.__table__,
            id=uuid4(),
            alert_id=aid,
            material_id=mid,
            object_type="ip",
            object_role="entity",
            object_key=f"ip:{flow.dst}",
            namespace="lyc",
            raw_value=flow.dst,
            normalized_value=flow.dst,
            source_path="$.ocsf_json.dst_endpoint.ip",
            attributes={},
        )
        await _add(
            store,
            m.IncidentAlerts.__table__,
            id=uuid4(),
            incident_id=flow.iid,
            alert_id=aid,
            membership_source="fusion",
            linked_at=await store.now(),
            correlation_basis={},
            basis_version="unrecorded",
            source_operation_id=uuid4(),
        )
    flow.members[aid] = mid
    task = await flow.tasks.submit(
        flow.tenant,
        kind="alert_triage",
        subject_id=aid,
        intent="initial",
        source="ingress",
        operation_key=aid,
    )
    return str(aid), str(mid), str(await flow.execute(task["task_id"]))


async def _diagnose(flow, *, rerun=False):
    task = await flow.tasks.submit(
        flow.tenant,
        kind="incident_diagnosis",
        subject_id=flow.iid,
        intent="rerun" if rerun else "initial",
        source="user" if rerun else "ingress",
        submitted_by=flow.actor.user_id if rerun else None,
        operation_key=uuid4(),
    )
    rid = await flow.execute(task["task_id"])
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        steps = m.RunSteps.__table__
        step = await store.one(
            select(steps.c.id).where(
                *store.where(steps, steps.c.run_id == rid, steps.c.kind == "stage")
            )
        )
        tasks = m.AnalysisTasks.__table__
        rows = await store.db.execute(
            select(tasks.c.kind, tasks.c.subject_id).where(*store.where(tasks))
        )
        rows = rows.all()
        assert len(rows) == len(flow.members) + (2 if rerun else 1)
        assert set(rows) == {
            ("incident_diagnosis", flow.iid),
            *(("alert_triage", aid) for aid in flow.members),
        }
        return await read_basis(store, rid, step["id"])


@pytest.mark.skipif(not pg.PG_PROFILE, reason="isolated PG profile required")
async def test_reuse_then_joint_gap(monkeypatch):
    lookup = AsyncMock(wraps=sources.query_postgres)
    monkeypatch.setattr(sources, "query_postgres", lookup)
    monkeypatch.setenv("SOCAI2_SOURCE_KNOWLEDGE_ENABLED", "true")
    requests = []

    class Gateway(pg.Gateway):
        async def complete(self, wire, timeout):
            response = await super().complete(wire, timeout)
            user = wire["messages"][1]["content"]
            if self.task["subject_type"] == "incident":
                items = (
                    json.loads(user.rsplit("knowledge=", 1)[-1])
                    if "knowledge=" in user
                    else []
                )
                requests.append(items)
                ids = [item["id"] for item in items]
            else:
                ids = ["K1"] if guidance in user else []
            if ids:
                message = response["choices"][0]["message"]
                message["content"] = json.dumps(
                    {**json.loads(message["content"]), "knowledge_ids": ids}
                )
            return response

    monkeypatch.setattr(pg, "Gateway", Gateway)
    async with pg.isolated_activity_pg(monkeypatch) as engines:
        flow = pg.Flow(*engines, scenario="legacy")
        title = "Connection blocked"
        guidance = await _document(flow, title)
        origins = {await _member(flow, title), await _member(flow, title)}
        assert lookup.await_count == 2
        first = await _diagnose(flow)
        assert lookup.await_count == 2
        (shared,) = requests[0]
        assert shared["snippet"] == guidance and len(set(shared["members"])) == 2
        refs = first["items"][0]["snapshot"]["member_refs"]
        assert {
            (r["alert_id"], r["material_version"], r["run_id"]) for r in refs
        } == origins
        assert len(refs) == len({r["query_id"] for r in refs}) == 2
        other = "Access granted"
        joint = await _document(flow, f"{title} {other}")
        await _member(flow, other, opposite=True)
        assert lookup.await_count == 2
        second = await _diagnose(flow, rerun=True)
        assert lookup.await_count == 3
        reused = next(
            i for i in second["items"] if i["snapshot"]["snippet"] == guidance
        )
        assert reused["snapshot"]["member_refs"] == refs
        assert len(requests) == 2
        assert {item["snippet"]: len(set(item["members"])) for item in requests[1]} == {
            guidance: 2,
            joint: 3,
        }
        for basis, items, channels in [
            (first, requests[0], ["reuse"]),
            (second, requests[1], ["reuse", METHOD]),
        ]:
            assert sorted(q["channel"] for q in basis["queries"]) == sorted(channels)
            assert len(basis["items"]) == len(items)
            for item in items:
                uses = [u for u in basis["uses"] if u["alias"] == item["id"]]
                assert {u["action"] for u in uses} == {"selected", "sent", "cited"}
                assert len({u["request_id"] for u in uses}) == 1
                assert all(
                    u["original_id"] and u["location"]
                    for u in uses
                    if u["action"] == "cited"
                )
