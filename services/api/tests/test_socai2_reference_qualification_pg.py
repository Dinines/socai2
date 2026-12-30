"""R2a. Real two-engine reads, fresh tenants and in-process external adapters."""
from datetime import timedelta
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.socai2.baseline_enrichment_sources import query
from app.socai2.baseline_evidence_index import material_entry
from app.socai2.baseline_store import A
from app.socai2.case_data_contracts import SCHEMA
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import case_service
from investigation_http.main import app
from sqlalchemy import insert, select
from test_socai2_activity_flow_pg import PG_PROFILE, isolated_activity_pg
from test_socai2_activity_follow_material_pg import _revise
from test_socai2_baseline_basis_pg import start_flow

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")]


async def add_object(flow, aid, mid, key, value, algorithm=None):
    data = {"id": uuid4(), "tenant_id": flow.tenant, "alert_id": aid, "material_id": mid, "object_key": key,
                "namespace": "lyc", "object_type": "hash", "object_role": "ioc", "raw_value": value, "normalized_value": value,
                "source_path": "$.raw_json.file_hash", "attributes": {"algorithm": algorithm} if algorithm else {}}
    async with flow.service.transaction(flow.tenant) as store:
        await store.db.execute(insert(m.AlertObjects).values(**data))
    return data


async def test_manual_index_requires_exact_primary_material_and_key(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, aid, _ = await start_flow(resources)
        old = flow.members[aid]
        await _revise(flow.service, flow.tenant, aid)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            cas = await store.case(flow.cid, lock=False)
            latest = (await store.one(select(A).where(*store.where(A, A.c.id == aid))))["latest_material_id"]
            mat = m.AlertMaterials.__table__
            row = await store.one(select(mat).where(*store.where(mat, mat.c.id == old)))
        key = uuid4().hex
        value = uuid4().hex * 2
        await add_object(flow, aid, latest, key, value, "SHA256")
        old_obj = await add_object(flow, aid, old, key, value, "SHA256")
        entry = material_entry(str(aid), row, [old_obj], [])
        assert entry and entry["object_keys"] == [{"material_id": str(old), "object_key": key}]
        monkeypatch.setattr(app.state, "business_context", BusinessContext(flow.tenant, flow.actor.user_id,
                                                                          flow.actor.name), raising=False)
        prefix = f"/api/v1/socai2/cases/{flow.cid}"
        current = None
        version = cas["row_version"]
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            for bindings, expected in (
                ([{"material_id": str(latest), "object_key": key}], 422),
                ([{"material_id": str(old), "object_key": uuid4().hex}], 422),
                (entry["object_keys"], 200), ([], 200),
            ):
                index = {"schema_version": SCHEMA, "scope_revision": cas["scope_revision"], "alert_ids": [str(aid)],
                             "supersedes_artifact_id": current, "availability_state": "available", "limitations": [],
                             "entries": [dict(entry, object_keys=bindings)]}
                monkeypatch.setitem(app.dependency_overrides, case_service, lambda: flow.service)
                response = await client.post(prefix + "/evidence-index", json={"operation_key": uuid4().hex,
                    "expected_row_version": version, "expected_current_artifact_id": current, "index": index})
                assert response.status_code == expected
                if expected == 200:
                    current = response.json()["current_evidence_artifact_id"]
                    version = response.json()["row_version"]
                monkeypatch.setitem(app.dependency_overrides, case_service, lambda: flow.read)
                page = await client.get(prefix + "/page-data")
                assert page.status_code == 200
                evidence = page.json()["evidence"]
                assert evidence["artifact_id"] == current
                if current:
                    assert evidence["entries"][0]["object_keys"] == bindings
                    assert evidence["entries"][0]["source_refs"] == entry["source_refs"]
                else:
                    assert evidence["state"] == "not_recorded"


async def test_history_requires_aligned_assessment_and_explicit_hash(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, aid, _ = await start_flow(resources)
        key, value = uuid4().hex, uuid4().hex * 2
        selector = {"object_key": key, "namespace": "lyc", "object_type": "hash", "value": value, "ioc_type": "sha256"}
        args = {"limit": 5, "parameters": {"selectors": [selector]}, "scope": {"alert_ids": [],
                    "window_start": (flow.event_time - timedelta(hours=1)).isoformat(),
                    "window_end": (flow.event_time + timedelta(hours=1)).isoformat()}}

        async def lookup():
            rows, _ = await query(flow.read, flow.tenant, "history", args)
            return [r["record"] for r in rows]

        await add_object(flow, aid, flow.members[aid], key, value, "SHA-256")
        (record,) = await lookup()
        assert record["triage"]["input_material_id"] == str(flow.members[aid])
        for revision, algorithm in enumerate((None, "SHA1", "SHA256"), 2):
            await _revise(flow.service, flow.tenant, aid, revision)
            async with flow.read.transaction(flow.tenant, readonly=True) as store:
                latest = (await store.one(select(A).where(*store.where(A, A.c.id == aid))))["latest_material_id"]
            await add_object(flow, aid, latest, key, value, algorithm)
            if algorithm == "SHA256":
                (record,) = await lookup()
                assert record["material_id"] == str(latest) and record["triage"] is None
            else:
                assert await lookup() == []


async def test_incident_partial_findings_reach_case_without_reopening_rejection(monkeypatch):
    import json
    from uuid import UUID

    from app.socai2.baseline_store import F
    from test_socai2_activity_flow_pg import Gateway

    complete = Gateway.complete

    async def findings(self, wire, timeout):
        payload = await complete(self, wire, timeout)
        message = payload["choices"][0]["message"]
        body = json.loads(message["content"])
        if "diagnosis" in body:
            owner = body["members"][0]
            good = {"state": "inferred", "statement": uuid4().hex, "alert_refs": [owner["alert_ref"]],
                        "source_ids": owner["source_ids"], "limitations": []}
            async with self.flow.read.transaction(self.flow.tenant, readonly=True) as store:
                request = await store.one(select(F).where(*store.where(F, F.c.incident_id == self.flow.iid,
                    F.c.kind == "model_request")).order_by(F.c.captured_at.desc()).limit(1))
                label = next(s for s, entry in request["content_json"]["source_map"].items()
                             if entry["ref"]["role"] == "source_label" and entry["alert_ids"])
            body["findings"] = [dict(good, statement=uuid4().hex, source_ids=[label]), good]
            message["content"] = json.dumps(body)
        return payload

    monkeypatch.setattr(Gateway, "complete", findings)
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, _, tid = await start_flow(resources)
        rid = UUID(str(await flow.execute(tid)))
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            context = await store.read_context(flow.cid, rid)
            material = context.incidents[str(flow.iid)].analysis_material
            assert material and material["receipt"]["delivery"]["state"] == "partial"
            receipt = material["receipt"]
            assert any(r["path"] == "$.findings[0]" and r["reason_code"] == "observation_required"
                       for r in receipt["invalid_units"])
            assert "$.findings[0]" not in receipt["use"]["material_paths"]
            assert "$.findings[1]" in receipt["use"]["material_paths"]
            assert [u["path"] for u in material["units"] if u["path"].startswith("$.findings[")] == [
                "$.findings[1]"]


@pytest.mark.parametrize("mode", ["empty", "unknown", "mixed", "label", "valid"])
async def test_only_qualified_opinions_raise_incident_and_case_risk(monkeypatch, mode):
    import json
    from uuid import UUID

    from app.socai2.baseline_store import F, R
    from app.socai2.severity_opinion import PATH
    from app.socai2.subject_risk_opinions import read as read_risk
    from test_socai2_activity_flow_pg import Gateway

    complete = Gateway.complete
    originals = {}

    async def opinion(self, wire, timeout):
        payload = await complete(self, wire, timeout)
        message = payload["choices"][0]["message"]
        body = json.loads(message["content"])
        if "severity_opinion" in body:
            kind = self.task["subject_type"]
            key = F.c.case_id if kind == "case" else F.c.incident_id
            async with self.flow.read.transaction(self.flow.tenant, readonly=True) as store:
                request = await store.one(select(F).where(*store.where(F, key == self.task["subject_id"],
                    F.c.kind == "model_request")).order_by(F.c.captured_at.desc()).limit(1))
            saved = request["content_json"]
            sources = saved.get("payload", saved)["source_map"]
            label = next(s for s, src in sources.items() if src["ref"]["role"] == "source_label")
            chosen = next(s for s, src in sources.items() if src["ref"]["role"] == "observation"
                          and src["alert_ids"] and src["ref"].get("type") == "alert_material")
            refs = {"unknown": [uuid4().hex], "label": [label], "empty": [],
                    "mixed": [chosen, uuid4().hex], "valid": [chosen]}[mode]
            body["severity_opinion"].update(level="critical", source_refs=refs)
            originals[kind] = body["severity_opinion"]
            message["content"] = json.dumps(body)
        return payload

    monkeypatch.setattr(Gateway, "complete", opinion)
    async with isolated_activity_pg(monkeypatch) as resources:
        flow, _, tid = await start_flow(resources)
        rid = UUID(str(await flow.execute(tid)))
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            for kind, run_id in (("incident", flow.first_incident), ("case", rid)):
                run = await store.one(select(R).where(*store.where(R, R.c.id == UUID(str(run_id)))))
                candidate = await read_risk(store, run, "candidate")
                application = await read_risk(store, run, "application")
                assert candidate["unit"]["value"] == originals[kind]
                assert (candidate["raise_rejection"] is None) == (mode == "valid")
                assert application["reason_code"] == ("raised" if mode == "valid" else "opinion_missing_or_invalid")
            context = await store.read_context(flow.cid, rid)
            material = context.incidents[str(flow.iid)].analysis_material
            assert material and material["receipt"]["use"]["conclusion_available"]
            assert (PATH in material["receipt"]["use"]["material_paths"]) == (mode == "valid")
            assert any(u["path"] == PATH for u in material["units"]) == (mode == "valid")
