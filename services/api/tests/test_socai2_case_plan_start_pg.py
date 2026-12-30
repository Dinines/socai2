"""Plan confirmation to report and closure, with real isolated storage."""

import json
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.socai2.proactive_evidence import model_observations
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE
from test_socai2_proactive_evidence import log_lake
from test_socai2_proactive_http_pg import (
    CASES,
    assert_no_investigation,
    change_once,
    create_proactive,
    prepare_scope,
    proactive_body,
    proactive_http,  # noqa: F401
    read_http,
    saved_plan,
)
from test_socai2_statistics_models_pg import _page as model_statistics

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required"),
]


@pytest.mark.parametrize(
    "source", ["log", "no-evidence", "selected", "unknown", "timeout", "followup", "log-followup"]
)
async def test_confirm_dispatch_report_close(proactive_http, monkeypatch, source):  # noqa: F811
    from app.socai2 import proactive_execution

    flow, client = proactive_http
    body = proactive_body()
    has_log = source in ("log", "unknown", "timeout", "log-followup")
    if source == "log-followup":
        now = await flow.repo.now()
        body["time_from"] = (now - timedelta(minutes=1)).isoformat()
        body["time_to"] = (now + timedelta(minutes=1)).isoformat()
    selected = source in {"selected", "followup"}
    if selected:
        await flow.add(flow.ports[0], device_uid=body["object"]["device_id"])
        body["time_from"] = (flow.event_time - timedelta(minutes=1)).isoformat()
        body["time_to"] = (flow.event_time + timedelta(minutes=1)).isoformat()
    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])
    path = f"{CASES}/{flow.cid}"
    start = path + "/plan-start"
    await prepare_scope(
        flow, monkeypatch, lake=log_lake(flow.tenant, body, matched=has_log)
    )
    plan = await saved_plan(flow, client)
    assert plan["status"] == "awaiting_confirmation"
    assert plan["logs"] == (["L1"] if has_log else [])
    if selected:
        (hit,) = plan["alerts"]
        await change_once(
            client,
            path + "/select-alert",
            plan,
            alert_id=hit["alert_id"],
            material_id=hit["material_id"],
        )
        refs = [hit["ref"]]
    else:
        assert not plan["alerts"]
        refs = plan["logs"]
    assert (await read_http(client, start))["state"] == "not_started"
    if source == "log-followup":
        from app.socai2.baseline_store import StoreError

        for intent in ("check", "rerun"):
            with pytest.raises(StoreError, match="case_confirmation_required"):
                await flow.tasks.submit(
                    flow.tenant,
                    kind="case_investigation",
                    subject_id=flow.cid,
                    intent=intent,
                    source="user",
                    submitted_by=flow.actor.user_id,
                    operation_key=uuid4(),
                )
    await assert_no_investigation(flow, case_only=selected)
    existing = await flow.task_ids()

    command = {
        "operation_key": str(uuid4()),
        "scope_version": plan["scope_version"],
        "plan_version": plan["plan_version"],
        "questions": ["核对活动对应的会话。"],
    }
    confirmed = await client.post(start, json=command)
    assert confirmed.status_code == 200
    accepted = confirmed.json()
    replay = await client.post(start, json=command)
    assert replay.status_code == 200 and replay.json() == accepted
    assert accepted["state"] == "accepted" and accepted["report"] is None
    assert accepted["questions"] == command["questions"]
    tid = UUID(accepted["task_id"])
    assert await flow.task_ids() == {**existing, tid: "case"}
    views = []

    async def prepare_call(service, tenant_id, gateway, messages, *args, **kwargs):
        views.append(json.loads(messages[1]["content"]))
        return gateway, {"wire": {"messages": messages}}

    async def execute_call(gateway, request, remaining):
        if source == "unknown":
            raise TimeoutError
        if source == "timeout":
            return {
                "execution": "unknown",
                "request_dispatched": True,
                "error": "call_timeout",
            }
        answer = {
            "conclusion": "观察到相关活动，仍需复核。",
            "verdict": "needs_review",
            "impact": "影响尚未确定。",
            "refs": refs,
            "gaps": [],
        }

        return {"execution": "returned", "content": json.dumps(answer)}

    monkeypatch.setattr(proactive_execution, "prepare_call", prepare_call)
    monkeypatch.setattr(proactive_execution, "execute_call", execute_call)
    task, _, outcome, result = await flow.dispatch(tid)
    assert task["intent"] == "initial"
    assert outcome.outcome == result["status"] == "completed"
    assert len(result["attempts"]) == 1
    delivered = await read_http(client, start)
    assert delivered["task_id"] == str(tid) and delivered["state"] == result["status"]
    assert delivered["questions"] == command["questions"]
    report = delivered["report"]
    assert report["run_id"] == str(result["latest_run_id"])
    assert [report["result_id"]] == [str(r["id"]) for r in result["results"]]
    assert report["scope_version"] == plan["scope_version"]
    assert report["plan_version"] == plan["plan_version"]
    assert report["member_count"] == report["covered_count"] == len(flow.members)
    assert report["observations"] == plan["observations"]
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        context = await store.read_context(flow.cid, result["latest_run_id"])
        frozen = context.update_context["confirmed_plan"]
        assert frozen["observations"] == report["observations"]
        assert frozen["questions"][-1]["question"] == command["questions"][0]
        evidence = await store.db.scalar(
            text(
                "SELECT evidence FROM socai2.case_investigation_plans "
                "WHERE tenant_id=:tenant AND case_id=:cid AND plan_version=:version"
            ),
            {"tenant": flow.tenant, "cid": flow.cid, "version": report["plan_version"]},
        )
        assert frozen["logs"] == {
            ref: record["record_ref"]
            for ref, record in zip(plan["logs"], evidence["logs"], strict=True)
        }
    if source in {"log", "unknown", "timeout"}:
        page = await model_statistics(flow, dimension="stage", group="object_review")
        (step,) = page.items
        assert step.refs["task_id"] == str(tid)
        calls = page.summary["model_calls"]
        if source == "unknown":
            assert calls.unknown == 1 and calls.value is None
            assert step.dimensions["state"] == "dispatch_unknown"
        else:
            assert calls.value == 1 and calls.unknown == 0
            assert page.summary["unknown_calls"].value == int(source == "timeout")
            assert page.summary["timeout_calls"].value == int(source == "timeout")
    detail = await read_http(client, path)
    if refs:
        (view,) = views
        assert view["observations"] == model_observations(plan["observations"])
        assert view["questions"][-1]["question"] == command["questions"][0]
    if source in {"log", "log-followup"} or selected:
        assert report["delivery"] == "complete"
        assert report["model_status"] == "generated" and report["refs"] == refs
        assert report["verdict"] == "needs_review" and report["conclusion"]
        assert report["adoption"] == "adopted"
        assessment = detail["current_assessment"]
        assert (
            assessment
            and assessment["value"]["id"] == detail["case"]["current_assessment_id"]
        )
        assert {s["result_id"] for s in assessment["sources"]} == {report["result_id"]}
        risk = detail["risk_impact"]
        assert risk["result_id"] == report["result_id"]
        assert risk["impact_summary"] == report["impact"]
        assert not risk["confirmed"] and not risk["residual_risks"]
    else:
        if source == "no-evidence":
            assert not views and report["model_status"] == "no_evidence"
        else:
            assert report["model_status"] == "unknown"
        assert report["adoption"] != "adopted" and detail["current_assessment"] is None
        assert detail["risk_impact"] is None
        assert report["delivery"] == "partial" and report["gaps"]
        assert report["verdict"] is None and not report["refs"]
    saved = (await read_http(client, path + "/results/" + report["result_id"]))[
        "result"
    ]
    assert saved["source_run_id"] == report["run_id"]
    assert saved["delivery_state"] == report["delivery"]
    assert saved["business_verdict"] == report["verdict"]
    from app.socai2.case_report_editions import original as original_edition

    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        frozen_report = await original_edition(
            store, flow.cid, UUID(report["result_id"])
        )
        assert frozen_report.source_report_id == UUID(saved["report_artifact_id"])
        assert len({section.key for section in frozen_report.sections}) == 9
    editions = path + "/results/" + report["result_id"] + "/reports"
    initial = (await read_http(client, editions))["items"]
    assert initial == [frozen_report.model_dump(mode="json")]
    assert (
        await read_http(client, editions + "/" + initial[0]["report_id"]) == initial[0]
    )
    if source in {"log", "no-evidence"}:
        review = {
            "operation_key": str(uuid4()),
            "run_id": report["run_id"],
            "original_id": initial[0]["report_id"],
            "chain_version_id": initial[0]["chain_version_id"],
            "reason": "复核取证范围",
            "impact": "影响范围需要补证",
        }
        created = await client.post(editions, json=review)
        assert created.status_code == 200
        reviewed = created.json()
        assert reviewed["kind"] == "reviewed" and len(reviewed["sections"]) == 9
        assert (
            reviewed["original_id"] == initial[0]["report_id"] and reviewed["changes"]
        )
        assert (await client.post(editions, json=review)).json() == reviewed
        assert (await read_http(client, editions))["items"] == [initial[0], reviewed]
    history = await read_http(client, path + "/investigations")
    card = next(c for c in history["items"] if c["run_id"] == report["run_id"])
    assert card["delivery_state"] == report["delivery"]
    assert card["preview"]["result_id"] == report["result_id"]
    original = await read_http(
        client,
        path
        + "/runs/"
        + report["run_id"]
        + "/artifacts/"
        + saved["report_artifact_id"],
    )
    assert original["artifact"]["schema_version"] == proactive_execution.REPORT
    assert original["content_json"] == {
        k: v for k, v in report.items() if k != "adoption"
    }
    preview = await read_http(
        client, path + "/results/" + report["result_id"] + "/adoption-preview"
    )
    assert preview["can_adopt"] == bool(report["verdict"])
    if not report["verdict"]:
        assert saved["conclusion_state"] == "unavailable"
    members = detail["members"]
    assert {UUID(m["alert_id"]) for m in members} == set(flow.members)
    if source in {"followup", "log-followup"}:
        from app.socai2 import proactive_evidence

        if not selected:
            from app.socai2.case_adoption import assess
            from app.socai2.case_adoption_contracts import HumanAssessmentRequest

            decision = await assess(
                flow.service,
                flow.tenant,
                flow.cid,
                HumanAssessmentRequest(
                    operation_key=uuid4(),
                    expected_assessment_id=detail["case"]["current_assessment_id"],
                    expected_scope_revision=preview["scope_revision"],
                    human_verdict="needs_review",
                    conclusion="待补充材料",
                    reason="核对范围",
                ),
                flow.actor,
            )
            await flow.add(flow.ports[0], device_uid=body["object"]["device_id"])

        lake = log_lake(flow.tenant, body)
        monkeypatch.setattr(proactive_evidence, "active_profile", lambda: lake.profile)
        monkeypatch.setattr(proactive_evidence, "LakeQueries", lambda _: lake)
        async def unexpected_background(*args, **kwargs):
            pytest.fail("follow-up queried plan-only background")

        monkeypatch.setattr(proactive_evidence, "_guidance", unexpected_background)
        monkeypatch.setattr(proactive_evidence, "collect_background", unexpected_background)
        for intent in ("check", "rerun", "check"):
            task = await flow.tasks.submit(
                flow.tenant,
                kind="case_investigation",
                subject_id=flow.cid,
                intent=intent,
                source="user",
                submitted_by=flow.actor.user_id,
                operation_key=uuid4(),
            )
            follow_id = task["task_id"]
            task = await flow.repo.task(follow_id)
            existing[follow_id] = "case"
            if intent == "check" and len(views) == 3:
                await flow.repo.enqueued(follow_id)
                attempt = await flow.repo.prepare(
                    task, started_at=await flow.repo.now()
                )
                material = await flow.executors[task["kind"]].load(task)
                assert (
                    await flow.repo.begin(task, material, attempt_id=attempt["id"])
                    is None
                )
                assert (await flow.repo.task(follow_id))["state"] == "skipped"
                break
            _, _, _, follow = await flow.dispatch(follow_id)
            (result_row,) = follow["results"]
            assert str(result_row["id"]) != report["result_id"]
            async with flow.read.transaction(flow.tenant, readonly=True) as store:
                current = await store.read_context(flow.cid, follow["latest_run_id"])
                snapshot = current.update_context["confirmed_plan"]
                assert snapshot["task_id"] == str(follow_id)
                assert snapshot["start_task_id"] == str(tid)
                assert snapshot["logs"] and snapshot["alerts"]
                for background_key in ("knowledge", "asset_background"):
                    assert snapshot["sources"][background_key] == plan["sources"][background_key]
                if selected:
                    assert snapshot["alerts"] == plan["alerts"]
                else:
                    assert not plan["alerts"] and not await store.members(flow.cid)
                    assert snapshot["scope"] == frozen["scope"]
                    case = await store.case(flow.cid, lock=False)
                    assert case["current_assessment_id"] == decision.assessment_id
                assert snapshot["questions"][-1]["question"] == command["questions"][0]
                assert (
                    model_observations(snapshot["observations"])
                    == views[-1]["observations"]
                    != model_observations(plan["observations"])
                )
            preview = await read_http(
                client, f"{path}/results/{result_row['id']}/adoption-preview"
            )
            assert preview["can_adopt"] and not preview["uncovered_alert_ids"]
        assert len(views) == 3
    management = await read_http(client, path + "/management")
    assert management["can_close"]
    closed = await client.post(
        path + "/close",
        json={
            "operation_key": str(uuid4()),
            "expected_row_version": management["case"]["row_version"],
        },
    )
    assert closed.status_code == 200 and closed.json()["changed"]
    final = await read_http(client, path + "/management")
    assert final["case"]["handling_status"] == "resolved" and final["can_reopen"]
    assert await read_http(client, start) == delivered
    assert await flow.task_ids() == {**existing, tid: "case"}


