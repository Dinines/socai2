"""Step 19, using the native sink and the disposable membership PostgreSQL profile."""
import json
import re
from uuid import uuid4

import pytest
from app.services import socai2_projection as p
from app.services import socai2_sink as sink_module
from app.services.alert_sink import PersistOutcome
from app.services.received_fields import parse_received_time

from . import test_membership_ingress as membership
from .test_socai2_clues import structured_alert

site = membership.site
pytestmark = pytest.mark.asyncio


def original(doc, path):
    assert path.startswith("$.ocsf_json.")
    for part in path.removeprefix("$.ocsf_json.").split("."):
        key, index = re.fullmatch(r"(\w+)(?:\[(\d+)\])?", part).groups()
        doc = doc[key]
        if index is not None:
            doc = doc[int(index)]
    return doc


async def coverage(conn, raw):
    return await conn.fetch("""
        SELECT m.revision, c.extractor_version, c.indexed_at, count(i.id) AS total
        FROM socai2.alert_materials m
        LEFT JOIN socai2.clue_index_coverage c
          ON (c.tenant_id,c.alert_id,c.material_id)=(m.tenant_id,m.alert_id,m.id)
        LEFT JOIN socai2.clue_index i
          ON (i.tenant_id,i.alert_id,i.material_id)=(c.tenant_id,c.alert_id,c.material_id)
        WHERE m.tenant_id=$1 AND m.alert_id=$2
        GROUP BY m.revision,c.extractor_version,c.indexed_at ORDER BY m.revision
    """, raw.tenant_id, raw.id)


async def entries(conn, raw):
    return await conn.fetch("""SELECT * FROM socai2.clue_index_entries
        WHERE tenant_id=$1 AND alert_id=$2 ORDER BY id""", raw.tenant_id, raw.id)


async def test_native_projection_and_clue_paths(site):
    tenant, sink, conn = site
    raw = structured_alert(tenant)
    candidate = membership.prepared(raw)
    _, expected, _, objects = p.project(candidate, raw, p.snapshot_id(raw.id))
    mid = p.material_id(raw)
    assert (await sink.persist(candidate)).persisted
    material = await conn.fetchrow("""SELECT * FROM socai2.alert_materials
        WHERE tenant_id=$1 AND alert_id=$2 AND id=$3""", tenant, raw.id, mid)
    assert material["sha256"] == expected["sha256"]
    for field in ("raw_json", "ocsf_json", "detection", "enrichment", "source_scope", "retention"):
        assert json.loads(material[field]) == expected[field]
    saved = await conn.fetch("""SELECT * FROM socai2.alert_objects
        WHERE tenant_id=$1 AND alert_id=$2 AND material_id=$3""", tenant, raw.id, mid)
    assert len(saved) == len(objects) == 1
    assert {k: json.loads(saved[0][k]) if k == "attributes" else saved[0][k] for k in objects[0]} == objects[0]

    doc = json.loads(material["ocsf_json"])
    rows = await entries(conn, raw)
    assert all(r["is_current"] and r["material_id"] == mid and r["event_time"] == raw.event_time for r in rows)
    assert {r["id"] for r in rows if r["object_type"] == "host"} == {saved[0]["id"]}
    process = "$.ocsf_json.actor.process."
    paths = {process + key: "process" for key in ("name", "pid", "uid")}
    paths.update({process + "file.name": "file", process + "file.path": "file", "$.ocsf_json.file.path": "file"})
    paths.update({process + f"file.hashes[{i}].value": "hash" for i in (0, 1)})
    assert {r["source_path"]: r["object_type"] for r in rows if r["object_type"] != "host"} == paths
    [registration] = await coverage(conn, raw)
    assert registration["total"] == len(paths)
    for row in rows:
        if row["object_type"] == "host":
            continue
        path = row["source_path"]
        attrs = json.loads(row["attributes"])
        assert row["namespace"] == p.namespace(raw)
        assert attrs["clue_version"] == registration["extractor_version"]
        assert attrs["value_kind"] == ("digest" if row["object_type"] == "hash" else path.rsplit(".", 1)[1])
        assert attrs["original_path"] == path
        assert attrs["container_path"] == path.rsplit(".", 1)[0]
        assert row["raw_value"] == str(original(doc, path))
        assert attrs["device"] == original(doc, attrs["device_path"])
        assert parse_received_time(attrs["observed_at"]) == parse_received_time(original(doc, attrs["time_path"]))
        if row["object_type"] == "hash":
            assert attrs["algorithm"] == original(doc, attrs["algorithm_path"]).lower().replace("-", "")
            assert row["normalized_value"] == row["raw_value"].lower()


