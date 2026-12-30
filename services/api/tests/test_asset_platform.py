"""Independent PostgreSQL projection of SpiritHub columns consumed by step 21."""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from app.socai2 import asset_platform as platform
from sqlalchemy import URL

PROFILE = os.environ.get("SOCAI2_ACTIVITY_FLOW_PG")


def _profile(path, source_id, org_id, dsn):
    path.write_text(f"""
tenant_id = "tenant"
instance = "isolated"
dsn = {json.dumps(dsn)}
timeout_seconds = 5
page_size = 1
identity_ttl_seconds = 3600
finding_ttl_seconds = 86400
[[sources]]
source = "lyc-inventory"
source_id = "{source_id}"
organization_id = "{org_id}"
""")
    path.chmod(0o600)


def test_profile_boundary(monkeypatch, tmp_path):
    monkeypatch.delenv("SOCAI2_ASSET_PLATFORM_FILE", raising=False)
    with pytest.raises(NotImplementedError):
        platform.policy("tenant")
    path = tmp_path / "binding.toml"
    monkeypatch.setenv("SOCAI2_ASSET_PLATFORM_FILE", str(path))
    dsn = "postgresql://reader@platform.invalid:5432/platform?sslmode=verify-full"
    _profile(path, uuid4(), "", dsn)
    with pytest.raises(ValueError, match="invalid_asset_platform_profile"):
        platform.policy("tenant")
    _profile(path, uuid4(), uuid4(), dsn)
    with pytest.raises(PermissionError):
        platform.policy("other")
    assert set(platform.policy("tenant")) == {
        "instance",
        "digest",
        "finding_ttl_seconds",
        "identity_ttl_seconds",
    }


_DDL = """
CREATE TABLE asset_sources(id uuid PRIMARY KEY,enabled boolean,created_at timestamptz,updated_at timestamptz);
CREATE TABLE assets(id uuid PRIMARY KEY,active boolean,version int,registration_state text,
    created_at timestamptz,updated_at timestamptz);
CREATE TABLE asset_identifiers(id uuid PRIMARY KEY,asset_id uuid,identifier_type text,
    namespace text,canonical_value text,created_at timestamptz,updated_at timestamptz);
CREATE TABLE asset_source_links(id uuid PRIMARY KEY,asset_id uuid,source_id uuid,organization_id uuid,
    external_record_id text,payload_digest char(64),active boolean,first_observed_at timestamptz,
    last_observed_at timestamptz,created_at timestamptz,updated_at timestamptz);
CREATE TABLE asset_security_findings(id uuid PRIMARY KEY,asset_id uuid,source_id uuid,
    organization_id uuid,asset_source_link_id uuid,external_record_id text,
    source_finding_key text,affected_component text,protocol text,port int,severity text,
    normalized_status text,lifecycle_sequence int,last_observed_at timestamptz,
    created_at timestamptz,updated_at timestamptz,payload_digest char(64),category text,
    machine_observation_status text,active boolean,origin text);
"""


@pytest.mark.skipif(not PROFILE, reason="isolated PostgreSQL required")
def test_read_scoped_registration_and_existing_findings(monkeypatch, tmp_path):
    path = Path(PROFILE).resolve()
    assert path.is_relative_to(
        Path(__file__).resolve().parents[3] / ".local/validation"
    )
    url = URL.create("postgresql", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "localhost", "::1"}
    monkeypatch.setenv("SOCAI2_ASSET_PLATFORM_FILE", str(tmp_path / "binding.toml"))
    asyncio.run(_exercise(url, tmp_path / "binding.toml"))


async def _exercise(url, profile):
    admin = await asyncpg.connect(url.render_as_string(hide_password=False))
    db = "asset_platform_" + uuid4().hex
    try:
        await admin.execute(f'CREATE DATABASE "{db}"')
        try:
            dsn = url.set(database=db, query={"sslmode": "disable"}).render_as_string(
                hide_password=False
            )
            conn = await asyncpg.connect(dsn)
            try:
                await _verify(conn, profile, dsn)
            finally:
                await conn.close()
        finally:
            await admin.execute(f'DROP DATABASE "{db}"')
    finally:
        await admin.close()