async def test_inflight_scope_then_single_increment(proactive_http, monkeypatch):  # noqa: F811
    from datetime import datetime

    from app.socai2 import proactive_execution
    from app.socai2.case_adoption import read_preview
    from app.socai2.case_plan_start import for_task

    flow, client = proactive_http
    body = proactive_body()
    flow.cid = UUID((await create_proactive(client, body))["case_id"])
    path = f"{CASES}/{flow.cid}"
    lake = log_lake(flow.tenant, body)
    await prepare_scope(flow, monkeypatch, lake=lake)
    plan = await saved_plan(flow, client)
    start = path + "/plan-start"
    accepted = await change_once_start(client, start, plan)
    first_id = UUID(accepted["task_id"])
    calls = []

    async def analyze(service, tenant, view, limits, receipt):
        calls.append(view)
        if len(calls) == 1:
            end = datetime.fromisoformat(body["time_to"].replace("Z", "+00:00"))
            await change_once(
                client,
                path + "/scope",
                plan,
                time_to=(end + timedelta(hours=1)).isoformat(),
            )
            assert await prepare_scope(flow, monkeypatch, lake=lake) is None
            assert (await read_http(client, start))["task_id"] is None
        answer = {
            "conclusion": "待复核",
            "impact": "未知",
            "verdict": "needs_review",
            "refs": list(view["observations"]),
            "gaps": [],
        }
        receipt.update(execution="returned", content=json.dumps(answer))
        return answer

    monkeypatch.setattr(proactive_execution, "analyze", analyze)
    await flow.dispatch(first_id)
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        history = (await for_task(store, first_id))["report"]
    assert history["adoption"] == "stale_scope"
    assert (await read_http(client, path))["current_assessment"] is None
    assert await prepare_scope(flow, monkeypatch, lake=lake)
    next_start = await read_http(client, start)
    assert next_start["scope_version"] == plan["scope_version"] + 1
    assert await prepare_scope(flow, monkeypatch, lake=lake) is None
    await flow.dispatch(UUID(next_start["task_id"]))
    assert len(calls) == 2
    assert next_start["questions"] == accepted["questions"]
    assert calls[1]["questions"][-1]["question"] == accepted["questions"][0]
    assert (await read_http(client, start))["report"]["adoption"] == "adopted"
    previous = await read_preview(
        flow.read, flow.tenant, flow.cid, UUID(history["result_id"])
    )
    assert (
        not previous.can_adopt
        and "result_scope_not_current" in previous.refusal_reasons
    )


