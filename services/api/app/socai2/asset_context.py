"""Read-only asset evidence for a single frozen assets tool invocation."""

import asyncio
import json
import os
from datetime import datetime, timedelta
from ipaddress import ip_address
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text

from . import asset_platform
from .baseline_store import StoreError, digest


def time_of(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return value if isinstance(value, datetime) and value.tzinfo else None


def members(source):
    if isinstance(source, dict):
        return source["members"]
    return [
        item.model_dump(mode="json", include={"alert", "material", "objects"})
        for item in source.alerts.values()
    ]


def targets(source, asset_rows):
    grouped = {}
    for member in members(source):
        alert = member["alert"]
        raw = (member.get("material") or {}).get("raw_json") or {}
        raw = raw if isinstance(raw, dict) else {}
        for obj in member["objects"]:
            if obj["object_type"] not in {"host", "ip"}:
                continue
            attrs = obj.get("attributes") or {}
            path = (attrs.get("original_path") or obj["source_path"]).split(".")
            side = next(
                (k for k in ("src_endpoint", "dst_endpoint") if k in path), None
            )
            side = side or {"src_ip": "src_endpoint", "dst_ip": "dst_endpoint"}.get(
                obj["source_path"].split(".")[-1]
            )
            event = raw.get("raw_event")
            ocsf = (
                (member.get("material") or {}).get("ocsf_json")
                or (event.get("ocsf_event") if isinstance(event, dict) else None)
                or raw
            )
            endpoint = ocsf.get(side) if side and isinstance(ocsf, dict) else None
            key = "ip" if obj["object_type"] == "ip" else "hostname"
            if not isinstance(endpoint, dict) or endpoint.get(key) != obj.get(
                "raw_value", obj["normalized_value"]
            ):
                endpoint = {}
            conn = ocsf.get("connection_info") if endpoint else None
            conn = conn if isinstance(conn, dict) else {}
            target = {
                k: obj[k]
                for k in ("object_key", "namespace", "normalized_value", "object_type")
            }
            target.update(
                role=side or attrs.get("role") or obj.get("object_role"),
                observed_from=attrs.get("observed_from") or alert.get("event_time"),
                observed_to=attrs.get("observed_to") or alert.get("event_time"),
                protocol=attrs.get("protocol")
                or endpoint.get("protocol")
                or conn.get("protocol_name"),
                port=attrs.get("port", endpoint.get("port")),
            )
            service = attrs.get("service") or endpoint.get("svc_name")
            if isinstance(service, str) and service:
                target["service"] = service
            key = digest(target)
            group = grouped.setdefault(
                key, dict(target, target_ref=key, members=[], local_assets=[])
            )
            group["members"].append(
                {
                    "alert_id": str(alert["id"]),
                    "material_id": str(obj["material_id"]),
                    "object_id": str(obj["id"]),
                    "source_path": obj["source_path"],
                }
            )
    return attach_local_assets(list(grouped.values()), asset_rows)


def attach_local_assets(targets, asset_rows):
    for t in targets:
        for row in asset_rows:
            if (row["object_key"], row["namespace"]) != (
                t["object_key"],
                t["namespace"],
            ):
                continue
            record = row["record"]
            local = {
                k: record.get(k)
                for k in (
                    "source",
                    "external_id",
                    "version",
                    "valid_from",
                    "valid_to",
                    "updated_at",
                )
            }
            local["asset_id"] = str(row["record_id"])
            if local not in t["local_assets"]:
                t["local_assets"].append(local)
    return targets


def policy(tenant):
    try:
        return asset_platform.policy(str(tenant))
    except NotImplementedError:
        reason = "disabled"
    except Exception:  # noqa: BLE001 - isolate adapter failures
        reason = "configuration_error"
    profile = {"reason": reason}
    if path := os.getenv("SOCAI2_ASSET_LOCAL_PROFILE"):
        try:
            ttl = json.loads(Path(path).read_text(encoding="utf-8"))[
                "finding_ttl_seconds"
            ]
            if type(ttl) is not int or ttl <= 0:
                raise ValueError
            timedelta(seconds=ttl)
            profile.update(finding_ttl_seconds=ttl, digest=digest(["local", ttl]))
        except (OSError, OverflowError, ValueError, KeyError, TypeError):
            profile["reason"] = "configuration_error"
    return profile


async def prepare(
    store,
    run,
    step_id,
    source,
    asset_rows,
    *,
    as_of=None,
    limit=None,
    max_age_seconds=None,
    truncated=False,
):
    """Persist intentions before leaving the transaction. A pending intent cannot be redispatched."""
    params = {"tenant": store.tenant_id, "run": run["id"], "step": step_id}
    step = (
        (
            await store.db.execute(
                text("""
        SELECT r.alert_id,r.case_id,r.scope_revision,r.input_artifact_id,s.question_id,
               s.input_artifact_id request_id,s.started_at,s.actual_args
          FROM socai2.runs r JOIN socai2.run_steps s ON (s.tenant_id,s.run_id)=(r.tenant_id,r.id)
         WHERE r.tenant_id=:tenant AND r.id=:run AND s.id=:step AND s.name='assets' AND s.kind='tool'
         FOR UPDATE OF r,s"""),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not step or str(run["tenant_id"]) != str(store.tenant_id):
        raise StoreError("asset_scope_mismatch")
    manifest = {
        str(m["alert"]["id"]): str(
            (m.get("material") or {}).get("id") or m["alert"].get("latest_material_id")
        )
        for m in members(source)
    }
    kind = "case" if step["case_id"] else "alert"
    subject_id = str(step[kind + "_id"])
    if kind == "case":
        if (
            str(source.case["id"]) != subject_id
            or source.case["scope_revision"] != step["scope_revision"]
        ):
            raise StoreError("asset_case_mismatch")
    elif list(manifest) != [subject_id]:
        raise StoreError("asset_alert_mismatch")
    profile = policy(store.tenant_id)
    cutoff = time_of(as_of if as_of is not None else step["started_at"])
    if not cutoff:
        raise StoreError("asset_cutoff_invalid")
    scope = {
        "tenant_id": str(store.tenant_id),
        "run_id": str(run["id"]),
        "step_id": str(step_id),
        "subject_kind": kind,
        "subject_id": subject_id,
        "material_version": digest(manifest),
        "members": manifest,
        "scope_revision": step["scope_revision"],
        "question_id": step["question_id"],
        "input_artifact_id": str(step["input_artifact_id"]),
        "request_id": str(step["request_id"]),
        "as_of": cutoff.isoformat(),
        "profile_digest": profile.get("digest"),
        "instance": profile.get("instance"),
        "max_age_seconds": max_age_seconds or profile.get("finding_ttl_seconds"),
        "limit": limit or (step["actual_args"] or {}).get("limit"),
        "truncated": truncated,
        "unavailable": profile.get("reason"),
        "scan_enabled": profile.get("scan_enabled", False),
        "scan_namespaces": profile.get("scan_namespaces"),
        "registration_complete": profile.get("registration_complete", False),
        "scan_window_seconds": profile.get("scan_window_seconds"),
    }
    prepared = []
    for target in targets(source, asset_rows):
        if any(
            manifest.get(m["alert_id"]) != m["material_id"] for m in target["members"]
        ):
            raise StoreError("asset_material_mismatch")
        fingerprint = digest([scope, target])
        qid = uuid4()
        bind = dict(
            params,
            id=qid,
            kind=kind,
            subject=UUID(subject_id),
            version=scope["material_version"],
            ref=target["target_ref"],
            cutoff=cutoff,
            fingerprint=fingerprint,
            scope=json.dumps(scope),
            target=json.dumps(target),
        )
        inserted = (
            await store.db.execute(
                text("""
          INSERT INTO socai2.asset_finding_queries
           (tenant_id,id,run_id,step_id,subject_kind,subject_id,material_version,target_ref,as_of,input_digest,scope,target)
          VALUES (:tenant,:id,:run,:step,:kind,:subject,:version,:ref,:cutoff,:fingerprint,CAST(:scope AS jsonb),CAST(:target AS jsonb))
          ON CONFLICT (tenant_id,run_id,step_id,target_ref) DO NOTHING RETURNING id"""),
                bind,
            )
        ).scalar_one_or_none()
        if not inserted:
            old = (
                await store.db.execute(
                    text("""
              SELECT id,input_digest FROM socai2.asset_finding_queries
               WHERE tenant_id=:tenant AND run_id=:run AND step_id=:step AND target_ref=:ref"""),
                    bind,
                )
            ).one()
            if old.input_digest != fingerprint:
                raise StoreError("asset_input_conflict")
            qid = old.id
        prepared.append(
            {
                "query_id": str(qid),
                "scope": scope,
                "target": target,
                "replay": not inserted,
            }
        )
    return prepared


def covers(scope, target, evidence):
    start, end = time_of(target["observed_from"]), time_of(target["observed_to"])
    since, until = (
        time_of(evidence.get("valid_from")),
        time_of(evidence.get("valid_to")),
    )
    cutoff, updated = time_of(scope["as_of"]), time_of(evidence.get("updated_at"))
    return bool(
        start
        and end
        and since
        and updated
        and since <= start <= end <= cutoff
        and updated <= cutoff
        and (
            evidence.get("valid_to") is None
            or (until and until > end and until > cutoff)
        )
    )


def resolve_target(scope, target, identities):
    if (
        scope.get("registration_complete")
        and (
            scope.get("scan_namespaces") is None
            or target["namespace"] in scope["scan_namespaces"]
        )
        and not scope["truncated"]
        and not target["local_assets"]
        and not identities
    ):
        return "unregistered", []
    candidates = []
    for item in identities:
        if (
            item.get("instance") != scope["instance"]
            or not item.get("version")
            or not item.get("active")
            or item.get("registration_state") != "managed"
            or not item.get("link_id")
            or not item.get("payload_digest")
            or not covers(scope, target, item)
        ):
            continue
        candidates.append(item)
    if len({i["platform_asset_id"] for i in candidates}) > 1:
        return "conflict", []
    candidates = [i for i in candidates if i.get("identifier_match")]
    if not candidates or scope["truncated"]:
        return "unproven", []
    links = []
    for local in target["local_assets"]:
        if not (
            local.get("source")
            and local.get("external_id")
            and local.get("version")
            and covers(scope, target, local)
        ):
            continue
        for item in candidates:
            if (item["source"], item["external_id"]) == (
                local["source"],
                local["external_id"],
            ):
                links.append({"local": local, "platform": item})
    return ("matched", links) if links else ("platform_only", [])


async def read_local(store, asset_id, as_of, limit):
    # Keep post-cutoff observations for the exclusion ledger, never backdate mutable values.
    result = await store.db.execute(
        text("""
        SELECT jsonb_build_object('asset_id',asset_id,'id',id,'source',source,'source_finding_key',external_id,
          'title',title,'severity',severity,'first_found',first_found,'observed_at',last_found,'remediated_at',remediated_at,
          'created_at',created_at,'updated_at',metadata->>'updated_at','component',metadata->>'component',
          'protocol',metadata->>'protocol','port',metadata->'port','lifecycle_sequence',metadata->'lifecycle')
        FROM public.asset_vulnerabilities WHERE tenant_id=:tenant AND asset_id=:asset
        ORDER BY (last_found<=:cutoff) DESC,last_found DESC,id LIMIT :bound"""),
        {
            "tenant": store.tenant_id,
            "asset": UUID(asset_id),
            "cutoff": as_of,
            "bound": limit + 1,
        },
    )
    return list(result.scalars())


def applicability(scope, target, row):
    cutoff, observed = time_of(scope["as_of"]), time_of(row.get("observed_at"))
    if not observed or not row.get("source_finding_key") or not row.get("source"):
        return "unproven"
    if observed > cutoff:
        return "future"
    for field in ("created_at", "updated_at", "first_found", "remediated_at"):
        if row.get(field) is not None:
            when = time_of(row[field])
            if (
                not when
                or when > cutoff
                or (field == "first_found" and when > observed)
            ):
                return "history_unproven"
    if row.get("remediated_at") or row.get("status") == "remediated":
        return "remediated"
    if row["channel"] == "scan" and row["match_reason"] != "matched":
        return row["match_reason"]
    if row["channel"] in {"platform", "scan"}:
        if not row.get("updated_at") or not row.get("payload_digest"):
            return "history_unproven"
        if (
            row.get("status") != "open"
            or not row.get("active")
            or row.get("machine_observation_status") != "observed"
        ):
            return "inactive"
    if cutoff - observed > timedelta(seconds=scope["max_age_seconds"]):
        return "stale"
    if any(
        target.get(k) is not None and str(target[k]).lower() != str(row.get(k)).lower()
        for k in ("protocol", "port")
    ):
        return "service_mismatch"
    return "valid"


def classify_findings(scope, target, links, rows):
    grouped = {}
    for row in rows:
        key = digest(
            [
                links[0]["platform"]["platform_asset_id"]
                if links
                else ["local", row["asset_id"]]
                if row["channel"] == "local"
                else [
                    target["target_ref"],
                    row["run_target_id"],
                    row["observation_id"],
                ],
                row.get("source"),
                row.get("source_finding_key") or row["id"],
                row.get("component"),
                str(row.get("protocol") or "").lower(),
                str(row.get("port")),
                str(row.get("lifecycle_sequence")),
            ]
        )
        state = applicability(scope, target, row)
        group = grouped.setdefault(
            key,
            {
                "finding_key": key,
                "ref_id": str(uuid4()),
                "snapshot": [],
                "evidence_refs": [],
                "applicability": state,
                "observed_at": row.get("observed_at"),
                "severity": row.get("severity"),
            },
        )
        if group["applicability"] != state or group["severity"] != row.get("severity"):
            group["applicability"] = "conflict"
        group["snapshot"].append(row)
        group["evidence_refs"].append(
            {
                "channel": row["channel"],
                "id": row["id"],
                "digest": digest(row),
                "applicability": state,
            }
        )
        group["snapshot_digest"] = digest(group["snapshot"])
    return list(grouped.values())


async def independent_local(service, scope, target, result):
    # The inventory query echoes the request namespace. Check the actual
    # registration separately before relying on it without a platform link.
    if (
        scope["truncated"]
        or not target.get("namespace")
        or len(target["local_assets"]) != 1
    ):
        return
    local = target["local_assets"][0]
    if not covers(scope, target, local) or not all(
        isinstance(local.get(k), str) and local[k].strip()
        for k in ("source", "external_id", "version")
    ):
        return
    sources = result["sources"]
    if not scope.get("max_age_seconds"):
        sources["local"] = "not_configured"
        return
    async with service.transaction(UUID(scope["tenant_id"]), readonly=True) as store:
        confirmed = await store.db.scalar(
            text("""
            SELECT 1 FROM public.assets
             WHERE tenant_id=:tenant AND id=:id AND updated_at=:updated
               AND metadata->>'source_namespace'=:namespace
               AND metadata->>'source'=:source AND metadata->>'external_id'=:external_id
               AND metadata->>'version'=:version
        """),
            {
                "tenant": store.tenant_id,
                "id": UUID(local["asset_id"]),
                "updated": time_of(local["updated_at"]),
                "namespace": target["namespace"],
                "source": local["source"],
                "external_id": local["external_id"],
                "version": local["version"],
            },
        )
        if not confirmed:
            return
        rows = await read_local(
            store, local["asset_id"], time_of(scope["as_of"]), scope["limit"]
        )
    sources["local"] = (
        "partial" if len(rows) > scope["limit"] else "completed" if rows else "empty"
    )
    rows = rows[: scope["limit"]]
    for row in rows:
        row["channel"] = "local"
        if not scope.get("include_title"):
            row.pop("title", None)
    result["local_identity"] = dict(local, source_namespace=target["namespace"])
    result["refs"] = classify_findings(scope, target, [], rows)
    return rows


async def read_findings(service, scope, links, sources, local_rows):
    rows = list(local_rows or [])
    cutoff = time_of(scope["as_of"])
    tenant = scope["tenant_id"]
    limit = scope["limit"]
    for channel in ("local", "platform"):
        if channel == "local" and local_rows is not None:
            continue
        batch = []
        overflow = False
        try:
            if channel == "local":
                for aid in dict.fromkeys(link["local"]["asset_id"] for link in links):
                    async with service.transaction(
                        UUID(tenant), readonly=True
                    ) as store:
                        page = await read_local(store, aid, cutoff, limit - len(batch))
                    if not scope.get("include_title"):
                        for finding in page:
                            finding.pop("title", None)
                    batch.extend(page)
                    if len(batch) > limit:
                        overflow = True
                        break
            else:
                pid = links[0]["platform"]["platform_asset_id"]
                cursor = None
                while True:
                    page, after = await asset_platform.read_registered(
                        tenant, pid, cutoff, cursor
                    )
                    for row in page:
                        if not any(
                            all(
                                row.get(k) == link["platform"].get(k)
                                for k in (
                                    "instance",
                                    "platform_asset_id",
                                    "source",
                                    "link_id",
                                )
                            )
                            for link in links
                        ):
                            overflow = True
                            continue
                        batch.append(row)
                    if not after:
                        break
                    if len(batch) >= limit or after == cursor or not page:
                        overflow = True
                        break
                    cursor = after
            sources[channel] = (
                "partial"
                if overflow or len(batch) > limit
                else "completed"
                if batch
                else "empty"
            )
        except TimeoutError:
            sources[channel] = "unknown"
        except Exception:  # noqa: BLE001 - isolate adapter failures
            sources[channel] = "failed"
        rows.extend(dict(r, channel=channel) for r in batch[:limit])
    return rows


def scan_skip_reason(scope, target):
    if not scope["scan_enabled"] or not scope["scan_window_seconds"]:
        return "disabled"
    if target["object_type"] != "ip":
        return "missing_address"
    try:
        ip_address(target["normalized_value"])
    except ValueError:
        return "missing_address"
    port = target["port"]
    if not target["protocol"] or not str(port).isdigit() or not 0 < int(port) <= 65535:
        return "missing_service"
    start, end = time_of(target["observed_from"]), time_of(target["observed_to"])
    if not start or not end or not start <= end <= time_of(scope["as_of"]):
        return "invalid_observation"
    return None


def match_scan(target, page, scope):
    window = timedelta(seconds=scope["scan_window_seconds"])
    earliest = time_of(target["observed_from"]) - window
    latest = time_of(target["observed_to"]) + window
    cutoff = time_of(scope["as_of"])
    address = ip_address(target["normalized_value"])
    matches = []
    for row in page:
        if (
            row["instance"] != scope["instance"]
            or ip_address(row["target_ip"]) != address
            or not row.get("observation_id")
            or ip_address(row["ip_address"]) != address
            or str(row["port"]) != str(target["port"])
            or row["protocol"].lower() != target["protocol"].lower()
            or (
                target.get("service")
                and str(row.get("service")).lower() != target["service"].lower()
            )
        ):
            continue
        start, first, last, end = (
            time_of(row.get(k))
            for k in (
                "started_at",
                "first_observed_at",
                "last_observed_at",
                "completed_at",
            )
        )
        if last and not earliest <= last <= latest:
            continue
        if (
            not (
                start
                and first
                and last
                and end
                and start <= first <= last <= end <= cutoff
            )
            or row.get("asset_id")
            or row.get("observation_asset_id")
        ):
            reason = "ambiguous"
        elif (
            not row["coverage_complete"]
            or row["target_status"] != "succeeded"
            or row["run_status"] != "succeeded"
        ):
            reason = "partial"
        elif row.get("id"):
            observed = time_of(row["observed_at"])
            reason = (
                "matched"
                if observed
                and start <= observed <= end
                and earliest <= observed <= latest
                else "ambiguous"
            )
        else:
            reason = "partial" if row.get("finding_count") else "covered_empty"
        matches.append(dict(row, match_reason=reason))
    candidates = {
        m[k]
        for m in matches
        for k in ("candidate_id", "observation_candidate_id")
        if m.get(k)
    }
    if len(candidates) > 1 or any(
        len({m[k] for m in matches if m.get(k)}) > 1
        for k in ("service_fingerprint", "service", "product")
    ):
        for match in matches:
            match["match_reason"] = "ambiguous"
    return matches


async def read_unregistered(scope, target):
    reason = scan_skip_reason(scope, target)
    if reason:
        return "not_queried", {"reason": reason}, []
    rows = []
    cursor = None
    limit = scope["limit"]
    while True:
        page, after = await asset_platform.read_scans(
            scope["tenant_id"], target, time_of(scope["as_of"]), cursor
        )
        rows.extend(page)
        if not after or len(rows) >= limit or not page or after == cursor:
            break
        cursor = after
    incomplete = bool(after or len(rows) > limit)
    matches = match_scan(target, rows[:limit], scope)
    states = {m["match_reason"] for m in matches}
    if "ambiguous" in states:
        state = "ambiguous"
    elif incomplete or "partial" in states:
        state = "partial"
    elif "matched" in states:
        state = "completed"
    elif matches:
        state = "covered_empty"
    else:
        state = "not_covered" if rows else "empty"
    coverage = {
        "truncated": incomplete,
        "observations": [
            {
                k: m.get(k)
                for k in (
                    "run_id",
                    "task_id",
                    "run_target_id",
                    "observation_id",
                    "coverage_complete",
                    "match_reason",
                    "last_observed_at",
                    "evidence_hash",
                )
            }
            for m in matches
        ],
    }
    findings = [
        dict(m, channel="scan", source_finding_key=m["platform_rule_id"])
        for m in matches
        if m.get("id")
    ]
    if incomplete or state == "ambiguous":
        for finding in findings:
            finding["match_reason"] = state
    return state, coverage, classify_findings(scope, target, [], findings)


async def collect(service, prepared, *, deadline=None):
    results = []
    for intent in prepared:
        if intent["replay"]:
            results.append(intent)
            continue
        scope, target = intent["scope"], intent["target"]
        sources = {
            "identity": scope["unavailable"] or "not_queried",
            "local": "not_queried",
            "platform": "not_queried",
        }
        result = dict(
            intent,
            sources=sources,
            links=[],
            refs=[],
            mapping_status="unavailable",
            identities=[],
        )
        results.append(result)
        if not scope["limit"] or len(results) > scope["limit"]:
            sources["identity"] = "omitted"
            continue
        local_rows = None
        try:
            async with asyncio.timeout_at(deadline):
                local_rows = await independent_local(service, scope, target, result)
        except TimeoutError:
            sources["local"] = "unknown"
        except Exception:  # noqa: BLE001 - independent inventory failure
            sources["local"] = "failed"
        if scope["unavailable"]:
            continue
        try:
            async with asyncio.timeout_at(deadline):
                identities = await asset_platform.read_identity(
                    scope["tenant_id"], target, time_of(scope["as_of"])
                )
                result["identities"] = identities
                sources["identity"] = "completed" if identities else "empty"
                status, links = resolve_target(scope, target, identities)
                result.update(mapping_status=status, links=links)
                if links:
                    rows = await read_findings(
                        service, scope, links, sources, local_rows
                    )
                    result["refs"] = classify_findings(scope, target, links, rows)
                elif status == "unregistered":
                    sources["scans"] = "not_queried"
                    (
                        sources["scans"],
                        result["scan_coverage"],
                        result["refs"],
                    ) = await read_unregistered(scope, target)
        except Exception as exc:  # noqa: BLE001 - isolate adapter failures
            state = (
                "unknown"
                if isinstance(exc, TimeoutError)
                else "disabled"
                if isinstance(exc, NotImplementedError)
                else "failed"
            )
            if "scans" in sources:
                sources["scans"] = "not_queried" if state == "disabled" else state
                result["scan_coverage"] = {
                    "reason": "outside_scope" if state == "disabled" else state
                }
                continue
            for k, status in sources.items():
                if status == "not_queried":
                    sources[k] = state
                    break
    return results


async def current(store, scope):
    if scope["tenant_id"] != str(store.tenant_id):
        raise StoreError("asset_scope_mismatch")
    if policy(store.tenant_id).get("digest") != scope["profile_digest"]:
        return "configuration_changed"
    valid = (
        await store.db.execute(
            text("""
        SELECT NOT EXISTS (
         SELECT FROM jsonb_each_text(CAST(:members AS jsonb)) m
         LEFT JOIN socai2.alerts a ON a.tenant_id=:tenant AND a.id=CAST(m.key AS uuid)
          WHERE a.latest_material_id IS DISTINCT FROM CAST(m.value AS uuid))
        AND (:kind='alert' OR EXISTS(SELECT FROM socai2.cases c WHERE c.tenant_id=:tenant
               AND c.id=:subject AND c.scope_revision=:revision))"""),
            {
                "tenant": store.tenant_id,
                "members": json.dumps(scope["members"]),
                "kind": scope["subject_kind"],
                "subject": UUID(scope["subject_id"]),
                "revision": scope["scope_revision"],
            },
        )
    ).scalar_one()
    return None if valid else "version_changed"


async def save_finding_refs(store, result):
    scope = result["scope"]
    params = {
        "tenant": store.tenant_id,
        "id": UUID(result["query_id"]),
        "run": UUID(scope["run_id"]),
        "step": UUID(scope["step_id"]),
    }
    row = (
        await store.db.execute(
            text("""
       SELECT q.input_digest,q.receipt,r.input_artifact_id,s.input_artifact_id request_id
       FROM socai2.asset_finding_queries q
       JOIN socai2.run_steps s ON (s.tenant_id,s.run_id,s.id)=(q.tenant_id,q.run_id,q.step_id)
       JOIN socai2.runs r ON (r.tenant_id,r.id)=(q.tenant_id,q.run_id)
       WHERE q.tenant_id=:tenant AND q.id=:id AND q.run_id=:run AND q.step_id=:step
       FOR UPDATE OF r,s,q"""),
            params,
        )
    ).one_or_none()
    if (
        not row
        or row.input_digest != digest([scope, result["target"]])
        or str(row.input_artifact_id) != scope["input_artifact_id"]
        or str(row.request_id) != scope["request_id"]
    ):
        raise StoreError("asset_input_conflict")
    if row.receipt is not None or result["replay"]:
        return result["query_id"]
    receipt = {k: result[k] for k in ("mapping_status", "sources", "identities")}
    if "local_identity" in result:
        receipt["local_identity"] = result["local_identity"]
    if "scan_coverage" in result:
        receipt["scan_coverage"] = result["scan_coverage"]
    receipt["invalidated"] = await current(store, scope)
    for link in result["links"]:
        local, platform = link["local"], link["platform"]
        since = max(time_of(r["valid_from"]) for r in (local, platform))
        until = min(
            (time_of(r["valid_to"]) for r in (local, platform) if r.get("valid_to")),
            default=None,
        )
        await store.db.execute(
            text("""
          INSERT INTO socai2.asset_identity_links
            (tenant_id,query_id,target_ref,local_asset_id,instance,platform_asset_id,valid_from,valid_to,evidence,digest)
          VALUES (:tenant,:id,:target,:local,:instance,:platform,:since,:until,CAST(:evidence AS jsonb),:digest)
          ON CONFLICT DO NOTHING"""),
            dict(
                params,
                target=result["target"]["target_ref"],
                local=UUID(local["asset_id"]),
                instance=platform["instance"],
                platform=platform["platform_asset_id"],
                since=since,
                until=until,
                evidence=json.dumps(link),
                digest=digest(link),
            ),
        )
    for ref in result["refs"]:
        await store.db.execute(
            text("""
          INSERT INTO socai2.asset_finding_refs
           (tenant_id,id,query_id,finding_key,snapshot_digest,snapshot,evidence_refs,observed_at,severity,applicability)
          VALUES (:tenant,:ref,:id,:key,:digest,CAST(:snapshot AS jsonb),CAST(:refs AS jsonb),:observed,:severity,:state)"""),
            dict(
                params,
                ref=UUID(ref["ref_id"]),
                key=ref["finding_key"],
                digest=ref["snapshot_digest"],
                snapshot=json.dumps(ref["snapshot"]),
                refs=json.dumps(ref["evidence_refs"]),
                observed=time_of(ref["observed_at"]),
                severity=ref["severity"],
                state=ref["applicability"],
            ),
        )
    await store.db.execute(
        text("""
       UPDATE socai2.asset_finding_queries SET receipt=CAST(:receipt AS jsonb),completed_at=clock_timestamp()
         WHERE tenant_id=:tenant AND id=:id"""),
        dict(params, receipt=json.dumps(receipt)),
    )
    return result["query_id"]


def model_findings(basis):
    items = []
    for query in basis["queries"]:
        if query.get("invalidated"):
            continue
        t = query["target"]
        for ref in query["refs"]:
            if ref["applicability"] != "valid":
                continue
            row = ref["snapshot"][0]
            if any(
                t.get(k) is not None and str(t[k]).lower() != str(row.get(k)).lower()
                for k in ("protocol", "port")
            ):
                continue
            items.append(
                {
                    k: v
                    for k, v in {
                        "target": t["normalized_value"],
                        "role": t["role"],
                        "component": row.get("component"),
                        "protocol": row.get("protocol"),
                        "port": row.get("port"),
                        "severity": ref["severity"],
                        "observed_at": ref["observed_at"],
                        "basis": "未登记目标的已有服务扫描发现，仅说明潜在影响"
                        if row["channel"] == "scan"
                        else "本地登记资产已有发现，未核实平台关联，仅说明潜在影响"
                        if row["channel"] == "local" and not query["links"]
                        else "登记资产已有发现，仅说明潜在影响",
                    }.items()
                    if v is not None
                }
            )
    return items


async def read_basis(store, run_id, step_id):
    rows = (
        await store.db.execute(
            text("""
      SELECT q.id,q.scope,q.target,q.receipt,q.queried_at,q.completed_at,
        ARRAY(SELECT l.evidence FROM socai2.asset_identity_links l WHERE (l.tenant_id,l.query_id)=(q.tenant_id,q.id)
              ORDER BY l.digest) links,
        ARRAY(SELECT jsonb_build_object('ref_id',f.id,'finding_key',f.finding_key,'observed_at',f.observed_at,
              'severity',f.severity,'applicability',f.applicability,'snapshot_digest',f.snapshot_digest,
              'evidence_refs',f.evidence_refs,'snapshot',f.snapshot)
              FROM socai2.asset_finding_refs f WHERE (f.tenant_id,f.query_id)=(q.tenant_id,q.id)
              ORDER BY f.finding_key) refs
        FROM socai2.asset_finding_queries q WHERE q.tenant_id=:tenant AND q.run_id=:run AND q.step_id=:step
        ORDER BY q.target_ref"""),
            {
                "tenant": store.tenant_id,
                "run": UUID(str(run_id)),
                "step": UUID(str(step_id)),
            },
        )
    ).all()
    basis = {"queries": [], "findings": [], "gaps": [], "model_alert_ids": []}
    for row in rows:
        q = {
            "query_id": str(row.id),
            "scope": row.scope,
            "target": row.target,
            "links": row.links,
            "refs": row.refs,
            "queried_at": row.queried_at.isoformat(),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        }
        q.update(row.receipt or {"mapping_status": "pending", "sources": {}})
        basis["queries"].append(q)
        valid = [
            r
            for r in row.refs
            if r["applicability"] == "valid" and not q.get("invalidated")
        ]
        channels = (
            ("identity", "scans")
            if q["mapping_status"] == "unregistered"
            else q["sources"]
        )
        if not valid or any(
            q["sources"][k] not in ("completed", "empty") for k in channels
        ):
            basis["gaps"].append(
                {
                    "query_id": str(row.id),
                    "mapping_status": q["mapping_status"],
                    "sources": q["sources"],
                    "reason": q.get("invalidated")
                    or q.get("scan_coverage", {}).get("reason")
                    or (
                        q["sources"].get("scans")
                        if q["sources"].get("scans") != "completed"
                        else None
                    )
                    or ("partial" if valid else "no_valid_findings"),
                }
            )
        for r in valid:
            basis["findings"].append(
                dict(
                    {k: v for k, v in r.items() if k != "snapshot"},
                    query_id=str(row.id),
                    target_ref=row.target["target_ref"],
                    mapping_status=q["mapping_status"],
                )
            )
        owners = sorted({m["alert_id"] for m in row.target["members"]})
        basis["model_alert_ids"].extend(
            [owners] * len(model_findings({"queries": [q]}))
        )
    basis["model_items"] = model_findings(basis)
    return basis


async def read_risk_inputs(store, scope):
    basis = await read_basis(store, scope["run_id"], scope["step_id"])
    if not basis["queries"] or any(q["scope"] != scope for q in basis["queries"]):
        raise StoreError("asset_scope_mismatch")
    reason = await current(store, scope)
    if reason:
        return {"findings": [], "gaps": [{"reason": reason}]}
    return {k: basis[k] for k in ("findings", "gaps")}


async def finish(store, results):
    for result in results:
        await save_finding_refs(store, result)
    scope = results[0]["scope"]
    return await read_basis(store, scope["run_id"], scope["step_id"])


async def enrich(service, tenant, run, step, source, rows, truncated, limit, deadline):
    async with service.transaction(tenant) as store:
        if not (
            await store.db.execute(
                text("SELECT to_regclass('socai2.asset_finding_queries') IS NOT NULL")
            )
        ).scalar_one():
            return []
        prepared = await prepare(
            store, run, step, source, rows, limit=limit, truncated=truncated
        )
    return await collect(service, prepared, deadline=deadline)
