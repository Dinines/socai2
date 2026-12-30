"""Direct application and native HTTP checks. PG is supplied by an isolated caller."""

import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.socai2.baseline_contracts import FULL_EXECUTOR_VERSION, Publication, Start
from app.socai2.baseline_store import CA, A, C, digest
from app.socai2.case_contracts import PrepareBaseline
from app.socai2.runtime_policy import active_policy
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.adapters.services import CaseBackend
from investigation_http.dependencies import case_service
from investigation_http.main import app
from sqlalchemy import insert, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

PATH = "/api/v1/socai2/cases/{case_id}/assessments"


def test_human_assessment_contract():
    api = app.openapi()
    path = api["paths"][PATH]
    assert set(path) == {"get", "post"}
    schemas = api["components"]["schemas"]
    root = Path(__file__).resolve().parents[3]
    spec = json.loads((root / "docs/integration/case-human-assessment.openapi.json").read_text())
    assert spec["paths"] == {PATH: {"post": path["post"]}}
    assert all(schemas[name] == model for name, model in spec["components"]["schemas"].items())
    request = schemas["HumanAssessmentRequest"]
    assert request["additionalProperties"] is False
    assert (
        set(request["required"])
        == set(request["properties"])
        == {
            "operation_key",
            "expected_assessment_id",
            "expected_scope_revision",
            "conclusion",
            "human_verdict",
            "reason",
        }
    )
    for model, key in (("HumanAssessmentRequest", "expected_assessment_id"),
                       ("HumanAssessmentReceipt", "previous_assessment_id")):
        assert key in schemas[model]["required"]
        assert schemas[model]["properties"][key]["anyOf"] == [
            {"type": "string", "format": "uuid"}, {"type": "null"}
        ]
    for model in ("AdoptedAssessment", "AssessmentPageView"):
        assert {"previous_assessment_id", "human_verdict", "business_verdict"} <= set(schemas[model]["properties"])


