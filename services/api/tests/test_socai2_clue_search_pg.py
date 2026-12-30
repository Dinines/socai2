"""Step 20. Exercise the public GET handlers against isolated PostgreSQL tenants."""

import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4, uuid5

import pytest
from app.models import socai2 as m
from app.socai2.baseline_store import StoreError
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from sqlalchemy import event, insert, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, isolated_activity_pg
from test_socai2_membership_reviews_pg import ReviewFlow

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated PostgreSQL required"),
]
START = datetime.now(timezone.utc).replace(microsecond=0)
END = START + timedelta(hours=1)
WINDOW = {"time_from": START.isoformat(), "time_to": END.isoformat()}
SOURCE = "lyc-clue"
PATH = "/opt/test/report"
FIRST = "$.ocsf_json.file.path"
SECOND = "$.ocsf_json.process.file.path"


async def add(
    f,
    *,
    at=START,
    device="a",
    path=PATH,
    namespace=SOURCE,
    duplicate=False,
    algorithm="sha256",
    indexed=True,
    revise=None,
    incident=None,
):
    aid, mid = revise or uuid4(), uuid4()
    file = {
        "path": path,
        "name": path.split("/")[-1],
        "hashes": [{"algorithm": algorithm, "value": "a" * 64}],
    }
    root = {"file": file, "device": {"uid": device}}
    if duplicate:
        root["process"] = {"file": file}
    async with f.cases.transaction(f.tenant) as s:
        db = s.db
        if not revise:
            await db.execute(
                insert(m.Alerts).values(
                    tenant_id=f.tenant,
                    id=aid,
                    source_namespace=namespace,
                    source_identity_key=str(aid),
                    connector_type=SOURCE,
                    latest_material_id=mid,
                    title=str(aid),
                    severity="high",
                    event_time=at,
                    event_time_source="source" if at else "unknown",
                )
            )
        await db.execute(
            insert(m.AlertMaterials).values(
                tenant_id=f.tenant,
                id=mid,
                alert_id=aid,
                revision=2 if revise else 1,
                ocsf_json=root,
                detection={},
                source_scope={},
                retention={},
                material_state="complete",
            )
        )
        if revise:
            await db.execute(
                update(m.Alerts)
                .where(m.Alerts.tenant_id == f.tenant, m.Alerts.id == aid)
                .values(latest_material_id=mid)
            )
        if incident:
            await db.execute(
                insert(m.Incidents).values(
                    tenant_id=f.tenant,
                    id=incident,
                    source_namespace=SOURCE,
                    source_incident_id=str(incident),
                    title=str(incident),
                )
            )
            await db.execute(
                insert(m.IncidentAlerts).values(
                    id=uuid4(),
                    tenant_id=f.tenant,
                    incident_id=incident,
                    alert_id=aid,
                    membership_source="legacy",
                    correlation_basis={},
                    basis_version="legacy",
                    source_operation_id=uuid4(),
                )
            )
        if indexed:
            keys = {"t": f.tenant, "a": aid, "m": mid}
            await db.execute(
                text("""INSERT INTO socai2.clue_index_coverage
                (tenant_id,alert_id,material_id,extractor_version) VALUES (:t,:a,:m,'socai2.clue.v1')"""),
                keys,
            )
            entries = [
                (FIRST, "file", "path", path),
                ("$.ocsf_json.file.name", "file", "name", file["name"]),
                ("$.ocsf_json.file.hashes[0].value", "hash", "digest", "a" * 64),
            ]
            if duplicate:
                entries.append((SECOND, "file", "path", path))
            for loc, kind, field, value in entries:
                attrs = {
                    "value_kind": field,
                    "device": device,
                    "device_path": "$.ocsf_json.device.uid",
                    "original_path": loc,
                    "container_path": loc.rsplit(".", 1)[0],
                    "clue_version": "socai2.clue.v1",
                }
                if kind == "hash":
                    attrs.update(
                        algorithm=algorithm,
                        algorithm_path=loc.rsplit(".", 1)[0] + ".algorithm",
                    )
                await db.execute(
                    text("""INSERT INTO socai2.clue_index
                    (id,tenant_id,alert_id,material_id,object_type,object_role,object_key,namespace,
                     raw_value,normalized_value,source_type,source_path,attributes)
                    VALUES (:id,:t,:a,:m,:kind,:role,:key,:ns,:v,:v,:src,:loc,CAST(:attrs AS jsonb))"""),
                    dict(
                        **keys,
                        id=uuid4(),
                        kind=kind,
                        role="ioc" if kind == "hash" else "entity",
                        key=str(uuid5(mid, loc)),
                        ns=namespace,
                        v=value,
                        src=SOURCE,
                        loc=loc,
                        attrs=json.dumps(attrs),
                    ),
                )
    return aid, mid


