"""Read-only projection of SpiritHub's registered assets and external findings.

Each selected process profile binds one tenant to one platform database. A source
name is the explicitly configured local alias for the remote source and org.
Existing scans require a separate task allowlist. No operation initiates scans.
"""

import hashlib
import json
import os
from datetime import datetime, timedelta
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import asyncpg
import tomllib
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, SecretStr


class _Source(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)
    source: str = Field(min_length=1)
    source_id: UUID
    organization_id: UUID


class _ScanScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source: str = Field(min_length=1)
    namespaces: tuple[str, ...] = Field(min_length=1)
    task_ids: tuple[str, ...] = Field(min_length=1)
    window_seconds: PositiveInt
    registration_complete: bool = False


class _Binding(BaseModel):
    scans: _ScanScope | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: str = Field(pattern=r"^\S+$")
    instance: str = Field(pattern=r"^\S+$")
    dsn: SecretStr
    timeout_seconds: PositiveInt
    page_size: PositiveInt
    identity_ttl_seconds: PositiveInt
    finding_ttl_seconds: PositiveInt
    sources: tuple[_Source, ...] = Field(min_length=1)


@lru_cache(maxsize=1)
def _load(path: str) -> _Binding:
    try:
        cfg = _Binding.model_validate(
            tomllib.loads(Path(path).read_text(encoding="utf-8"))
        )
        url = urlsplit(cfg.dsn.get_secret_value())
        if (
            url.scheme != "postgresql"
            or not url.hostname
            or not url.port
            or not url.username
            or not url.path.strip("/")
            or not parse_qs(url.query).get("sslmode")
            or (cfg.scans and cfg.scans.source not in {s.source for s in cfg.sources})
            or len({s.source for s in cfg.sources}) != len(cfg.sources)
            or len({s.source_id for s in cfg.sources}) != len(cfg.sources)
        ):
            raise ValueError
        return cfg
    except (OSError, ValueError):
        raise ValueError("invalid_asset_platform_profile") from None


def _binding(tenant_id: str) -> _Binding:
    path = os.getenv("SOCAI2_ASSET_PLATFORM_FILE")
    if not path:
        raise NotImplementedError("asset_platform_disabled")
    cfg = _load(path)
    if cfg.tenant_id != str(tenant_id):
        raise PermissionError("asset_platform_tenant_mismatch")
    return cfg


def policy(tenant_id: str) -> dict:
    cfg = _binding(tenant_id)
    public = cfg.model_dump(mode="json", exclude={"dsn"}, exclude_none=True)
    url = urlsplit(cfg.dsn.get_secret_value())
    public["endpoint"] = (
        url.hostname,
        url.port,
        url.path,
        parse_qs(url.query)["sslmode"],
    )
    result = {
        "instance": cfg.instance,
        "finding_ttl_seconds": cfg.finding_ttl_seconds,
        "identity_ttl_seconds": cfg.identity_ttl_seconds,
        "digest": hashlib.sha256(
            json.dumps(public, sort_keys=True).encode()
        ).hexdigest(),
    }

    if cfg.scans:
        result.update(
            scan_enabled=True,
            scan_namespaces=list(cfg.scans.namespaces),
            scan_window_seconds=cfg.scans.window_seconds,
            registration_complete=cfg.scans.registration_complete,
        )
    return result


_LINKS = """
WITH links AS (
    SELECT b.source, l.source_id, l.organization_id, l.id AS link_id,
           l.external_record_id AS external_id, l.payload_digest,
           l.first_observed_at, l.last_observed_at AS observed_at,
           l.active AND a.active AND s.enabled AS active,
           a.id AS platform_asset_id, a.registration_state, a.version,
           greatest(a.created_at,a.updated_at,l.created_at,l.updated_at,
                    s.created_at,s.updated_at) AS updated_at
    FROM unnest($1::text[], $2::uuid[], $3::uuid[]) b(source,source_id,organization_id)
    JOIN public.asset_sources s ON s.id=b.source_id
    JOIN public.asset_source_links l ON l.source_id=s.id AND l.organization_id=b.organization_id
    JOIN public.assets a ON a.id=l.asset_id
)
"""

_IDENTITY = (
    _LINKS
    + """
SELECT l.*, i.id AS identifier_id, i.id IS NOT NULL AS identifier_match,
       greatest(l.updated_at, i.created_at, i.updated_at) AS visible_at
FROM links l
LEFT JOIN public.asset_identifiers i ON i.asset_id=l.platform_asset_id
    AND i.identifier_type=$4 AND i.namespace=$5 AND i.canonical_value=$6
WHERE i.id IS NOT NULL OR (l.source,l.external_id) IN
    (SELECT * FROM unnest($7::text[], $8::text[]))
ORDER BY l.platform_asset_id,l.link_id
"""
)