async def exercise(engine, tenant, actor, record):
    """Use fresh cases on a dedicated database. Only prepared publications, no model."""
    service = CaseBackend(async_sessionmaker(engine, expire_on_commit=False))
    cid, other, aid, mid = (uuid4() for _ in range(4))
    async with service.transaction(tenant) as store:
        await store.db.execute(
            insert(A).values(
                id=aid,
                tenant_id=tenant,
                source_namespace="lyc",
                source_identity_key=uuid4().hex,
                title=uuid4().hex,
                event_time=await store.now(),
                event_time_source="source",
            )
        )
        await store.db.execute(
            insert(m.AlertMaterials).values(
                id=mid,
                tenant_id=tenant,
                alert_id=aid,
                revision=1,
                raw_text="{}",
                raw_json={},
                detection={},
                source_scope={},
                retention={},
                material_state="complete",
            )
        )
        await store.db.execute(update(A).where(*store.where(A, A.c.id == aid)).values(latest_material_id=mid))
        for case in (cid, other):
            await store.db.execute(
                insert(C).values(
                    id=case,
                    tenant_id=tenant,
                    continuation_root_case_id=case,
                    receiving_case_id=case,
                    source_namespace="lyc",
                    title=uuid4().hex,
                    scope_revision=1,
                    created_by=actor.user_id,
                )
            )
            await store.db.execute(
                insert(CA).values(
                    id=uuid4(),
                    tenant_id=tenant,
                    case_id=case,
                    alert_id=aid,
                    membership_source="manual",
                    source_operation_id=uuid4(),
                )
            )

    async def begin():
        prepared = await service.prepare_baseline(
            tenant,
            cid,
            PrepareBaseline(operation_key=uuid4(), expected_scope_revision=1),
            actor=actor,
        )
        async with service.transaction(tenant, readonly=True) as store:
            limits = active_policy().case.limits(await store.now(), FULL_EXECUTOR_VERSION)

        async def idle(claim):
            assert claim.newly_claimed

        await service.start(
            tenant,
            cid,
            prepared.pending_run_id,
            Start(operation_key=uuid4(), expected_scope_revision=1),
            actor=actor,
            executor=idle,
            executor_version=FULL_EXECUTOR_VERSION,
            limits=limits,
        )
        return prepared.pending_run_id

    async def finish(run, verdict, state, *, system=False):
        report = Publication(
            operation_key=uuid4(),
            terminal_state="completed",
            stop_reason="completed",
            title=uuid4().hex,
            conclusion=uuid4().hex,
            conclusion_state="uncertain",
            conclusion_origin="system" if system else "model",
            validation_state="system_only" if system else "accepted",
            business_verdict=verdict,
            closing_note=uuid4().hex,
            findings=[],
            questions=[],
            recommendations=[],
            change_kind="initial",
            change_summary=None,
            case_impact={
                "summary": None,
                "supported_changes": [],
                "cannot_generalize": [],
                "next_steps": [],
                "affected_scope": {
                    "kind": "whole_case",
                    "alert_ids": [aid],
                    "object_keys": [],
                    "window_start": None,
                    "window_end": None,
                    "limitations": [],
                },
            },
            delivery_state="partial",
            members=[
                {
                    "alert_id": aid,
                    "read_state": "read",
                    "assessment_state": "unresolved",
                    "conclusion_covered": not system,
                    "assessment": None,
                    "limitations": uuid4().hex,
                    "evidence_refs": [],
                }
            ],
        )
        receipt = await service.publish(tenant, cid, run, report)
        assert receipt["adoption"]["state"] == state
        return receipt["result_id"], report.conclusion

    async def calls():
        async with service.transaction(tenant, readonly=True) as store:
            return (
                await store.db.execute(
                    text("""
                SELECT (SELECT count(*) FROM socai2.analysis_tasks WHERE tenant_id=:t AND subject_type='case' AND subject_id=:c),
                       (SELECT count(*) FROM socai2.runs WHERE tenant_id=:t AND case_id=:c),
                       (SELECT count(*) FROM socai2.artifacts WHERE tenant_id=:t AND case_id=:c AND kind='model_request'),
                       (SELECT count(*) FROM socai2.run_steps s JOIN socai2.runs r ON s.run_id=r.id
                         AND s.tenant_id=r.tenant_id WHERE r.tenant_id=:t AND r.case_id=:c AND s.kind='model')
            """),
                    {"t": tenant, "c": cid},
                )
            ).one()

    prefix = f"/api/v1/socai2/cases/{cid}"
    first = await begin()
    source, original = await finish(first, "needs_review", "adopted")
    record("initial_automatic_adoption")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            app.state,
            "business_context",
            BusinessContext(tenant, actor.user_id, actor.name),
            raising=False,
        )
        mp.setitem(app.dependency_overrides, case_service, lambda: service)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:

            async def read(suffix=""):
                response = await client.get(prefix + suffix)
                assert response.status_code == 200
                return response.json()

            async def post(suffix, body, expected=200):
                response = await client.post(prefix + suffix, json=body)
                assert response.status_code == expected
                return response.json()

            prior = await read()
            old = prior["case"]["current_assessment_id"]
            assert old and prior["current_assessment"]["business_verdict"] == "needs_review"
            assert prior["current_assessment"]["value"]["conclusion"] == original
            room = await read("/war-room")
            before = await calls()
            reply = await post(
                "/war-room/replies",
                {
                    "operation_key": str(uuid4()),
                    "target": {"kind": "assessment", "assessment_id": old},
                    "body": uuid4().hex + "\n" + uuid4().hex,
                },
            )
            assert (await read())["current_assessment"] == prior["current_assessment"]
            assert await calls() == before
            record("reply_only")
            started_before = await begin()
            before = await calls()
            baseline = await read("/assessments")
            assert baseline["total"] == 1
            source_path = f"/results/{source}"
            first_preview = await read(source_path + "/adoption-preview")
            original_view = copy.deepcopy(first_preview)
            token = original_view.pop("review_token")
            for field in ("human_verdict", "previous_assessment_id"):
                assert original_view["current_assessment"].pop(field) is None
            assert digest(original_view) == token
            request = {
                "operation_key": str(uuid4()),
                "expected_assessment_id": old,
                "expected_scope_revision": prior["case"]["scope_revision"],
                "human_verdict": "benign",
                "conclusion": uuid4().hex + "\n" + uuid4().hex,
                "reason": uuid4().hex,
            }
            with pytest.MonkeyPatch.context() as unbound:
                unbound.setattr(app.state, "business_context", BusinessContext(tenant, uuid4(), actor.name))
                await post("/assessments", request, 403)
            for invalid in (
                {"reason": " \n"},
                {"conclusion": " "},
                {"actor_id": str(actor.user_id)},
                {"expected_scope_revision": True},
                {"human_verdict": "unresolved"},
            ):
                await post("/assessments", {**request, **invalid}, 422)
            await post("/assessments", {k: v for k, v in request.items() if k != "reason"}, 422)
            await post("/assessments?actor_id=1", request, 422)
            assert (await client.post(PATH.format(case_id=other), json=request)).status_code == 409
            assert (await post("/assessments", {**request, "expected_scope_revision": 0}, 409))[
                "detail"
            ] == "case_scope_revision_conflict"
            assert (
                await post(
                    "/assessments",
                    {**request, "expected_assessment_id": str(uuid4())},
                    409,
                )
            )["detail"] == "assessment_version_conflict"
            assert await read("/assessments") == baseline
            record("invalid_rejected")
            saved = await post("/assessments", request)
            assert await post("/assessments", request) == saved
            assert (await post("/assessments", {**request, "reason": uuid4().hex}, 409))[
                "detail"
            ] == "operation_key_conflict"
            await post("/assessments", {**request, "operation_key": str(uuid4())}, 409)
            assert saved["previous_assessment_id"] == old
            human = saved["assessment_id"]
            current = await read()
            history = await read("/assessments")
            top, initial = history["items"]
            assert initial == baseline["items"][0]
            assert initial["sources"][0]["result_id"] == source
            assert initial["results"][0]["source_run_id"] == str(first)
            assert initial["results"][0]["conclusion"] == original
            assert current["case"]["current_assessment_id"] == top["id"] == human
            assert top["origin"] == "human" and top["previous_assessment_id"] == old
            assert top["revision"] == saved["assessment_revision"] == initial["revision"] + 1
            assert top["adopted_by"] == str(actor.user_id) and top["actor"] == actor.snapshot()
            assert top["formed_at"] == top["adopted_at"] and top["formed_at"]
            assert top["business_verdict"] is None and not top["sources"] and not top["results"]
            assert [x["alert_id"] for x in top["members"]] == [str(aid)]
            assert current["current_assessment"]["business_verdict"] is None
            assert current["page_data"]["assessment"]["human_verdict"] == request["human_verdict"]
            for field in ("human_verdict", "conclusion", "reason"):
                assert top[field] == current["current_assessment"]["value"][field] == request[field]
            replies = (await read("/war-room/replies"))["items"]
            assert replies == [{**reply, "is_current": False}]
            assert await read("/war-room") == room and await calls() == before
            async with service.transaction(tenant, readonly=True) as store:
                event = (
                    await store.db.execute(
                        text("""
                    SELECT a.actor, t.before_value, t.after_value
                    FROM socai2.activities a JOIN socai2.activity_targets t
                      ON a.id=t.activity_id AND a.tenant_id=t.tenant_id
                    WHERE a.tenant_id=:t AND a.subject_case_id=:c AND t.case_id=:c
                      AND a.operation_id=:op AND a.action='case_human_assessment_created'
                """),
                        {"t": tenant, "c": cid, "op": request["operation_key"]},
                    )
                ).one()
                assert event.actor == actor.snapshot()
                assert event.before_value["current_assessment_id"] == old
                assert event.after_value["current_assessment_id"] == human
                assert event.after_value["operation_receipt"]["outcome"] == saved
            record("human_revision_and_replay")

            decision = {
                "operation_key": str(uuid4()),
                "reason": uuid4().hex,
                "expected_review_token": first_preview["review_token"],
            }
            assert (await post(source_path + "/adopt", decision, 409))["detail"] == "result_adoption_preview_changed"
            pending = await read(source_path + "/adoption-preview")
            assert pending["current_assessment"] == top and pending["requires_pending_work_acknowledgement"]
            decision["expected_review_token"] = pending["review_token"]
            assert (await post(source_path + "/adopt", decision, 409))[
                "detail"
            ] == "result_adoption_pending_work_confirmation_required"
            assert await read("/assessments") == history
            record("adoption_gates")
            earlier, early_text = await finish(started_before, "malicious", "newer_assessment")
            assert (await read("/results/" + earlier))["result"]["conclusion"] == early_text
            assert await read("/assessments") == history
            record("already_running_preserved")
            later = await begin()
            latest, latest_text = await finish(later, "false_positive", "existing_judgment_preserved")
            latest_path = "/results/" + latest
            result = (await read(latest_path))["result"]
            assert result["conclusion"] == latest_text and result["business_verdict"] == "false_positive"
            assert result["source_run_id"] == str(later) and result["delivery_state"] == "partial"
            recent = (await read("/history"))["items"][0]
            assert recent["result"]["id"] == latest and recent["run"]["id"] == str(later)
            assert (await read())["case"]["current_assessment_id"] == human
            assert await read("/assessments") == history
            record("later_and_history_preserved")
            closing, _ = await finish(await begin(), None, "existing_judgment_preserved", system=True)
            unavailable = await read(f"/results/{closing}/adoption-preview")
            assert not unavailable["can_adopt"]
            decision["expected_review_token"] = unavailable["review_token"]
            await post(f"/results/{closing}/adopt", decision, 409)
            assert (await read())["case"]["current_assessment_id"] == human
            assert await read("/assessments") == history
            record("system_closing_preserved")
            preview = await read(latest_path + "/adoption-preview")
            assert preview["can_adopt"] and preview["current_assessment"]["id"] == human
            assert await read("/assessments") == history
            decision["expected_review_token"] = preview["review_token"]
            before = await calls()
            adopted = await post(latest_path + "/adopt", decision)
            assert adopted == await post(latest_path + "/adopt", decision)
            assert adopted["previous_assessment_id"] == human and adopted["result_id"] == latest
            assert await post("/assessments", request) == saved
            assert (await read())["case"]["current_assessment_id"] == adopted["assessment_id"]
            accepted, previous, first_row = (await read("/assessments"))["items"]
            assert previous == top and first_row == initial
            assert accepted["origin"] == "model" and accepted["human_verdict"] is None
            assert accepted["adopted_by"] == str(actor.user_id) and accepted["previous_assessment_id"] == human
            assert (
                accepted["conclusion"] == latest_text and accepted["business_verdict"] == result["business_verdict"]
            )
            assert accepted["reason"] == decision["reason"] and accepted["sources"][0]["result_id"] == latest
            assert await read("/war-room") == room and await calls() == before
            record("explicit_adoption_and_late_replay")
            # A model conclusion selected by a person remains a model conclusion.
            last, _ = await finish(await begin(), "needs_review", "adopted")
            assert (await read("/assessments"))["items"][0]["sources"][0]["result_id"] == last
            assert (await read("/results/" + source))["result"]["conclusion"] == original
            assert (await read("/war-room/replies"))["items"] == replies
            record("model_selected_by_human_not_locked")
