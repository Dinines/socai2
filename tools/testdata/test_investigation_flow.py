"""Explicit one-case integration check. No service startup or writes on pytest collection.

Run with python -IB tools/testdata/test_investigation_flow.py --config ... --output ...
Use an absent, private, ignored destination. The config supplies image references and
public policies. No production DSNs, credentials, model services or old cases are used.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import traceback
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import tomllib


def key():
    return {"operation_key": str(uuid4())}


def configure(cfg, out):
    from investigation_flow_site import DEPLOY, save

    for k in list(os.environ):
        if k.startswith(
            (
                "SOCAI",
                "AISOC",
                "KAFKA",
                "DATABASE",
                "REDIS",
                "PG",
                "OPENAI",
                "LLM",
                "LITELLM",
                "OTEL",
            )
        ):
            del os.environ[k]
    os.environ["OTEL_SDK_DISABLED"] = "true"
    profiles = cfg["analysis"]
    assert profiles.keys() == {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE",
        "SOCAI2_INVESTIGATION_POLICY",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE",
    }

    def source(name):
        assert Path(name).name == name and not (DEPLOY / name).is_symlink()
        return DEPLOY / name

    for name, path in profiles.items():
        os.environ[name] = str(source(path))
    setting = "SOCAI2_INVESTIGATION_POLICY"
    policy = Path(os.environ[setting]).read_text()
    expected = tomllib.loads(policy)
    for option, section, attr in (
        ("case_window", "model", "case_context_tokens"),
        ("case_calls", "case", "max_model_calls"),
    ):
        overlay = tomllib.loads(source(cfg[option]).read_text())
        value = overlay[section][attr]
        assert type(value) is int and overlay == {section: {attr: value}}
        expected[section][attr] = value
        header = "[" + section + "]\n"
        if option == "case_calls":
            policy, n = re.subn(
                r"(\[case\]\nmax_model_calls = )\d+",
                rf"\g<1>{value}",
                policy,
            )
            assert n == 1
        else:
            policy = policy.replace(header, header + f"{attr} = {value}\n", 1)
    assert tomllib.loads(policy) == expected
    (out / "policy.toml").write_text(policy)
    os.environ[setting] = str(out / "policy.toml")
    save(out / "settings.json", cfg)


async def read_back(flow, run_id, name, out):
    from fastapi.encoders import jsonable_encoder
    from investigation_flow_site import save

    read = flow.read
    args = flow.tenant, flow.cid
    run = await read.read_run(*args, run_id)
    assert run["result_count"] == 1 and run["input_member_count"] == 1
    (result_id,) = run["result_ids"]
    result = await read.read_result(*args, result_id)
    assert result["member_count"] == 1 and result["delivery"] is not None
    case = await read.read_case(*args)
    history = await read.read_assessment_history(*args)
    assert case["member_count"] == 1
    data = jsonable_encoder(
        {"run": run, "result": result, "case": case, "history": history}
    )
    save(out / (name + ".json"), data)
    print(
        "P07 READBACK",
        int(case["current_assessment"] is not None),
        run["result_count"],
        flush=True,
    )
    return data


async def pointer(flow):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case = await store.case(flow.cid, lock=False)
        return case["current_assessment_id"], case["scope_revision"]


async def linked_sources(flow, client, base, out):
    """Use exactly one accepted ASGI operation for each change to the case."""
    from investigation_flow_site import save

    before = await flow.task_ids(), flow.calls.copy(), await pointer(flow)
    assert len(before[0]) == 2
    actor = str(flow.actor.user_id)
    room = base + "/war-room"

    async def send(name, url, data, method="POST"):
        response = await client.request(method, url, json=data)
        save(
            out / (name + ".json"),
            {
                "status": response.status_code,
                "payload": data,
                "response": response.json(),
            },
        )
        if name == "investigate":
            assert response.status_code == 202
        return response.raise_for_status().json()

    actions = (await client.get(room + "/actions")).raise_for_status().json()
    assert actions["can_open"] and not actions["questions"]
    opened = await send(
        "question",
        room + "/questions",
        key() | {"proposition": "这次通信的状态与影响能否从现有记录确定？"},
    )
    qid = opened["question_id"]
    v1 = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    (question,) = v1.questions
    assert (
        question.version == 1
        and not question.current_answer
        and str(question.assignee_id) == actor
    )
    raw = json.loads((out / "wire.json").read_text())
    event = raw["raw_event"]["ocsf_event"]
    direct = await send(
        "reply",
        room + "/replies",
        key()
        | {
            "target": {"kind": "question", "question_id": qid, "version": 1},
            "body": f"记录时间为 {raw['event_time']}，仅据该时间点不能推断持续影响。",
        },
    )
    common = {
        "title": "核对原始通信方向、协议与目的端口",
        "assignee_id": actor,
        "expected_scope_revision": before[2][1],
    }
    task = (
        await send(
            "delegate",
            base + "/tasks",
            key()
            | common
            | {"origin_question_id": qid, "expected_question_version": 1},
        )
    )["task"]
    assert task["current"]["revision"] == 1 and task["origin_question_id"] == qid
    dest = event["dst_endpoint"]
    detail = f"原始记录由 {event['src_endpoint']['ip']} 指向 {dest['ip']}，采用 {event['connection_info']['protocol_name']}，目的端口为 {dest['port']}。未核实应用行为。"
    updated = (
        await send(
            "feedback",
            base + "/tasks/" + task["id"],
            key()
            | common
            | {
                "expected_row_version": task["row_version"],
                "state": "completed",
                "result_text": detail,
                "result_scope": {
                    "kind": "selected_alerts",
                    "alert_ids": list(map(str, flow.members)),
                    "object_keys": [],
                    "window_start": None,
                    "window_end": None,
                    "limitations": [],
                },
            },
            "PUT",
        )
    )["task"]
    assert (
        updated["current"]["revision"] == 2 and updated["origin_question_version"] == 1
    )
    assert (
        await client.get(base + "/tasks/" + task["id"])
    ).raise_for_status().json() == updated
    listing = (await client.get(room + "/replies")).raise_for_status().json()
    assert listing["total"] == 1 and listing["items"] == [direct | {"is_current": True}]
    assert (await flow.task_ids(), flow.calls, await pointer(flow)) == before
    investigation = await send(
        "investigate",
        room + "/questions/" + qid + "/investigate",
        key() | {"expected_version": 1},
    )
    task_id = UUID(investigation["task_id"])
    assert (await flow.task_ids()) == before[0] | {task_id: "case"}
    print("P07 FOLLOW_ACCEPTED", 1, 1, 2, flush=True)
    return v1, direct, updated, task_id


def with_statements(gateway, reply, task):
    """Only the generator is replaced. The native packet, validators and review run unchanged."""
    original = gateway.complete

    async def generate(self, wire, timeout):
        response = await original(self, wire, timeout)
        schema = wire.get("response_format", {}).get("json_schema", {})
        if schema.get("name") == "investigation_answers":
            (question,) = json.loads(wire["messages"][1]["content"])["questions"]
            (direct,) = question["human_statements"]
            (feedback,) = question["task_feedback"]
            assert (
                direct["body"] == reply["body"]
                and feedback["body"] == task["current"]["result_text"]
            )
            assert direct["ref"] != feedback["ref"]
            message = response["choices"][0]["message"]
            result = json.loads(message["content"])
            (answer,) = result["answers"]
            answer["reply_checks"] = {
                direct["ref"]: {
                    "decision": "partial",
                    "reason": direct["body"],
                    "impact": "仅解释该时点，不能推断持续时长。",
                }
            }
            answer["feedback_checks"] = {
                feedback["ref"]: {
                    "decision": "pending",
                    "reason": feedback["body"],
                    "impact": "连接方向已列出，影响仍需应用层依据。",
                }
            }
            message["content"] = json.dumps(result)
        return response

    return patch.object(gateway, "complete", generate)


async def verify_candidate(flow, rid, tid, reply, task, out):
    from app.socai2.investigation_context_contracts import SOURCE_MAP_PROTOCOL
    from app.socai2.investigation_memory_run import read_memory_result
    from fastapi.encoders import jsonable_encoder
    from investigation_flow_site import save

    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, tid, rid
    )
    assert saved.candidate_source and len(saved.calls) == 1
    estimate = saved.decision.final_preflight
    assert estimate.mode == "single" and estimate.calls == 1
    assert estimate.reserved_tokens == sum(estimate.charges)
    assert estimate.source_binding and estimate.reason is None
    assert saved.decision.final_reservation["model_calls"] >= estimate.calls
    qid = UUID(reply["target"]["question_id"])
    preview = await flow.read.read_investigation_candidate(
        flow.tenant, flow.cid, saved.candidate_source, qid
    )
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        _, c1 = await store.read_context_record(flow.cid, rid)
        assert list(c1.update_context["question_task_origins"]) == [task["id"]]
        _, packet, record = await read_memory_result(
            store, flow.cid, saved.context.artifact_id
        )
        assert packet.answer_protocol == SOURCE_MAP_PROTOCOL
        (answer,) = json.loads(record.response["content"])["answers"]
        bindings = packet.sources[answer["question"]]
        (direct,) = bindings["human_replies"]
        assert (
            c1.update_context["human_replies"][direct["position"] - 1]["reply"] == reply
        )
        (linked,) = bindings["task_feedback"]
        assert (
            linked["task_id"] == task["id"]
            and linked["revision_id"] == task["current_revision_id"]
        )
        assert linked["revision"] == 2 and linked["materials"].keys() == set(
            map(str, flow.members)
        )
        for key, binding in (("reply_checks", direct), ("feedback_checks", linked)):
            checks = getattr(saved.questions[0], key)
            assert checks == getattr(preview, key)
            (checked,) = checks
            assert checked.model_dump(mode="json") == {
                "ref": binding["ref"],
                **answer[key][binding["ref"]],
            }
        assert (
            str(preview.feedback_sources[linked["ref"]].task_revision_id)
            == task["current_revision_id"]
        )
        assert str(preview.reply_sources[direct["ref"]].reply_id) == reply["reply_id"]
        save(
            out / "review.json",
            jsonable_encoder(
                {
                    "request": record.request,
                    "response": record.response,
                    "preview": preview,
                    "review": saved,
                }
            ),
        )
    return preview


async def follow(flow, client, out):
    from investigation_flow_site import save
    from test_socai2_activity_flow_pg import Gateway

    base = f"/api/v1/socai2/cases/{flow.cid}"
    v1, reply, task, tid = await linked_sources(flow, client, base, out)
    with with_statements(Gateway, reply, task):
        rid = await flow.execute(tid)
    await read_back(flow, rid, "second", out)
    preview = await verify_candidate(flow, rid, tid, reply, task, out)
    # The first check binds an existing manual direction to the real frozen
    # scope. Its version does not change until confirmation.
    read = flow.read.read_investigation_memory
    args = flow.tenant, flow.cid
    bound = await read(*args)
    (registered,) = v1.questions
    (checked,) = bound.questions
    fields = {"scope", "run_id", "context_artifact_id", "source_path", "question_key"}
    assert registered.origin.run_id is registered.origin.scope is None
    assert checked.origin.run_id == rid and checked.origin.scope is not None
    assert checked.origin.context_artifact_id is not None and checked.origin.source_path
    assert bound.sequence == v1.sequence and checked.version == registered.version == 1
    exclude = {"origin": fields}
    assert registered.model_dump(exclude=exclude) == checked.model_dump(exclude=exclude)
    before = await flow.task_ids(), flow.calls.copy(), await pointer(flow)
    room = base + "/war-room"
    (action,) = (
        (await client.get(room + "/actions")).raise_for_status().json()["questions"]
    )
    (option,) = action["candidates"]
    assert (
        option["run_id"] == str(rid) and action["investigation"]["state"] == "checked"
    )
    receipt = (
        (
            await client.post(
                room + "/questions/" + action["question_id"] + "/confirm",
                json=key()
                | {
                    "option_id": option["option_id"],
                    "expected_version": 1,
                    "reason": "仅确认现有范围仍待核实，保留下一步。",
                    "checks": [],
                },
            )
        )
        .raise_for_status()
        .json()
    )
    result = (await client.get(room)).raise_for_status().json()
    (current,) = result["questions"]
    assert (
        current["current"]["version"] == 2
        and current["current"]["answer"] == option["answer"]
    )
    old = (
        (await client.get(room, params={"sequence": v1.sequence}))
        .raise_for_status()
        .json()
    )
    assert old["questions"][0]["current"]["version"] == 1
    history = await read(*args, sequence=v1.sequence)
    assert history.model_dump() == bound.model_dump()
    (fresh,) = (await read(*args)).questions
    assert fresh.current_answer.sequence == receipt["sequence"]
    assert (
        fresh.current_answer.confirmation.result_artifact_id
        == preview.result_artifact_id
    )
    assert before == (await flow.task_ids(), flow.calls, await pointer(flow))
    save(
        out / "memory.json",
        {
            "registered": v1.model_dump(mode="json"),
            "bound": bound.model_dump(mode="json"),
            "history": history.model_dump(mode="json"),
            "confirmed": fresh.model_dump(mode="json"),
        },
    )
    save(
        out / "confirm.json",
        {"option": option, "receipt": receipt, "current": result, "previous": old},
    )
    print("P07 CONFIRMED", 1, 2, flush=True)
    return tid, rid


async def freeze(flow, out):
    """Only the fresh tenant. Export the 4177 inputs under one read-only PG snapshot."""
    from app.models import socai2 as m
    from fastapi.encoders import jsonable_encoder
    from investigation_flow_site import save
    from sqlalchemy import select, text

    names = (
        "Alerts AlertMaterials AlertObjects AlertAssessments Incidents IncidentAlerts "
        "IncidentDiagnoses Cases CaseAlerts CaseIncidents CaseAssessments CaseAssessmentSources "
        "CaseAssessmentMembers Runs RunMembers RunSteps Artifacts Results ResultMembers AnalysisTasks "
        "AnalysisAttempts Messages Tasks AlertSourceRefs TaskRevisions Conversations Activities "
        "ActivityTargets Comments ResponseLinks"
    )
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        meta = (
            (
                await store.db.execute(
                    text(
                        "select transaction_timestamp() as at, "
                        "current_setting('transaction_isolation') as isolation, "
                        "current_setting('transaction_read_only') as readonly"
                    )
                )
            )
            .mappings()
            .one()
        )
        assert meta["isolation"] == "repeatable read" and meta["readonly"] == "on"
        tables = {}
        for name in names.split():
            table = getattr(m, name).__table__
            rows = (
                await store.db.execute(select(table).where(*store.where(table)))
            ).mappings()
            tables[name] = [dict(row) for row in rows]
    save(
        out / "in_scope.json", jsonable_encoder({"meta": dict(meta), "tables": tables})
    )
    print(
        "P07 SNAPSHOT",
        len(tables),
        len(tables["Runs"]),
        len(tables["Artifacts"]),
        flush=True,
    )
    return tables


async def exercise(flow, client, out):
    from investigation_flow_site import save
    from sqlalchemy import text

    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        query = await store.db.execute(
            text(
                "SELECT a.id, a.latest_material_id, l.incident_id FROM socai2.alerts a "
                "JOIN socai2.incident_alerts l ON (l.tenant_id,l.alert_id)=(a.tenant_id,a.id) "
                "WHERE a.tenant_id=:tenant"
            ),
            {"tenant": flow.tenant},
        )
        aid, mid, flow.iid = query.one()
        assert str(aid) == json.loads((out / "fusion.json").read_text())["canonical"]
        flow.members = {aid: mid}
        items = (
            (
                await store.db.execute(
                    text(
                        "SELECT id,subject_type,subject_id,state,source FROM "
                        "socai2.analysis_tasks WHERE tenant_id=:tenant"
                    ),
                    {"tenant": flow.tenant},
                )
            )
            .mappings()
            .all()
        )
        assert len(items) == 2 and all(
            i["state"] == "accepted" and i["source"] == "ingress" for i in items
        )
        assert {i["subject_type"]: i["subject_id"] for i in items} == {
            "alert": aid,
            "incident": flow.iid,
        }
    save(out / "accepted.json", [dict(i) for i in items])
    keys = {x["subject_type"]: x["id"] for x in items}
    await flow.execute(keys["alert"])
    flow.first_incident = await flow.execute(keys["incident"])
    print("P07 UPSTREAM", 1, 1, flush=True)
    response = await client.post(
        "/api/v1/socai2/cases",
        json=key() | {"title": "通信状态核查", "incident_ids": [str(flow.iid)]},
    )
    receipt = response.raise_for_status().json()
    save(out / "allocation.json", receipt)
    (allocation,) = receipt["allocations"]
    assert response.status_code == 201 and allocation["added_alert_ids"] == [str(aid)]
    assert allocation["initial_task"]["status"] == "accepted"
    assert allocation["initial_task"]["status_url"].startswith(
        allocation["case_url"] + "/"
    )
    flow.cid = UUID(receipt["primary_case_id"])
    initial = UUID(allocation["initial_task"]["task_id"])
    flow.initial_run = await flow.execute(initial)
    catalog = await flow.read.read_investigation_catalog(
        flow.tenant, flow.cid, flow.initial_run
    )
    assert (
        set(catalog.scope.alert_ids) == {aid}
        and catalog.incidents[0].source_run_id == flow.first_incident
    )
    assert not (
        await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    ).questions
    first = await read_back(flow, flow.initial_run, "first", out)
    tid, rid = await follow(flow, client, out)
    final = await read_back(flow, flow.initial_run, "first-revisited", out)
    assert first["run"]["result_ids"] == final["run"]["result_ids"]
    assert first["result"]["delivery"] == final["result"]["delivery"]
    save(
        out / "case.json",
        {
            "case_id": flow.cid,
            "tenant_id": flow.tenant,
            "first_task_id": initial,
            "first_run_id": flow.initial_run,
            "final_task_id": tid,
            "final_run_id": rid,
            "incident_id": flow.iid,
            "model_substitute_calls": flow.calls,
        },
    )


async def run_case(site, out):
    from investigation_flow_site import ROOT, save
    from investigation_flow_transport import imports, restrict

    sys.path[:0] = [
        str(ROOT / name)
        for name in ("services/api", "services/api/tests", "services", ".")
    ]
    from app.socai2.human_task_service import HumanTaskService
    from app.socai2.investigation_assignees import assignees
    from httpx import ASGITransport, AsyncClient
    from investigation_http.adapters.analysis_submissions import (
        AnalysisSubmissionBackend,
    )
    from investigation_http.adapters.analysis_tasks import AnalysisTaskBackend
    from investigation_http.adapters.identity import BusinessContext
    from investigation_http.adapters.services import CaseBackend
    from investigation_http.dependencies import (
        analysis_submission_service,
        analysis_task_service,
        case_service,
        task_service,
    )
    from investigation_http.main import app
    from sqlalchemy import URL, insert
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from test_socai2_activity_flow_pg import (
        Actor,
        Flow,
        Gateway,
        Tenant,
        User,
        active_policy,
    )

    tenant, user = uuid4(), uuid4()
    site["tenant"] = str(tenant)
    restrict(site)
    actor = Actor(user_id=user, name=user.hex[:12])
    binding = out / "assignee.json"
    save(binding, {"tenant_id": tenant, "user_id": user})
    os.environ["SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE"] = str(binding)
    active_policy.cache_clear()
    model = active_policy().model
    url = URL.create("postgresql+asyncpg", **site["pg"])
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    try:
        async with writer.begin() as db:
            await db.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            await db.execute(
                insert(User.__table__).values(
                    id=user,
                    tenant_id=tenant,
                    username=actor.name,
                    email=f"{user.hex}@example.invalid",
                    hashed_password=uuid4().hex,
                    is_active=True,
                )
            )
        flow = Flow(writer, reader, tenant, actor, "exception")
        async with flow.read.transaction(tenant, readonly=True) as store:
            assert [person.user_id for person in await assignees(store, user)] == [user]
        write = async_sessionmaker(writer, expire_on_commit=False)
        cases = CaseBackend(write)
        tasks = HumanTaskService(write)
        submission = AnalysisSubmissionBackend(write)
        read = AnalysisTaskBackend(async_sessionmaker(reader, expire_on_commit=False))
        app.state.business_context = BusinessContext(tenant, user, actor.name)
        app.dependency_overrides.update(
            {
                task_service: lambda: tasks,
                case_service: lambda: cases,
                analysis_submission_service: lambda: submission,
                analysis_task_service: lambda: read,
            }
        )
        # Fusion has its own 'app'. Use a clean interpreter and a private stdin pipe.
        runner = (
            "import sys,json,asyncio;sys.path.insert(0,sys.argv[1]);"
            "from investigation_flow_transport import ingress;"
            "asyncio.run(ingress(json.load(sys.stdin)))"
        )
        with (out / "fusion.log").open("xb") as log:
            await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "-IB", "-c", runner, str(ROOT / "tools/testdata")],
                input=json.dumps(site).encode(),
                stdout=log,
                stderr=log,
                check=True,
                timeout=120,
            )
        print("P07 FUSION", 1, flush=True)
        measure = Gateway.measure

        async def scoped_meter(self, wire, stage):
            value = await measure(self, wire, stage)
            capacity = model.context_for(stage)
            return value | {
                "context_tokens": capacity,
                "context_fits": value["reserved_total_tokens"] <= capacity,
            }

        async def trace(response):
            await response.aread()
            with (out / "http.jsonl").open("a") as stream:
                print(
                    json.dumps(
                        {
                            "method": response.request.method,
                            "url": str(response.request.url),
                            "status": response.status_code,
                            "body": response.json(),
                        }
                    ),
                    file=stream,
                )

        try:
            with patch.object(Gateway, "measure", scoped_meter):
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://isolated.local",
                    event_hooks={"response": [trace]},
                ) as client:
                    await exercise(flow, client, out)
        finally:
            imports(out, "api")
            tables = await freeze(flow, out)
        assert (
            len(tables["Runs"])
            == len(tables["AnalysisTasks"])
            == len(tables["AnalysisAttempts"])
            == 4
        )
        assert all(row["state"] == "completed" for row in tables["Runs"])
        assert len(tables["Tasks"]) == 1 and len(tables["TaskRevisions"]) == 2
        assert (
            len([row for row in tables["Artifacts"] if row["kind"] == "report_json"])
            >= 2
        )
    finally:
        app.dependency_overrides.clear()
        await writer.dispose()
        await reader.dispose()


def main():
    if not sys.flags.isolated or not __debug__:
        raise SystemExit("Run this script with python -IB and assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    cfg = json.loads(args.config.read_text())
    os.umask(0o077)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from investigation_flow_site import local_site

    configure(cfg, out)
    with local_site(out, cfg) as site:
        print("P07 READY", 3, 2, 15, flush=True)
        asyncio.run(run_case(site, out))
    print("P07 COMPLETED", 1, 1, 2, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - redact all CLI errors, including database exceptions
        print("Failure", type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print("At", Path(frame.filename).name, frame.lineno, file=sys.stderr)
        raise SystemExit(1) from None
