"""Alert listing and CSV over the same saved, tenant-scoped material."""
import base64
import csv
import io
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.models.asset import Asset
from app.models.tenant import Tenant
from app.socai2.baseline_service import BaselineService
from app.socai2.baseline_store import digest
from app.socai2.list_export import ExportLimits, ListExportService
from app.socai2.list_query_contracts import AlertListQuery, ListCursor
from app.socai2.page_reader import PageReadService
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import (
    BusinessContext,
    configure_trusted_access,
)
from investigation_http.csv_export import DEFAULTS
from investigation_http.dependencies import export_service, page_service
from investigation_http.external_routes import exports, pages
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, isolated_activity_pg

pytestmark = pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
PATH = "/api/v1/socai2/alerts"


async def save_alert(store, source, category, when, objects, *, connector=True, status="new", previous=()):
    alert, material = uuid4(), uuid4()
    scope = {"tenant_id": store.tenant_id, "alert_id": alert}
    await store.db.execute(insert(m.Alerts.__table__).values(
        tenant_id=store.tenant_id, id=alert, title=alert.hex, source_identity_key=alert.hex,
        source_namespace="lyc-" + uuid4().hex if connector else source,
        connector_type=source if connector else None, category=category, handling_status=status,
        event_time=when, event_time_source="source" if when else "unknown", latest_material_id=material,
    ))
    history = [(material, objects)]
    if previous:
        history.insert(0, (uuid4(), previous))
    for revision, (mid, observations) in enumerate(history, 1):
        await store.db.execute(insert(m.AlertMaterials.__table__).values(
            **scope, id=mid, revision=revision, detection={}, source_scope={}, retention={},
            raw_json={"observations": [value for _, value in observations]}, material_state="complete",
        ))
        for i, (kind, value) in enumerate(observations):
            await store.db.execute(insert(m.AlertObjects.__table__).values(
                **scope, id=uuid4(), material_id=mid, object_type=kind, object_key=f"{kind}:{value}",
                object_role="entity", namespace=source, raw_value=value, normalized_value=value,
                source_path=f"observations[{i}]", attributes={},
            ))
    return str(alert)


def http_app(tenant, actor, sessions, *, read_sources=None):
    app = FastAPI()
    app.include_router(exports.router, prefix="/api/v1")
    app.include_router(pages.router, prefix="/api/v1")
    app.state.business_context = BusinessContext(tenant, actor.user_id, actor.name)
    configure_trusted_access(app)
    app.dependency_overrides[page_service] = lambda: PageReadService(sessions, read_sources=read_sources)
    app.dependency_overrides[export_service] = lambda: ListExportService(sessions, read_sources=read_sources)
    return app


async def listing(client, **params):
    response = await client.get(PATH, params=params)
    assert response.status_code == 200
    return response.json()


async def download(client, **params):
    response = await client.get(PATH + "/export", params=params)
    assert response.status_code == 200
    header, *rows = csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
    assert header == (params["columns"].split(",") if "columns" in params else list(DEFAULTS["alerts"]))
    assert len(rows) == int(response.headers["x-export-count"])
    return [dict(zip(header, row, strict=True)) for row in rows]