_FINDINGS = (
    _LINKS
    + """
SELECT l.platform_asset_id, l.source, l.source_id, l.organization_id, l.link_id,
       f.id, f.external_record_id AS external_id, f.source_finding_key,
       f.affected_component AS component, f.protocol, f.port, f.severity,
       f.normalized_status AS status, f.lifecycle_sequence,
       f.last_observed_at AS observed_at, f.created_at,
       greatest(f.created_at,f.updated_at,l.updated_at) AS updated_at,
       f.payload_digest, f.category, f.machine_observation_status,
       f.active AND l.active AND l.registration_state='managed'
          AND l.first_observed_at<=l.observed_at AND l.observed_at BETWEEN $6 AND $7
          AND l.updated_at<=$7 AS active
FROM links l
JOIN public.asset_security_findings f ON f.asset_id=l.platform_asset_id
    AND f.asset_source_link_id=l.link_id AND f.source_id=l.source_id
    AND f.organization_id=l.organization_id
WHERE l.platform_asset_id=$4 AND f.origin='external_sync'
    AND ($5::uuid IS NULL OR f.id>$5)
ORDER BY f.id LIMIT $8
"""
)


async def _fetch(cfg: _Binding, sql: str, *params) -> list[dict]:
    conn = await asyncpg.connect(
        cfg.dsn.get_secret_value(),
        timeout=cfg.timeout_seconds,
        command_timeout=cfg.timeout_seconds,
    )
    try:
        async with conn.transaction(readonly=True):
            rows = await conn.fetch(
                sql,
                [s.source for s in cfg.sources],
                [s.source_id for s in cfg.sources],
                [s.organization_id for s in cfg.sources],
                *params,
            )
        return [dict(row, instance=cfg.instance) for row in rows]
    finally:
        await conn.close(timeout=cfg.timeout_seconds)


def _snapshot(row: dict) -> dict:
    return {
        k: v.isoformat()
        if isinstance(v, datetime)
        else str(v)
        if isinstance(v, UUID)
        else v
        for k, v in row.items()
    }


async def read_identity(tenant_id: str, target: dict, as_of: datetime) -> list[dict]:
    cfg = _binding(tenant_id)
    if as_of.utcoffset() is None:
        raise ValueError("asset_cutoff_timezone_required")
    kind = target["object_type"]
    value = target["normalized_value"]
    if kind == "host":
        kind, value = "hostname", value.lower().removesuffix(".")
    # Fusion namespaces scope observations. SpiritHub's IP, hostname and MAC
    # identifiers use the empty namespace. These are only candidates within
    # the authorized source/org pairs, never proof of cross-store identity.
    namespace = "" if kind in {"ip", "hostname", "mac"} else target["namespace"]
    local = [
        a for a in target["local_assets"] if a.get("source") and a.get("external_id")
    ]
    rows = await _fetch(
        cfg,
        _IDENTITY,
        kind,
        namespace,
        value,
        [a["source"] for a in local],
        [a["external_id"] for a in local],
    )
    for row in rows:
        row["identifier_namespace"] = namespace
        row["updated_at"] = row.pop("visible_at")
        # No history of reactivation or reassignment. Only use this version
        # from the time all current components were visible.
        row["valid_from"] = max(row["first_observed_at"], row["updated_at"])
        row["valid_to"] = row["observed_at"] + timedelta(
            seconds=cfg.identity_ttl_seconds
        )
        row["active"] = (
            row["active"]
            and row["first_observed_at"] <= row["observed_at"] <= as_of
            and row["valid_from"] <= as_of <= row["valid_to"]
        )
    return [_snapshot(row) for row in rows]


async def read_registered(
    tenant_id: str, platform_asset_id: str, as_of: datetime, cursor: str | None
) -> tuple[list[dict], str | None]:
    cfg = _binding(tenant_id)
    if as_of.utcoffset() is None:
        raise ValueError("asset_cutoff_timezone_required")
    rows = await _fetch(
        cfg,
        _FINDINGS,
        UUID(platform_asset_id),
        UUID(cursor) if cursor else None,
        as_of - timedelta(seconds=cfg.identity_ttl_seconds),
        as_of,
        cfg.page_size + 1,
    )
    page = [_snapshot(row) for row in rows[: cfg.page_size]]
    return page, page[-1]["id"] if len(rows) > len(page) else None


