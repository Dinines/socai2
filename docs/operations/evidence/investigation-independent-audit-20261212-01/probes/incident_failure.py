import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.socai2 import ai_delivery_store as d
from app.socai2 import case_incident_material as c
from app.socai2 import case_update_inputs as u
from app.socai2.baseline_store import digest, encoded
from app.socai2.stage_delivery import validate_sources
from app.socai2.stage_result_contracts import INCIDENT_EXECUTOR_VERSION as ver


async def check():
    tenant, incident, rid, fid, tid, aid, req, stage, model = [uuid4() for _ in range(9)]
    clock = datetime.now(UTC)
    artifacts = {}
    run = {
        "tenant_id": tenant,
        "id": rid,
        "input_artifact_id": fid,
        "kind": "incident_diagnosis",
        "state": "failed",
    }

    async def save(store, run, key, kind, body, *args, **kwargs):
        artifacts[key] = {
            "id": key,
            "kind": kind,
            "tenant_id": tenant,
            "incident_id": incident,
            "run_id": rid,
            "material_state": "complete",
            "content_json": body,
            "sha256": digest(body),
            "size_bytes": len(encoded(body)),
            "schema_version": kwargs.get("schema_version", ver),
        }

    class Fake:
        db = SimpleNamespace(execute=AsyncMock())

        async def now(self):
            return clock

        def where(self, table, *clauses):
            return clauses

        async def one(self, stmt):
            return artifacts[next(iter(stmt.compile().params.values()))]

    store = Fake()
    await save(store, run, req, "model_request", {"source_map": {}})
    member = str(uuid4())
    await save(
        store,
        run,
        fid,
        "input_snapshot",
        {
            "kind": run["kind"],
            "version": c.VERSION,
            "parent": {"id": str(incident)},
            "selection_version": c.SELECTION_VERSION,
            "change_view": {},
            "input_selection": {"selected_alert_ids": [member]},
            "members": [{"alert": {"id": member}}],
        },
    )
    with patch.object(d, "artifact", save):
        recv, receipt = await d.save_input_rejection(store, run, stage, model, req, ver)
    assert artifacts[recv]["schema_version"] == d.VERSION
    ids = [k for k in artifacts if artifacts[k]["kind"] == "model_response"]
    response = artifacts[ids[0]]
    assert (
        validate_sources(
            receipt, {str(req): artifacts[req]["content_json"], str(ids[0]): response["content_json"]}
        ).delivery.state
        == "none"
    )
    assert (
        "received_analysis" not in response["content_json"]
        and "citation_review" not in response["content_json"]
    )
    assert "m.content_json ? 'received_analysis'" in c.source_sql()
    main = {
        "tenant_id": tenant,
        "subject_id": incident,
        "subject_type": "incident",
        "kind": "incident_diagnosis",
    }
    candidate = {
        "task": dict(main, id=tid, state="failed", ended_at=clock),
        "attempt": dict(
            main,
            id=aid,
            task_id=tid,
            run_id=rid,
            local_state="ended",
            local_ended_at=clock,
            input_artifact_id=fid,
            input_digest=digest({}),
        ),
        "run": run,
        "receipt": artifacts[recv],
        "input": artifacts[fid],
        "originals": [artifacts[req], response],
        "response": None,
    }
    for r in (None, response):
        candidate["response"] = r
        material, reasons = c.freeze(incident, candidate, [])
        assert material is None and reasons == ["incident_terminal_material_invalid"]
    ctrl = uuid4()
    await save(
        store,
        run,
        ctrl,
        "model_response",
        {"received_analysis": {}, "citation_review": {"original_response_artifact_id": str(ids[0])}},
    )
    candidate["response"] = artifacts[ctrl]
    mat, _ = c.freeze(incident, candidate, [])
    assert mat and mat["receipt"]["delivery"]["state"] == "none"
    assert u.unchanged(
        SimpleNamespace(
            update_context={"business_view": {"incidents": {str(incident): {}}, "human_feedback": {}}}
        ),
        {"incidents": {str(incident): None}, "human_feedback": {}},
        {str(incident)},
    )
    print("SYNTHETIC I-CASE SIGNAL GAP REPRODUCED")


if __name__ == "__main__":
    asyncio.run(check())
