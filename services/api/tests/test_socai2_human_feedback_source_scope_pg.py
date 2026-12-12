"""Direct HTTP and PostgreSQL checks, using a fresh isolated tenant and its actor."""
from uuid import UUID, uuid4

import pytest
from app.models import socai2 as m
from app.socai2 import baseline_context as c1
from app.socai2.baseline_contracts import Scope, Start
from app.socai2.baseline_model_view import candidates
from app.socai2.case_contracts import CaseCreate, MemberChange
from app.socai2.case_update_inputs import business_view, unchanged
from app.socai2.human_task_service import HumanTaskService
from app.socai2.human_task_sources import source_role
from fastapi import Request
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.adapters.services import CaseBackend
from investigation_http.dependencies import case_service, task_service
from investigation_http.main import app
from sqlalchemy import insert, update


def scope(aids, kind="selected_alerts"):
    return Scope(kind=kind, alert_ids=aids, object_keys=[], window_start=None,
                 window_end=None, limitations=[]).model_dump(mode="json")


@pytest.mark.parametrize("kind, role", [
    ("alert_material", "observation"), ("artifact", "execution_receipt"),
    ("result", "prior_analysis"), ("task_revision", "human_statement"),
])
def test_source_ownership_and_missing_directory(kind, role):
    cid, aid, key = (str(uuid4()) for _ in range(3))
    members = {aid}
    owner = {"case_id": cid, "alert_id": aid, "state": "completed"}
    revision = {"case_id": cid, "state": "completed", "result_text": str(uuid4()),
                "result_scope": scope([aid]), "source_refs": [{"type": kind, "id": key, "role": role}]}
    assert source_role(kind, owner, cid, members) == role
    assert c1.feedback_validity(revision, members, {f"{kind}:{key}": owner}) == (True, [])
    assert c1.feedback_validity(revision, members) == (False, ["task_source_reference_not_found"])
    outside = {**owner, "case_id": str(uuid4()), "alert_id": str(uuid4())}
    assert c1.feedback_validity(revision, members, {f"{kind}:{key}": outside}) == (
        False, ["task_source_reference_outside_case"])
    if kind == "artifact":
        assert source_role(kind, {"case_id": None, "alert_id": aid}, cid, members) == role
        assert source_role(kind, {"case_id": None, "alert_id": aid}, cid, set()) is None
        assert source_role(kind, {**owner, "case_id": str(uuid4())}, cid, members) is None
    if kind == "task_revision":
        assert source_role(kind, {**owner, "state": "cancelled"}, cid, members) == "execution_receipt"


async def setup_case(service, tenant, actor):
    aids, mids = [uuid4(), uuid4()], [uuid4(), uuid4()]
    async with service.transaction(tenant) as store:
        for aid, mid in zip(aids, mids, strict=True):
            await store.db.execute(insert(m.Alerts).values(tenant_id=tenant, id=aid, title=str(aid),
                source_namespace="lyc", source_identity_key=str(aid), event_time=await store.now(),
                event_time_source="source", handling_status="new"))
            await store.db.execute(insert(m.AlertMaterials).values(tenant_id=tenant, id=mid, alert_id=aid,
                revision=1, raw_json={"process": {"pid": 0}}, detection={}, source_scope={},
                retention={}, material_state="complete"))
            await store.db.execute(update(m.Alerts).where(m.Alerts.tenant_id == tenant,
                m.Alerts.id == aid).values(latest_material_id=mid))
    case = await service.create_case(tenant, CaseCreate(operation_key=uuid4(), title=str(uuid4()),
        alert_ids=aids[:1]), actor=actor)
    return case, aids, mids