async def change_once_start(client, start, plan):
    command = {
        "operation_key": str(uuid4()),
        "scope_version": plan["scope_version"],
        "plan_version": plan["plan_version"],
        "questions": ["适用范围内是否存在反证？"],
    }
    response = await client.post(start, json=command)
    assert response.status_code == 200
    return response.json()


async def test_shrink_stops_next_source(proactive_http, monkeypatch):  # noqa: F811
    from datetime import datetime

    flow, client = proactive_http
    body = proactive_body()
    flow.cid = UUID((await create_proactive(client, body))["case_id"])
    path = f"{CASES}/{flow.cid}"
    plan = await read_http(client, path + "/investigation-plan")
    lake = log_lake(flow.tenant, body)
    lake.profile.scopes *= 2
    starts = []
    cut = datetime.fromisoformat(body["time_from"].replace("Z", "+00:00")) + timedelta(
        minutes=5
    )

    async def evidence(tenant, query):
        starts.append(query.start)
        if len(starts) == 1:
            await change_once(client, path + "/scope", plan, time_from=cut.isoformat())
        return []

    lake.evidence = evidence
    assert await prepare_scope(flow, monkeypatch, lake=lake) is None
    assert len(starts) == 1
    new_plan = await prepare_scope(flow, monkeypatch, lake=lake)
    assert new_plan.status == "awaiting_confirmation"
    assert starts[1:] == [cut, cut]
    assert (await read_http(client, path + "/plan-start"))["task_id"] is None