async def test_replay_conflict_and_tenant_visibility(site):
    tenant, sink, conn = site
    raw = structured_alert(tenant)
    assert (await sink.persist(membership.prepared(raw))).persisted
    before = await membership.state(conn, tenant)
    first, registered = await entries(conn, raw), await coverage(conn, raw)
    assert first and registered
    assert (await sink.persist(membership.prepared(raw))).outcome is PersistOutcome.DUPLICATE
    assert await membership.state(conn, tenant) == before
    changed = raw.model_copy(deep=True)
    changed.raw_event["ocsf_event"]["file"]["path"] += ".changed"
    assert (await sink.persist(membership.prepared(changed))).outcome is PersistOutcome.DUPLICATE
    assert await membership.state(conn, tenant) == {**before, "membership_conflicts": 1}
    assert await entries(conn, raw) == first and await coverage(conn, raw) == registered

    second = uuid4()
    await conn.execute("""INSERT INTO public.tenants
        (id,name,slug,plan,is_active,settings,limits,created_at,updated_at)
        VALUES ($1,$2,$2,$2,true,'{}','{}',now(),now())""", second, str(second))
    other = raw.model_copy(update={"tenant_id": second})
    other.id = other.deterministic_id()
    sink.membership_policy = membership.policy(other, "metadata.correlation_uid", max_members=3)
    assert (await sink.persist(membership.prepared(other))).persisted
    async with sink._pool.acquire() as writer, writer.transaction(), conn.transaction():
        for own, foreign in ((raw, other), (other, raw)):
            await writer.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(own.tenant_id))
            await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(own.tenant_id))
            assert len(await entries(conn, own)) == len(first)
            assert not await entries(conn, foreign)
            for table in ("clue_index", "clue_index_coverage"):
                tenants = await writer.fetch(f"""SELECT DISTINCT tenant_id FROM socai2.{table}
                    WHERE tenant_id IN ($1,$2)""", tenant, second)
                assert [r["tenant_id"] for r in tenants] == [own.tenant_id]


async def save_revision(conn, changed, *, revision, indexed):
    tenant = changed.tenant_id
    mid = p.material_id(changed)
    _, material, _, objects = p.project(membership.prepared(changed), changed, p.snapshot_id(changed.id))
    async with conn.transaction():
        await sink_module.insert(conn, "alert_materials", {
            "id": mid, "tenant_id": tenant, "alert_id": changed.id, "revision": revision,
            "source_version": p.VERSION, **material,
        })
        for obj in objects:
            await sink_module.insert(conn, "alert_objects", {
                "id": uuid4(), "tenant_id": tenant, "alert_id": changed.id, "material_id": mid, **obj,
            })
        if indexed:
            await sink_module.write_clues(conn, tenant, changed.id, mid, p.clue_objects(changed, material, mid))
        await conn.execute("""UPDATE socai2.alerts SET latest_material_id=$3,row_version=row_version+1
            WHERE tenant_id=$1 AND id=$2""", tenant, changed.id, mid)
    return mid


async def test_material_switch_keeps_history_and_unknown_coverage(site):
    tenant, sink, conn = site
    raw = structured_alert(tenant)
    assert (await sink.persist(membership.prepared(raw))).persisted
    old = await entries(conn, raw)
    changed = raw.model_copy(deep=True)
    del changed.raw_event["ocsf_event"]["file"]
    # Simulate a legacy revision directly, with ordinary objects but no extraction record.
    mid = await save_revision(conn, changed, revision=2, indexed=False)
    rows = await entries(conn, raw)
    assert old and {r["id"] for r in rows if not r["is_current"]} == {r["id"] for r in old}
    assert any(r["material_id"] == p.material_id(raw) and r["source_path"] == "$.ocsf_json.file.path"
               and not r["is_current"] for r in rows)
    assert [(r["material_id"], r["object_type"]) for r in rows if r["is_current"]] == [(mid, "host")]
    assert (await sink.persist(membership.prepared(raw))).outcome is PersistOutcome.DUPLICATE
    first, legacy = await coverage(conn, raw)
    assert first["total"] > 0 and legacy["extractor_version"] is None
    assert await entries(conn, raw) == rows

    changed.raw_event["ocsf_event"]["actor"]["process"]["pid"] += 1
    newest = await save_revision(conn, changed, revision=3, indexed=True)
    current = [r for r in await entries(conn, raw) if r["is_current"]]
    assert {r["material_id"] for r in current} == {newest}
    assert {r["source_path"] for r in current} == {r["source_path"] for r in old} - {"$.ocsf_json.file.path"}
    original_registration, unknown, replacement = await coverage(conn, raw)
    assert original_registration == first and unknown == legacy
    assert replacement["total"] == first["total"] - 1


async def test_empty_extraction_preserves_ordinary_objects(site):
    tenant, sink, conn = site
    empty = membership.incoming(tenant, hostname=str(uuid4()))
    empty.event_time = None
    empty.id = empty.deterministic_id()
    assert (await sink.persist(membership.prepared(empty))).persisted
    [registered] = await coverage(conn, empty)
    assert registered["extractor_version"] and registered["total"] == 0
    [host] = await entries(conn, empty)
    assert host["object_type"] == "host" and host["is_current"] and host["event_time"] is None


async def test_clue_write_failure_rolls_back_native_ingress(site, monkeypatch):
    tenant, sink, conn = site
    raw = structured_alert(tenant)
    before = await membership.state(conn, tenant)
    write = sink_module.write_clues
    written = False

    async def fail_after_write(*args, **kwargs):
        nonlocal written
        await write(*args, **kwargs)
        written = True
        raise RuntimeError("clue transaction rollback check")

    monkeypatch.setattr(sink_module, "write_clues", fail_after_write)
    assert (await sink.persist(membership.prepared(raw))).outcome is PersistOutcome.FAILED
    assert written and await membership.state(conn, tenant) == before
    assert not await coverage(conn, raw) and not await entries(conn, raw)