async def snapshot(f):
    # Row identities and PostgreSQL versions detect both new work and in-place changes.
    state = {}
    async with f.cases.transaction(f.tenant, readonly=True) as s:
        for table in (
            "alerts",
            "alert_materials",
            "incident_alerts",
            "case_alerts",
            "case_incidents",
            "analysis_tasks",
            "analysis_attempts",
            "runs",
            "run_steps",
            "activities",
            "clue_index",
        ):
            state[table] = (
                await s.db.execute(
                    text(
                        f"SELECT id,xmin::text FROM socai2.{table} WHERE tenant_id=:t ORDER BY id"
                    ),
                    {"t": f.tenant},
                )
            ).all()
    return state


@asynccontextmanager
async def setup(monkeypatch, **options):
    from app.socai2.clue_search import ClueSearchService
    from investigation_http.dependencies import clue_service
    from investigation_http.external_routes.clues import router

    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        f = ReviewFlow(
            async_sessionmaker(writer, expire_on_commit=False), tenant, actor
        )
        f.moving, f.mid = await add(f, incident=f.old, **options)
        f.cid = await f.create(incident_ids=[f.old])
        f.subjects = {"alerts": f.moving, "incidents": f.old, "cases": f.cid}
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.state.business_context = BusinessContext(tenant, actor.user_id, actor.name)
        f.search = ClueSearchService(async_sessionmaker(reader, expire_on_commit=False))

        @event.listens_for(reader.sync_engine, "before_cursor_execute")
        def check_readonly(conn, cursor, statement, parameters, context, executemany):
            if "socai2." in statement:
                cursor.execute("SHOW transaction_read_only")
                assert cursor.fetchone()[0] == "on"

        app.dependency_overrides[clue_service] = lambda: f.search
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:

            async def get(kind="alerts", *, subject=None, expected=200, **params):
                response = await client.get(
                    f"/api/v1/socai2/{kind}/{subject or f.subjects[kind]}/clues",
                    params=params,
                )
                assert response.status_code == expected
                return response.json()

            f.get = get
            yield f


def seed(page, field="path"):
    return next(o["object_id"] for o in page["objects"] if o["value_kind"] == field)


async def test_three_scopes_share_one_seed_and_group_before_paging(monkeypatch):
    async with setup(monkeypatch) as f:
        first = await add(f, duplicate=True)
        other = await add(f, at=END - timedelta(seconds=1))
        await add(f, at=END)
        await add(f, at=START - timedelta(seconds=1))
        await add(f, device="b")
        await add(f, path="/other/report")
        await add(f, namespace="lyc-other")
        old, _ = await add(f)
        await add(f, revise=old, path="/new/report")
        async with isolated_activity_pg(monkeypatch) as (writer, _, tenant, actor):
            foreign, _ = await add(
                ReviewFlow(async_sessionmaker(writer), tenant, actor)
            )
        before = await snapshot(f)
        key = seed(await f.get())
        await f.get(subject=foreign, expected=404)
        await f.get(tenant_id=str(tenant), expected=422)
        await f.get(object_id=key, time_from=START.isoformat(), expected=422)
        await f.get(
            object_id=key,
            time_from=START.replace(tzinfo=None).isoformat(),
            time_to=END.isoformat(),
            expected=422,
        )
        for kind, subject in f.subjects.items():
            listing = await f.get(kind)
            assert listing["subject_id"] == str(subject) and seed(listing) == key
            assert listing["coverage"] == [
                {"alert_id": str(f.moving), "material_id": str(f.mid), "indexed": True}
            ]
            params = dict(**WINDOW, object_id=key, limit=1)
            first_page = await f.get(kind, **params)
            assert first_page["status"] == "matched" and first_page["total"] == 2
            assert first_page["seed"]["object_id"] == key
            last = await f.get(kind, **params, cursor=first_page["next_cursor"])
            assert last["next_cursor"] is None
            hits = first_page["hits"] + last["hits"]
            assert len(first_page["hits"]) == len(last["hits"]) == 1
            assert {
                (h["alert_id"], h["material_id"]): set(h["source_paths"]) for h in hits
            } == {
                tuple(map(str, first)): {FIRST, SECOND},
                tuple(map(str, other)): {FIRST},
            }
            assert all(h["reason"] for h in hits)
            empty = await f.get(
                kind,
                object_id=key,
                time_from=(END + timedelta(hours=1)).isoformat(),
                time_to=(END + timedelta(hours=2)).isoformat(),
            )
            assert empty["status"] == "empty" and empty["hits"] == []
        assert await snapshot(f) == before


