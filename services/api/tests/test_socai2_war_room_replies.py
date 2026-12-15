"""Independent native HTTP with actual activity writes to an isolated SQLite store."""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2.baseline_store import ACT, TGT, BaselineStore, C, F, digest, encoded
from app.socai2.case_service import USERS, CaseService
from app.socai2.investigation_memory import prepare_inflow
from app.socai2.investigation_memory_contracts import AssignQuestion
from app.socai2.investigation_memory_store import SCHEMA
from app.socai2.investigation_replies import ASSESSMENTS
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import case_service
from investigation_http.main import app
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_investigation_inflow import batch, member
from test_socai2_investigation_inflow import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_inflow import profile as profile  # noqa: PLC0414
from test_socai2_investigation_inflow import run as run  # noqa: PLC0414
from test_socai2_investigation_memory import answer

ROOM = "/api/v1/socai2/cases/{case_id}/war-room"


def test_reply_contract_is_separate_from_candidate_review():
    path = ROOM + "/replies"
    contract = json.loads(
        (
            Path(__file__).parents[3]
            / "docs/integration/case-war-room-replies.openapi.json"
        ).read_bytes()
    )
    api = app.openapi()
    assert contract["paths"] == {path: api["paths"][path]}
    methods = contract["paths"][path]
    assert set(methods) == {"get", "post"}
    assert {p["name"] for p in methods["get"]["parameters"]} == {
        "case_id",
        "limit",
        "offset",
    }
    assert {p["name"] for p in methods["post"]["parameters"]} == {"case_id"}
    for name, model in contract["components"]["schemas"].items():
        assert model == api["components"]["schemas"][name]
    assert set(api["components"]["schemas"]["ReplyBody"]["properties"]) == {
        "operation_key",
        "target",
        "body",
    }


@pytest.fixture
async def site(run, monkeypatch):
    # Only the relations used by the native read and the statement append exist.
    # This exercises the actual INSERTs, receipt lookup, join and page ordering,
    # without a model, candidate source, external tool or persistent service.
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    tenant, cid, other, assessment = uuid4(), run.state.case_id, uuid4(), uuid4()
    writer = BusinessContext(tenant, run.actor_id, uuid4().hex)
    reader = BusinessContext(tenant, uuid4(), uuid4().hex)
    async with engine.begin() as db:
        raw = await db.get_raw_connection()
        # Tied timestamps exercise the stable second ordering key across pages.
        instant = datetime.now(UTC).isoformat()
        await raw.driver_connection.create_function(
            "clock_timestamp", 0, lambda: instant
        )
        for schema in ("socai2", "public"):
            await db.exec_driver_sql(f"ATTACH ':memory:' AS {schema}")
        for table in (ACT, TGT, C, ASSESSMENTS, USERS, F):
            columns = ", ".join(
                f'"{col.name}" '
                + ("INTEGER" if col.name in {"revision", "size_bytes"} else "TEXT")
                for col in table.c
            )
            await db.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
        for actor in (writer, reader):
            await db.execute(insert(USERS).values(id=actor.user_id, tenant_id=tenant))
        for identity in (cid, other):
            await db.execute(
                insert(C).values(
                    tenant_id=tenant,
                    id=identity,
                    handling_status="open",
                    current_assessment_id=assessment if identity == cid else None,
                )
            )

    async def adopt(identity, revision, origin="model"):
        async with engine.begin() as db:
            await db.execute(
                insert(ASSESSMENTS).values(
                    tenant_id=tenant,
                    case_id=cid,
                    id=identity,
                    revision=revision,
                    conclusion=uuid4().hex,
                    origin=origin,
                    validity="system_only" if origin == "system" else "accepted",
                )
            )
            await db.execute(
                update(C).where(C.c.id == cid).values(current_assessment_id=identity)
            )

    async def append(change):
        body = change.model_dump(mode="json")
        async with engine.begin() as db:
            await db.exec_driver_sql(
                "INSERT INTO socai2.artifacts (id,tenant_id,case_id,kind,schema_version,"
                "material_state,sha256,size_bytes,created_by,captured_at,content_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uuid4().hex,
                    tenant.hex,
                    cid.hex,
                    "source_snapshot",
                    SCHEMA,
                    "complete",
                    digest(body),
                    len(encoded(body)),
                    change.payload.actor_id.hex,
                    change.payload.recorded_at.isoformat(),
                    json.dumps(body),
                ),
            )

    async def snapshot():
        async with engine.begin() as db:
            return [
                (await db.execute(select(table))).all() for table in (C, ASSESSMENTS, F)
            ]

    async def close():
        async with engine.begin() as db:
            await db.execute(
                update(C).where(C.c.id == cid).values(handling_status="resolved")
            )

    await adopt(assessment, 1)
    await append(await run.submit(run.question()))
    question_id = run.state.questions[0].question_id

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        async with engine.begin() as db:
            yield BaselineStore(db, tenant_id)

    service = CaseService(None)
    monkeypatch.setattr(service, "transaction", transaction)
    monkeypatch.setitem(app.dependency_overrides, case_service, lambda: service)
    monkeypatch.setattr(app.state, "business_context", writer, raising=False)
    room = ROOM.format(case_id=cid)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://isolated.local"
        ) as client:
            yield SimpleNamespace(
                room=room,
                path=room + "/replies",
                client=client,
                writer=writer,
                reader=reader,
                other=ROOM.format(case_id=other) + "/replies",
                append=append,
                adopt=adopt,
                close=close,
                snapshot=snapshot,
                run=run,
                assessment={"kind": "assessment", "assessment_id": str(assessment)},
                question={
                    "kind": "question",
                    "question_id": str(question_id),
                    "version": 1,
                },
            )
    finally:
        await engine.dispose()