async def adopted_revision(service, tenant, actor, cid, revision, vid):
    # Native historical association; no task writes or edits through this fixture.
    async with service.transaction(tenant) as store:
        await store.case(cid)
        identity, now = uuid4(), await store.now()
        await store.db.execute(insert(m.CaseAssessments).values(id=identity, tenant_id=tenant, case_id=cid,
            revision=1, conclusion=str(identity), origin="human", validity="accepted", scope_revision=revision,
            formed_at=now, adopted_at=now, adopted_by=actor.user_id, actor=actor.snapshot(), operation_key=str(uuid4())))
        await store.db.execute(insert(m.CaseAssessmentSources).values(id=uuid4(), tenant_id=tenant,
            case_id=cid, assessment_id=identity, task_revision_id=UUID(vid)))
        await store.db.execute(update(m.Cases).where(m.Cases.id == cid, m.Cases.tenant_id == tenant)
                               .values(current_assessment_id=identity))
        return identity


async def run_checks(sessions, readers, tenant, actor, save):
    """Exercise writes and distinct read-only HTTP sessions. Keep every tenant's history."""
    service, reader = HumanTaskService(sessions), HumanTaskService(readers)
    case, aids, mids = await setup_case(service, tenant, actor)
    cid, rev = case.primary_case_id, case.allocations[0].scope_revision
    artifact_id = uuid4()
    async with service.transaction(tenant) as store:
        await store.save_input_artifact(cid, None, artifact_id, {}, kind="source_snapshot",
            schema="socai2.human-task-source.v1", captured_at=await store.now(), refs=[], actor_id=actor.user_id)
    base = f"/api/v1/socai2/cases/{cid}"
    calls = []
    old = dict(app.dependency_overrides)
    saved_context = getattr(app.state, "business_context", None)

    def tasks(request: Request):
        return reader if request.method == "GET" else service

    app.state.business_context = BusinessContext(tenant, actor.user_id, actor.name)
    app.dependency_overrides.update({task_service: tasks, case_service: lambda: CaseBackend(readers)})

    async def send(method, path, body=None, status=200):
        response = await client.request(method, base + path, json=body)
        calls.append({"method": method, "path": path, "request": body,
                      "status": response.status_code, "body": response.json()})
        assert response.status_code == status, ("http_status", method, response.status_code, status)
        return response.json()

    async def capture():
        async with reader.transaction(tenant, readonly=True) as store:
            return await c1.capture(store.db, tenant, cid, Start(expected_scope_revision=rev, operation_key=uuid4()))

    async def change(ids):
        nonlocal rev
        updated = await service.change_members(tenant, cid, MemberChange(operation_key=uuid4(),
            expected_scope_revision=rev, alert_ids=ids), actor=actor)
        rev = updated.source.scope_revision

    def create(declared, refs):
        return {"operation_key": str(uuid4()), "expected_scope_revision": rev, "title": str(uuid4()),
                "result_scope": declared, "result_text": str(uuid4()), "state": "completed", "source_refs": refs}

    def edit(task, **changes):
        current = task["current"]
        fields = {k: current[k] for k in ("title", "description", "assignee_id", "due_at", "state",
                                         "result_text", "result_scope")}
        fields["source_refs"] = [{k: r[k] for k in ("type", "id")} for r in current["source_refs"]]
        return {**fields, "operation_key": str(uuid4()), "expected_scope_revision": rev,
                "expected_row_version": task["row_version"], **changes}

    async def reject(task, code, status=422, **changes):
        path = "/tasks/" + task["id"]

        async def snapshot():
            async with reader.transaction(tenant, readonly=True) as store:
                case_row = dict(await store.case(cid, lock=False))
            return (case_row, await send("GET", path), await send("GET", path + "/revisions"),
                    (await send("GET", "/activities"))["items"])

        before = await snapshot()
        response = await send("PUT", path, edit(task, **changes), status)
        assert response["detail"] == code
        assert await snapshot() == before

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            refs = [{"type": "alert_material", "id": str(mid)} for mid in mids]
            whole = (await send("POST", "/tasks", create(scope(aids[:1], "whole_case"), refs[:1])))["task"]
            await change(aids)
            expanded = await capture()
            assert expanded.tasks[whole["id"]].usable_feedback
            assert expanded.tasks[whole["id"]].revision["result_scope"] == scope(aids[:1], "whole_case")
            await reject(whole, "task_whole_case_scope_incomplete", result_text=str(uuid4()))
            await reject(whole, "task_whole_case_scope_incomplete", source_refs=refs)
            initial = create(scope(aids[:1]), refs)
            receipt = await send("POST", "/tasks", initial)
            task = receipt["task"]
            path, vid = "/tasks/" + task["id"], task["current_revision_id"]
            assessment = await adopted_revision(service, tenant, actor, cid, rev, vid)
            original = await capture()
            assert original.tasks[task["id"]].usable_feedback
            await change(aids[:1])
            removed = await capture()
            save("preconditions", {"tenant": tenant, "case_id": cid, "task": task,
                                   "before": original.model_dump(mode="json"), "after": removed.model_dump(mode="json")})
            assert await send("POST", "/tasks", initial) == receipt
            old_path = "$.adopted_task_revisions." + vid
            assert (removed.tasks[task["id"]].usable_feedback, removed.citation_roles[old_path]) == (
                False, "execution_receipt")
            assert "task_source_reference_outside_case" in removed.tasks[task["id"]].limitations
            assert vid not in {r["id"] for r in c1.selected_refs(removed)}
            hidden = {old_path, "$.tasks." + task["id"] + ".revision"}
            assert hidden.isdisjoint(r["ref"]["source_path"] for r in candidates(removed, uuid4(), []))
            await reject(task, "task_source_reference_outside_case", result_text=str(uuid4()))
            await reject(task, "task_source_reference_outside_case", result_scope=scope(aids[:1], "whole_case"))
            assert not unchanged(original, business_view(removed), incident_ids=set())
            assert unchanged(removed, business_view(await capture()), incident_ids=set())
            await reject(task, "task_row_version_conflict", 409, expected_row_version=task["row_version"] + 1)
            await reject(task, "case_scope_revision_conflict", 409, expected_scope_revision=rev - 1)
            await reject(task, "task_source_reference_not_found", 404,
                         source_refs=[{"type": "alert_material", "id": str(uuid4())}])
            assert not (await send("PUT", path, edit(task)))["changed"]
            metadata = (await send("PUT", path, edit(task, assignee_id=str(actor.user_id))))["task"]
            for key in ("completed_at", "completed_by", "result_text", "source_refs", "result_scope"):
                assert task["current"][key] == metadata["current"][key]
            assert unchanged(removed, business_view(await capture()), incident_ids=set())
            withdrawn = (await send("PUT", path, edit(metadata, state="in_progress")))["task"]
            assert withdrawn["current"]["completed_at"] is None
            await reject(withdrawn, "task_source_reference_outside_case", state="completed")
            valid = [refs[0], {"type": "artifact", "id": str(artifact_id)},
                     {"type": "task_revision", "id": whole["current_revision_id"]}]
            corrected = (await send("PUT", path, edit(withdrawn, state="completed", source_refs=valid,
                                                      result_text=str(uuid4()))))["task"]
            assert corrected["current"]["completed_at"] != task["current"]["completed_at"]
            assert [r["role"] for r in corrected["current"]["source_refs"]] == [
                "observation", "execution_receipt", "human_statement"]
            assert await send("GET", path + "/revisions/" + vid) == task["current"]
            current = await capture()
            assert not unchanged(removed, business_view(current), incident_ids=set())
            assert current.tasks[task["id"]].usable_feedback
            assert current.current_assessment["id"] == str(assessment)
            assert current.adopted_task_revisions[vid] == original.adopted_task_revisions[vid]
            assert current.citation_roles[old_path] == "execution_receipt"
            assert any(o.section == "adopted_task_revisions" and str(o.source_id) == vid
                       and o.reason == "task_source_reference_outside_case" for o in current.omissions)
            assert vid not in {r["id"] for r in c1.selected_refs(current)}
            assert old_path not in {r["ref"]["source_path"] for r in candidates(current, uuid4(), [])}
            save("corrected", current.model_dump(mode="json"))
            return case, aids, task, corrected, current
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        app.state.business_context = saved_context
        save("http", calls)