async def test_algorithm_and_display_name_are_not_interchangeable(monkeypatch):
    async with setup(monkeypatch) as f:
        wanted, _ = await add(f, device="b")
        # Deliberate contradictory index metadata challenges the reader independently of ingestion.
        await add(f, algorithm="sha512")
        page = await f.get()
        hashes = await f.get(object_id=seed(page, "digest"), **WINDOW)
        assert [h["alert_id"] for h in hashes["hits"]] == [str(wanted)]
        weak = await f.get(object_id=seed(page, "name"), **WINDOW)
        assert weak["status"] == "identity_insufficient" and not weak["hits"]


async def test_old_seed_cursor_and_unrelated_case(monkeypatch):
    async with setup(monkeypatch) as f:
        outside, _ = await add(f)
        cid = await f.create(alert_ids=[outside])
        await add(f)
        key = seed(await f.get("cases"))
        params = dict(object_id=key, **WINDOW, limit=1)
        cursor = (await f.get("cases", **params))["next_cursor"]
        assert cursor
        await f.get("incidents", **params, cursor=cursor, expected=409)
        await f.get("cases", subject=cid, **params, expected=404)
        await f.get("cases", object_id=seed(await f.get(subject=outside)), expected=404)
        _, mid = await add(f, revise=f.moving)
        before = await snapshot(f)
        for kind in f.subjects:
            await f.get(kind, **params, expected=409)
            fresh = await f.get(kind)
            assert seed(fresh) != key and fresh["coverage"][0]["material_id"] == str(
                mid
            )
        await f.get("cases", **params, cursor=cursor, expected=409)
        await f.get(
            "cases", **{**params, "object_id": seed(fresh)}, cursor=cursor, expected=409
        )
        old = await f.pages.read(
            f.tenant, "alerts", f.moving, "material_content", material_id=f.mid
        )
        assert old["availability"] == "available"
        assert await snapshot(f) == before


async def test_gaps_empty_and_service_failure_keep_details_readable(monkeypatch):
    async with setup(monkeypatch, at=None) as f:
        key = seed(await f.get())
        for kind in f.subjects:
            assert (await f.get(kind, object_id=key))["status"] == "time_required"
            assert (await f.get(kind, object_id=key, **WINDOW))["status"] == "empty"
        missing, _ = await add(f, indexed=False)
        before = await snapshot(f)
        gap = await f.get(subject=missing)
        assert gap["status"] == "unindexed" and not gap["coverage"][0]["indexed"]

        async def unavailable(*args, **kwargs):
            raise StoreError("service_unavailable", 503)

        for kind, subject in f.subjects.items():
            partial = await f.get(kind, object_id=key, **WINDOW)
            assert partial["status"] == "unindexed" and partial["unindexed_count"] == 1
            with monkeypatch.context() as patch:
                patch.setattr(f.search, "read", unavailable)
                await f.get(kind, expected=503)
                if kind == "cases":
                    assert await f.cases.read_case(f.tenant, subject)
                else:
                    assert await f.pages.read(f.tenant, kind, subject, "view")
            assert await f.get(kind, object_id=key, **WINDOW) == partial
        assert await snapshot(f) == before