# Active scans have no native source/org link. Only explicitly delegated tasks
# belong to this binding. Never infer visibility from an IP or finding alone.
_SCANS = """
SELECT b.source, b.source_id, b.organization_id, r.task_id, r.id AS run_id,
       r.status AS run_status, t.id AS run_target_id, host(t.target_ip) AS target_ip,
       t.asset_id, t.candidate_id, t.status AS target_status, t.started_at,
       t.completed_at, t.coverage_complete, t.finding_count,
       o.id AS observation_id, host(o.ip_address) AS ip_address,
       o.asset_id AS observation_asset_id, o.candidate_id AS observation_candidate_id,
       o.protocol, o.port, o.service, o.product, o.product_version, o.cpe,
       o.evidence_hash, o.evidence_summary, o.first_observed_at, o.last_observed_at,
       f.id, f.platform_rule_id, f.severity, f.normalized_status AS status,
       f.active, f.last_observed_at AS observed_at, f.updated_at,
       f.affected_component AS component, f.payload_digest, f.machine_observation_status
FROM unnest($1::text[], $2::uuid[], $3::uuid[]) b(source,source_id,organization_id)
JOIN public.asset_sources s ON s.id=b.source_id AND s.enabled AND s.updated_at<=$10
JOIN public.scan_tasks k ON k.id=ANY($5::text[])
JOIN public.scan_runs r ON r.task_id=k.id AND r.updated_at<=$10
JOIN public.scan_run_targets t ON t.run_id=r.id AND t.target_ip=$6::inet
LEFT JOIN public.scan_service_observations o ON o.run_target_id=t.id
    AND o.ip_address=t.target_ip AND lower(o.protocol)=lower($7) AND o.port=$8
    AND ($16::text IS NULL OR lower(o.service)=lower($16))
    AND o.first_observed_at<=$11 AND o.last_observed_at>=$9
    AND o.last_observed_at<=$10 AND o.updated_at<=$10
LEFT JOIN public.asset_security_findings f ON f.last_scan_run_target_id=t.id
    AND f.origin='active_scan' AND f.target_ip=t.target_ip
    AND f.asset_id IS NOT DISTINCT FROM t.asset_id
    AND lower(f.protocol)=lower(o.protocol) AND f.port=o.port
    AND f.last_observed_at BETWEEN t.started_at AND t.completed_at
    AND f.last_observed_at BETWEEN $9 AND $11 AND f.updated_at<=$10
    AND EXISTS (SELECT FROM jsonb_array_elements(r.rule_snapshot) rule
                WHERE rule->>'rule_id'=f.platform_rule_id::text)
WHERE b.source=$4 AND t.started_at<=$11 AND t.updated_at<=$10
    AND coalesce(t.completed_at,$10)>=$9
    AND ($12::text IS NULL OR (t.id::text,coalesce(o.id::text,''),coalesce(f.id::text,''))
          > ($12,$13,$14))
ORDER BY t.id::text,coalesce(o.id::text,''),coalesce(f.id::text,'')
LIMIT $15
"""


async def read_scans(
    tenant_id: str, target: dict, as_of: datetime, cursor: str | None
) -> tuple[list[dict], str | None]:
    cfg = _binding(tenant_id)
    scan = cfg.scans
    if not scan or target.get("namespace") not in scan.namespaces:
        raise NotImplementedError("scan_scope_unavailable")
    if (
        target.get("object_type") != "ip"
        or not target.get("protocol")
        or not target.get("port")
    ):
        raise NotImplementedError("scan_service_missing")
    start, end = (
        datetime.fromisoformat(str(target[key]))
        for key in ("observed_from", "observed_to")
    )
    if (
        any(t.utcoffset() is None for t in (as_of, start, end))
        or not start <= end <= as_of
    ):
        raise ValueError("invalid_scan_interval")
    span = timedelta(seconds=scan.window_seconds)
    position = cursor.split(":") if cursor else (None, None, None)
    rows = await _fetch(
        cfg,
        _SCANS,
        scan.source,
        list(scan.task_ids),
        ip_address(target["normalized_value"]),
        target["protocol"],
        int(target["port"]),
        start - span,
        as_of,
        min(end + span, as_of),
        *position,
        cfg.page_size + 1,
        target.get("service"),
    )
    page = [_snapshot(row) for row in rows[: cfg.page_size]]
    for row in page:
        fingerprint = (row["product"], row["product_version"], row.pop("cpe"))
        row["service_fingerprint"] = (
            hashlib.sha256(json.dumps(fingerprint).encode()).hexdigest()
            if any(fingerprint)
            else None
        )
    after = None
    if len(rows) > len(page):
        after = ":".join(
            page[-1][key] or "" for key in ("run_target_id", "observation_id", "id")
        )
    return page, after