async def test_ordinary_scope_change_preserves_human(proactive_http, monkeypatch):  # noqa: F811
    from app.socai2 import investigation_plan
    from app.socai2.case_adoption import assess, read_preview
    from app.socai2.case_adoption_contracts import HumanAssessmentRequest
    from test_socai2_activity_flow_pg import Gateway
    from test_socai2_incident_escalation_pg import diagnosed, manual, request_for

    async def no_model(*args):
        return None

    monkeypatch.setattr(investigation_plan, "generate", no_model)
    flow, client = proactive_http
    await diagnosed(flow)
    receipt = await manual(flow, await request_for(flow))
    flow.cid = receipt.allocation.primary_case_id
    (allocation,) = receipt.allocation.allocations
    path = f"{CASES}/{flow.cid}"
    complete = Gateway.complete
    decisions = []

    async def in_flight(gateway, wire, timeout):
        if not decisions:
            plan = await saved_plan(flow, client)
            body = proactive_body()
            await change_once(
                client,
                path + "/scope",
                plan,
                **{k: body[k] for k in ("object", "time_from", "time_to")},
            )
            assert await prepare_scope(flow, monkeypatch) is None
            command = HumanAssessmentRequest(
                operation_key=uuid4(),
                expected_assessment_id=None,
                expected_scope_revision=plan["scope_version"],
                human_verdict="needs_review",
                conclusion="待补充材料",
                reason="核对范围",
            )
            decisions.append(
                await assess(flow.service, flow.tenant, flow.cid, command, flow.actor)
            )
        return await complete(gateway, wire, timeout)

    monkeypatch.setattr(Gateway, "complete", in_flight)
    _, _, outcome, task = await flow.dispatch(allocation.initial_task.task_id)
    assert outcome.outcome == "completed"
    (decision,) = decisions
    previous = await read_preview(
        flow.read, flow.tenant, flow.cid, task["results"][0]["id"]
    )
    assert (
        not previous.can_adopt
        and "result_scope_not_current" in previous.refusal_reasons
    )
    assert await prepare_scope(flow, monkeypatch)
    start = await read_http(client, path + "/plan-start")
    await flow.dispatch(UUID(start["task_id"]))
    report = (await read_http(client, path + "/plan-start"))["report"]
    assert report["delivery"] == "partial" and report["adoption"] != "adopted"
    assert report["covered_count"] < report["member_count"] and report["gaps"]
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case = await store.case(flow.cid, lock=False)
        assert case["current_assessment_id"] == decision.assessment_id