async def test_filtered_pages_selected_and_full_exports(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        source, category = "lyc-" + uuid4().hex, uuid4().hex
        host, name = uuid4().hex + ".internal", uuid4().hex
        ip = str(IPv4Address(0xC0000201 + uuid4().int % 200))
        foreign_name, other = uuid4().hex, uuid4()
        start = datetime.now(UTC).replace(microsecond=0)
        end = start + timedelta(hours=1)
        objects = (("host", host), ("ip", ip), ("host", host))
        write = BaselineService(async_sessionmaker(writer))
        async with write.transaction(tenant) as store:
            await store.db.execute(insert(Asset.__table__).values(
                tenant_id=tenant, name=name, fqdn=host, ip_addresses=[ip]))
            hits = [
                await save_alert(store, source, category, start, objects),
                await save_alert(store, source, category, start, objects[:1], connector=False),
                await save_alert(store, source, category, start, objects[1:2]),
            ]
            wrong_type = await save_alert(store, source, uuid4().hex, start, objects)
            await save_alert(store, "lyc-" + uuid4().hex, category, start, objects)
            await save_alert(store, source, category, end, objects)
            await save_alert(store, source, category, start, objects, status="unknown")
            await save_alert(store, source, category, start, (("user", host),), previous=objects)
            unknown = await save_alert(store, source, None, None, (), status="unknown", connector=False)
        async with write.transaction(other) as store:
            await store.db.execute(insert(Tenant.__table__).values(id=other, name=other.hex, slug=other.hex))
            await store.db.execute(insert(Asset.__table__).values(
                tenant_id=other, name=foreign_name, fqdn=host, ip_addresses=[ip]))
            foreign = await save_alert(store, source, category, start, objects)

        sessions = async_sessionmaker(reader, expire_on_commit=False)
        app = http_app(tenant, actor, sessions)
        filters = {"source": source, "event_type": category, "asset": name.upper(), "handling_status": "new",
                   "time_from": start.isoformat(), "time_to": end.isoformat(), "sort_by": "event_time", "sort_order": "asc"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await listing(client, limit=2, **filters)
            second = await listing(client, limit=2, cursor=first["next_cursor"], **filters)
            assert first["filtered_total"] == second["filtered_total"] == 3
            assert first["total"] == second["overall_stats"]["total"] == 9
            assert first["next_before_id"] is None and second["next_cursor"] is None
            ids = [row["facts"]["id"] for row in first["items"] + second["items"]]
            assert ids == sorted(hits)
            origin = next(row["facts"] for row in first["items"] + second["items"] if row["facts"]["id"] == hits[0])
            assert (await listing(client, source=origin["source_namespace"]))["filtered_total"] == 0
            for key in ("asset", "source", "event_type"):
                changed = dict(filters, cursor=first["next_cursor"])
                changed.pop(key)
                assert (await client.get(PATH, params=changed)).status_code == 422
            for alternate in (host.upper(), ip, " " + name + " "):
                page = await listing(client, **dict(filters, asset=alternate))
                assert [row["facts"]["id"] for row in page["items"]] == ids
            assert (await listing(client, asset=foreign_name))["filtered_total"] == 0
            detail = await client.get(f"{PATH}/{hits[0]}/records/assets")
            assert detail.status_code == 200 and {r["name"] for r in detail.json()["items"]} == {name}
            columns = "facts.category,facts.id,facts.event_time"
            exported = await download(client, columns=columns, **filters)
            assert [r["facts.id"] for r in exported] == ids
            selected = [ids[-1], ids[0], ids[-1], wrong_type, foreign]
            assert [r["facts.id"] for r in await download(client, ids=selected, **filters)] == [ids[0], ids[-1]]
            assert {r["facts.id"] for r in await download(client, ids=selected)} == {ids[0], ids[-1], wrong_type}
            assert await download(client, asset=foreign_name) == []

            legacy = await listing(client)
            cleared = await listing(client, source=" ", asset="", event_type=" ")
            assert legacy["items"] == cleared["items"] and cleared["filtered_total"] == 9
            missing = next(row["facts"] for row in cleared["items"] if row["facts"]["id"] == unknown)
            assert missing["handling_status"] == "unknown" and missing["event_time_source"] == "unknown"
            assert missing["category"] is missing["event_time"] is missing["connector_type"] is None
            exported = await download(client, handling_status="unknown")
            assert next(r for r in exported if r["facts.id"] == unknown)["facts.category"] == "\\N"
            old = await listing(client, limit=1)
            before = await listing(client, before_id=old["next_before_id"])
            assert old["items"] + before["items"] == legacy["items"]
            cursor = ListCursor.model_validate_json(base64.urlsafe_b64decode(old["next_cursor"]))
            old_fields = AlertListQuery().model_dump(mode="json", exclude={
                "source", "asset", "event_type", "cursor", "before_id", "limit"})
            assert cursor.filter_fingerprint == digest({"tenant_id": str(tenant), "kind": "alerts", **old_fields})
            assert (await listing(client, cursor=old["next_cursor"], asset=""))["items"] == before["items"]
            assert (await client.get(PATH, params={"before_id": old["next_before_id"], "asset": host})).status_code == 422
            exporter = ListExportService(sessions)
            app.dependency_overrides[export_service] = lambda: exporter
            for path in (PATH, PATH + "/export"):
                assert (await client.get(path, params={"source": source + "\x00"})).status_code == 422
                assert (await client.get(path, params={"event_type": category * 17})).status_code == 422
            for limits, reason in ((ExportLimits(2, 100000, 30000), "export_row_limit_exceeded"),
                                   (ExportLimits(10, 1, 30000), "export_size_limit_exceeded")):
                exporter.limits = limits
                response = await client.get(PATH + "/export", params=filters)
                assert response.status_code == 413 and response.json()["detail"] == reason


async def test_unregistered_observations_and_configured_inventory(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        source, host, name = "lyc-" + uuid4().hex, uuid4().hex, uuid4().hex
        ip = str(IPv4Address(0xC0000201 + uuid4().int % 200))
        async with BaselineService(async_sessionmaker(writer)).transaction(tenant) as store:
            await store.db.execute(insert(Asset.__table__).values(
                tenant_id=tenant, name=name, fqdn=host, ip_addresses=[ip]))
            hit = await save_alert(store, source, None, None, (("host", host), ("ip", ip)))
        async with reader.connect() as conn:
            await conn.execute(text("CREATE TEMP VIEW test_inventory AS SELECT * FROM public.assets WHERE false"))
            await conn.commit()
            sources = {"assets": "pg_temp.test_inventory", "owners": "public.users"}
            app = http_app(tenant, actor, async_sessionmaker(conn), read_sources=sources)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                for asset, expected in ((ip, [hit]), (host.upper(), [hit]), (name, []), (host[:8], [])):
                    page = await listing(client, asset=asset)
                    assert [r["facts"]["id"] for r in page["items"]] == expected
                    assert [r["facts.id"] for r in await download(client, asset=asset)] == expected
                assert (await client.get(f"{PATH}/{hit}/records/assets")).json()["total"] == 0