async def _verify(conn, profile, dsn):
    source, org, asset, link = (uuid4() for _ in range(4))
    _profile(profile, source, org, dsn)
    now = datetime.now(UTC)
    seen = now - timedelta(minutes=5)
    await conn.execute(_DDL)
    await conn.execute("INSERT INTO asset_sources VALUES ($1,true,$2,$2)", source, seen)
    await conn.execute(
        "INSERT INTO assets VALUES ($1,true,1,'managed',$2,$2)", asset, seen
    )
    await conn.execute(
        "INSERT INTO asset_identifiers VALUES (gen_random_uuid(),$1,'hostname','','node',$2,$2)",
        asset,
        seen,
    )
    await conn.executemany(
        """INSERT INTO asset_source_links VALUES
         ($1,$2,$3,$4,$5,repeat('a',64),true,$6,$6,$6,$6)""",
        [
            (link, asset, source, org, "unit", seen),
            (uuid4(), asset, source, uuid4(), "hidden", seen),
        ],
    )
    await conn.executemany(
        """INSERT INTO asset_security_findings VALUES
          (gen_random_uuid(),$1,$2,$3,$4,NULL,$5,'software','tcp',443,'medium',
           'open',1,$6,$6,$6,repeat('b',64),'vulnerability','observed',true,'external_sync')""",
        [(asset, source, org, link, k, seen) for k in ("one", "two")]
        + [
            (asset, source, uuid4(), link, "hidden", seen),
            (asset, source, org, uuid4(), "foreign", seen),
        ],
    )
    target = {
        "object_type": "host",
        "normalized_value": "node",
        "namespace": "source:lyc",
        "local_assets": [],
    }
    (match,) = await platform.read_identity("tenant", target, now)
    assert (
        match["active"] and match["identifier_match"] and match["link_id"] == str(link)
    )
    assert match["identifier_namespace"] == ""
    await conn.execute(
        "INSERT INTO asset_identifiers VALUES (gen_random_uuid(),$1,'ip','','192.0.2.10',$2,$2)",
        asset,
        seen,
    )
    target.update(
        object_type="ip", namespace="connector:lyc", normalized_value="192.0.2.10"
    )
    (ip_candidate,) = await platform.read_identity("tenant", target, now)
    assert (
        ip_candidate["identifier_match"] and ip_candidate["identifier_namespace"] == ""
    )
    target["normalized_value"] = "192.0.2.11"
    assert not await platform.read_identity("tenant", target, now)
    target["local_assets"] = [{"source": "lyc-inventory", "external_id": "unit"}]
    (candidate,) = await platform.read_identity("tenant", target, now)
    assert not candidate["identifier_match"]
    target["normalized_value"] = "192.0.2.10"
    for cutoff in (now - timedelta(hours=1), now + timedelta(hours=1)):
        (expired,) = await platform.read_identity("tenant", target, cutoff)
        assert not expired["active"]
    first, cursor = await platform.read_registered("tenant", str(asset), now, None)
    assert cursor and len(first) == 1
    second, end = await platform.read_registered("tenant", str(asset), now, cursor)
    assert end is None and len(second) == 1
    assert {r["source_finding_key"] for r in first + second} == {"one", "two"}
    other = uuid4()
    await conn.execute(
        "INSERT INTO assets VALUES ($1,true,1,'managed',$2,$2)", other, seen
    )
    await conn.execute(
        """INSERT INTO asset_source_links VALUES
        (gen_random_uuid(),$1,$2,$3,'second',repeat('c',64),true,$4,$4,$4,$4)""",
        other,
        source,
        org,
        seen,
    )
    target["local_assets"].append({"source": "lyc-inventory", "external_id": "second"})
    alternatives = await platform.read_identity("tenant", target, now)
    assert {(r["platform_asset_id"], r["identifier_match"]) for r in alternatives} == {
        (str(asset), True),
        (str(other), False),
    }
    target["local_assets"].pop()
    await conn.execute(
        "UPDATE asset_identifiers SET updated_at=$1 WHERE asset_id=$2",
        now + timedelta(minutes=1),
        asset,
    )
    (future,) = await platform.read_identity("tenant", target, now)
    assert not future["active"] and future["valid_from"] > now.isoformat()
    await conn.execute(
        "UPDATE asset_identifiers SET updated_at=$1 WHERE asset_id=$2", seen, asset
    )
    await conn.execute("UPDATE asset_source_links SET active=false WHERE id=$1", link)
    (inactive,) = await platform.read_identity("tenant", target, now)
    assert not inactive["active"]
    page, _ = await platform.read_registered("tenant", str(asset), now, None)
    assert not page[0]["active"]