async def test_incident_rerun_after_increment(proactive_http, monkeypatch):  # noqa: F811
    from test_socai2_proactive_http_pg import (
        test_manual_scope_after_first_run_queues_increment as expand,
    )

    await expand(proactive_http, monkeypatch)
    flow, client = proactive_http
    path = f"{CASES}/{flow.cid}"
    original = await read_http(client, path + "/plan-start")
    task = await flow.tasks.submit(
        flow.tenant,
        kind="case_investigation",
        subject_id=flow.cid,
        intent="rerun",
        source="user",
        submitted_by=flow.actor.user_id,
        operation_key=uuid4(),
    )
    _, _, _, result = await flow.dispatch(task["task_id"])
    (candidate,) = result["results"]
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        frozen = await store.read_context(flow.cid, result["latest_run_id"])
        snapshot = frozen.update_context["confirmed_plan"]
        assert snapshot["scope_version"] == original["scope_version"]
        assert snapshot["plan_version"] == original["plan_version"]
        assert not snapshot["increment"]
    assert await read_http(client, path + "/plan-start") == original
    preview = await read_http(
        client, f"{path}/results/{candidate['id']}/adoption-preview"
    )
    assert "result_scope_not_current" not in preview["refusal_reasons"]
    assert not preview["can_adopt"] and preview["uncovered_alert_ids"]