def submission(target):
    return {
        "operation_key": str(uuid4()),
        "target": target,
        "body": "  " + uuid4().hex + "\n" + uuid4().hex + "  ",
    }


async def test_assessment_and_unanswered_question_are_independent_and_visible_to_others(
    site,
):
    client, path = site.client, site.path
    start = (await client.get(site.room)).json()
    assert start["questions"][0]["current"]["status"] == "unanswered"
    before = await site.snapshot()
    saved = []
    for target in (site.assessment, site.question):
        body = submission(target)
        first = await client.post(path, json=body)
        assert first.status_code == 200
        result = first.json()
        assert result["body"] == body["body"]
        assert result["author_id"] == str(site.writer.user_id)
        assert result["author_name_snapshot"] == site.writer.email
        assert datetime.fromisoformat(result["created_at"]).tzinfo is not None
        assert result["target"] == (
            {**target, "revision": 1} if target is site.assessment else target
        )
        assert (await client.post(path, json=body)).json() == result
        changed = await client.post(path, json={**body, "body": uuid4().hex})
        assert (
            changed.status_code == 409
            and changed.json()["detail"]["code"] == "operation_key_conflict"
        )
        saved.append(result)
    assert saved[0]["reply_id"] != saved[1]["reply_id"]
    changed_target = await client.post(path, json={**body, "target": site.assessment})
    assert changed_target.status_code == 409
    assert await site.snapshot() == before
    assert (await client.get(site.room)).json() == start
    app.state.business_context = site.reader
    assert (await client.post(path, json=body)).status_code == 409
    first = (await client.get(path, params={"limit": 1})).json()
    assert first["total"] == 2 and first["next_offset"] == 1
    assert first["actor_id"] == str(site.reader.user_id)
    last = (
        await client.get(path, params={"limit": 1, "offset": first["next_offset"]})
    ).json()
    assert last["next_offset"] is None
    assert first["items"] + last["items"] == [
        {**reply, "is_current": True}
        for reply in sorted(saved, key=lambda r: (r["created_at"], r["reply_id"]))
    ]
    assert (await client.get(site.other)).json()["items"] == []


async def test_version_changes_keep_prior_replies_and_do_not_require_a_candidate(site):
    client, path, run = site.client, site.path, site.run
    initial = [submission(target) for target in (site.assessment, site.question)]
    originals = [(await client.post(path, json=body)).json() for body in initial]
    q = run.state.questions[0]
    await site.append(
        await run.submit(
            AssignQuestion(
                operation_key=uuid4(),
                question_id=q.question_id,
                expected_assignment_version=0,
                assignee_id=site.reader.user_id,
            )
        )
    )
    await site.append(await run.submit(run.question(1)))
    assert (await client.post(path, json=submission(site.question))).status_code == 200
    await site.append(await run.submit(answer(q, support=[run.field()])))
    await site.append(prepare_inflow(run.state, batch(run, member())))
    await site.adopt(uuid4(), 2)
    room = (await client.get(site.room)).json()
    current = next(
        row["current"]
        for row in room["questions"]
        if row["question_id"] == site.question["question_id"]
    )
    assert current["status"] == "needs_review"
    assert current["assignee_id"] == str(site.reader.user_id)
    old = (await client.get(path)).json()
    assert old["total"] == 3 and all(not row["is_current"] for row in old["items"])
    for body, reply in zip(initial, originals, strict=True):
        assert (await client.post(path, json=body)).json() == reply
        conflict = await client.post(path, json={**body, "operation_key": str(uuid4())})
        assert conflict.status_code == 409
    before = await site.snapshot()
    statement = submission({**site.question, "version": current["version"]})
    result = await client.post(path, json=statement)
    assert result.status_code == 200
    history = (await client.get(path)).json()
    assert [row["reply_id"] for row in history["items"] if row["is_current"]] == [
        result.json()["reply_id"]
    ]
    assert (await client.get(site.room)).json() == room
    assert await site.snapshot() == before
    await site.close()
    assert (await client.get(path)).json()["read_only_reason"] == "case_closed"
    assert (await client.post(path, json=statement)).json() == result.json()
    assert (
        await client.post(path, json=submission(statement["target"]))
    ).status_code == 409


async def test_reject_forged_targets_actor_and_blank_before_any_save(site):
    client, path = site.client, site.path
    body = submission(site.question)
    for wrong in (site.question, site.assessment):
        assert (await client.post(site.other, json=submission(wrong))).status_code in {
            404,
            409,
        }
    for bad in (
        {**body, "body": " \n "},
        {**body, "body": ""},
        {**body, "body": "x" * 20001},
        {**body, "author_id": str(site.reader.user_id)},
        {**body, "target": {**site.question, **site.assessment}},
        {**body, "target": {**site.question, "version": True}},
        {**body, "target": {**site.assessment, "revision": 1}},
    ):
        assert (await client.post(path, json=bad)).status_code == 422
    assert (
        await client.post(
            path, json=submission({**site.question, "question_id": str(uuid4())})
        )
    ).status_code == 404
    system = uuid4()
    await site.adopt(system, 2, "system")
    assert (
        await client.post(
            path, json=submission({"kind": "assessment", "assessment_id": str(system)})
        )
    ).status_code == 409
    for query in (
        "limit=0",
        "offset=-1",
        "limit=10&limit=20",
        "question_id=" + str(uuid4()),
    ):
        assert (await client.get(path + "?" + query)).status_code == 422
    assert (await client.get(path)).json()["total"] == 0
