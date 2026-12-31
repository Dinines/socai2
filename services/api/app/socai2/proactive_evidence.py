"""Read-only collection for an analyst's object and time window, independent of membership."""

import json
import logging
from ipaddress import ip_address
from uuid import uuid4

import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from . import knowledge_config, knowledge_source
from .baseline_model_view import blocked
from .baseline_optional_sources import SourceUnavailable
from .baseline_store import StoreError
from .case_allocation_policy import CaseAllocationPolicy
from .knowledge_applicability import normalize
from .lake_queries import LakeQueries, active_profile, record_ref
from .lake_query_contracts import LakeReadError, LakeSearch, LakeSelector
from .model_errors import INPUT_CONTRACT_REJECTED
from .proactive_assets import collect_background

log = logging.getLogger(__name__)
_PROCESSES = (
    "process",
    "actor.process",
    "parent_process",
    "target_process",
    "process.parent_process",
    "actor.process.parent_process",
)
_ALGORITHMS = {1: "md5", 2: "sha1", 3: "sha256", 4: "sha512", 8: "sha224", 9: "sha384"}


_USERS = ("actor.user", "user", "src_endpoint.user", "dst_endpoint.user", "target_user")
_FILES = ("file", *(p + ".file" for p in _PROCESSES))
_FINGERPRINTS = ("hashes", "fingerprints")
_HASH_OWNERS = frozenset((*_FILES, *_PROCESSES))
_CONTEXT = (
    *(f"{process}.{field}" for process in _PROCESSES
      for field in ("name", "uid", "pid", "cmd_line")),
    "activity_id",
    "activity.action",
    "activity_name",
    "action",
    "status",
    "status_id",
    "device.uid",
    "device.hostname",
    "device.ip",
    "session.uid",
)
_MODEL_FIELDS = {
    "event_time", *_CONTEXT, "device.name",
    "src_endpoint.ip", "src_endpoint.port", "dst_endpoint.ip", "dst_endpoint.port",
    "connection_info.protocol_name",
    *(p + ".path" for p in _FILES),
    *(f"{p}.{field}" for p in _USERS for field in ("domain", "name", "uid")),
}


def _fingerprint_path(key):
    owner, _, leaf = key.removesuffix(".value").rpartition(".")
    field, bracket, ordinal = leaf.partition("[")
    return (key.endswith(".value") and owner in _HASH_OWNERS and field in _FINGERPRINTS
            and bool(bracket) and ordinal.endswith("]") and ordinal[:-1].isascii()
            and ordinal[:-1].isdecimal())


def model_observations(observations):
    """Project selected facts only. Preserve the full observation index for reports."""
    result = {}
    for ref, row in observations.items():
        facts = {}
        for key, value in row.items():
            if key == "objects":  # Incident opening uses typed objects instead of paths.
                facts[key] = [
                    {k: obj[k] for k in ("type", "role", "value") if k in obj}
                    for obj in value
                ]
            elif key == "activity_id":
                # Activity codes are class-local source labels. Preserve their
                # context without passing an OCSF envelope or making a claim.
                if type(value) is int:
                    label = {"code": value}
                    if type(row.get("class_uid")) is int:
                        label["event_class"] = row["class_uid"]
                    facts["source_activity_label"] = label
            elif key in _MODEL_FIELDS or _fingerprint_path(key):
                facts[key] = value
        result[ref] = facts
    # Check individual strings before JSON escaping can obscure embedded logs.
    if blocked(result):
        raise StoreError(INPUT_CONTRACT_REJECTED, 422)
    return result


def _get(record, path):
    for part in path.split("."):
        if not isinstance(record, dict):
            return None
        record = record.get(part)
    return record


def _fingerprints(file, path, obj):
    if obj.hash_value is None:
        return []
    algorithm = obj.hash_algorithm.lower().replace("-", "")
    out = []
    for key in _FINGERPRINTS:
        entries = file.get(key)
        if not isinstance(entries, list):
            continue
        for i, item in enumerate(entries):
            if not isinstance(item, dict):
                continue
            named = str(item.get("algorithm", "")).lower().replace("-", "")
            coded = _ALGORITHMS.get(item.get("algorithm_id"))
            if (named or coded) != algorithm or (
                "algorithm_id" in item and coded != algorithm
            ):
                continue
            value = item.get("value")
            if isinstance(value, str) and value.lower() == obj.hash_value.lower():
                out.append(f"{path}.{key}[{i}].value")
    return out


def match(record, obj):
    """Return only observed field paths that meet the complete identity of a seed."""

    def get(key):
        return _get(record, key)

    device = get("device.uid")
    if obj.device_id and device != obj.device_id:
        return []
    if obj.kind == "asset":
        fields = ["device.uid"] if obj.device_id else []
        if obj.address:
            paths = [
                k
                for k in ("device.ip", "device.hostname", "device.name")
                if get(k) == obj.address
            ]
            if not paths:
                return []
            fields.extend(paths)
        return fields
    if obj.kind == "account":
        paths = []
        for prefix in _USERS:
            if get(prefix + ".domain") != obj.domain:
                continue
            for field in ("name", "uid"):
                if get(prefix + "." + field) == obj.account:
                    paths.extend([prefix + ".domain", prefix + "." + field])
        return paths
    if obj.kind == "process":
        return [p + ".uid" for p in _PROCESSES if get(p + ".uid") == obj.instance_id]
    if obj.kind == "file":
        paths = []
        for path in _FILES:
            file = get(path)
            if not isinstance(file, dict) or (
                obj.path and file.get("path") != obj.path
            ):
                continue
            hashes = _fingerprints(file, path, obj)
            if obj.hash_value and not hashes:
                continue
            if obj.path:
                paths.append(path + ".path")
            paths.extend(hashes)
        return paths
    expected = {
        "src_endpoint.ip": obj.src_ip,
        "dst_endpoint.ip": obj.dst_ip,
        "src_endpoint.port": obj.src_port,
        "dst_endpoint.port": obj.dst_port,
        "connection_info.protocol_name": obj.protocol,
    }
    for key, value in expected.items():
        found = get(key)
        if key.endswith(".ip"):
            try:
                found = ip_address(found)
            except ValueError:
                return []
        if key.endswith(".protocol_name") and isinstance(found, str):
            found, value = found.casefold(), value.casefold()
        if found != value:
            return []
    return list(expected)


def _scope_paths(record, scope):
    # Several approved objects can match the same observation.
    return list(
        dict.fromkeys(
            path
            for obj in (scope.object, *scope.additional_objects)
            for path in match(record, obj)
        )
    )


def _observation(record, paths, occurred):
    view = {"event_time": occurred}
    # Keep process fingerprints attached to their own observed process.
    # A process hash is not an independent file match.
    for process in _PROCESSES:
        for field in _FINGERPRINTS:
            entries = _get(record, f"{process}.{field}")
            if not isinstance(entries, list):
                continue
            for index, entry in enumerate(entries):
                value = entry.get("value") if isinstance(entry, dict) else None
                if isinstance(value, str) and value.strip():
                    view[f"{process}.{field}[{index}].value"] = value
    for key in dict.fromkeys(
        [
            *paths,
            "class_uid",
            *_CONTEXT,
        ]
    ):
        if "[" in key:
            prefix, suffix = key.split("[", 1)
            value = _get(record, prefix)[int(suffix.split("]")[0])]["value"]
        else:
            value = _get(record, key)
        if isinstance(value, (str, int, float, bool)) and value != "":
            view[key] = value
    return view


async def _logs(tenant, scope, lake, *, still_current=None):
    lake = lake or LakeQueries(active_profile())
    sources = [
        s
        for s in lake.profile.scopes
        if s["tenant_id"] == str(tenant) and s["mapping_version"]
    ]
    if not sources:
        return [], "unavailable"
    obj, found = scope.object, []
    selector = None
    if obj.kind == "connection":
        selector = LakeSelector(role="source", kind="ip", value=str(obj.src_ip))
    elif obj.address:
        try:
            ip_address(obj.address)
            selector = LakeSelector(role="device", kind="ip", value=obj.address)
        except ValueError:
            pass
    partial = False
    for src in sources:
        if still_current and not await still_current():
            return [], "not_queried"
        query = LakeSearch(
            source_namespace=src["source_namespace"],
            mapping_version=src["mapping_version"],
            time_basis="event",
            start=scope.time_from,
            end=scope.time_to,
            selector=None if scope.additional_objects else selector,
        )
        try:
            rows = await lake.evidence(tenant, query)
        except (LakeReadError, TimeoutError):
            if len(sources) == 1:
                raise
            partial = True
            continue
        limit = lake.profile.default_page_size
        partial |= len(rows) > limit
        for row in rows[:limit]:
            try:
                record = json.loads(row["ocsf_json"])
            except (TypeError, ValueError):
                partial = True
                continue
            paths = _scope_paths(record, scope)
            if paths:
                ref = record_ref(row)
                found.append(
                    {
                        "record_ref": ref,
                        "paths": paths,
                        "observations": {
                            **_observation(record, paths, ref["event_time"]),
                            "class_uid": ref["class_uid"],
                        },
                    }
                )
    return found, "partial" if partial else "matched" if found else "empty"


# Use the actual material, including unindexed origins. Stream only the time window,
# never the raw text, detector description or enrichment fields.
_ALERTS = text("""
    SELECT a.id,a.latest_material_id,a.event_time,a.source_namespace,
           m.ocsf_json,m.raw_json->'raw_event' AS raw_event
      FROM socai2.alerts a JOIN socai2.alert_materials m
        ON m.tenant_id=a.tenant_id AND m.alert_id=a.id AND m.id=a.latest_material_id
     WHERE a.tenant_id=:tenant AND a.event_time>=:start AND a.event_time<:end
     ORDER BY a.event_time DESC,a.id
""")


async def _alerts(service, tenant, scope, logs):
    sessions = {}
    for item in logs:
        obs, ref = item["observations"], item["record_ref"]
        if obs.get("device.uid") and obs.get("session.uid"):
            key = (ref["source_namespace"], obs["device.uid"], obs["session.uid"])
            sessions.setdefault(key, []).append(ref["event_id"])
    hits = []
    policy = CaseAllocationPolicy.load()
    async with service.transaction(tenant, readonly=True) as store:
        stream = await store.db.stream(
            _ALERTS.execution_options(yield_per=policy.source_page_size),
            {"tenant": tenant, "start": scope.time_from, "end": scope.time_to},
        )
        async for row in stream.mappings():
            record, prefix = row["ocsf_json"], "$.ocsf_json."
            if not isinstance(record, dict):
                record, prefix = row["raw_event"], "$.raw_json.raw_event."
            if not isinstance(record, dict):
                continue
            paths = _scope_paths(record, scope)
            identity = (
                row["source_namespace"],
                _get(record, "device.uid"),
                _get(record, "session.uid"),
            )
            via = (
                sessions.get(identity, [])
                if sessions and all(isinstance(v, str) for v in identity)
                else []
            )
            if via:
                paths.extend(["device.uid", "session.uid"])
            if not paths:
                continue
            if len(hits) == policy.max_limit:
                return hits, "partial"
            when = row["event_time"].isoformat()
            hits.append(
                {
                    "alert_id": str(row["id"]),
                    "material_id": str(row["latest_material_id"]),
                    "event_time": when,
                    "source_namespace": row["source_namespace"],
                    "linked_log_ids": via,
                    "paths": list(dict.fromkeys(prefix + p for p in paths)),
                    "observations": _observation(record, paths, when),
                }
            )
    return hits, "matched" if hits else "empty"


def _record_guidance(evidence, metadata, observed=None):
    # One selector per preparation. Keep the receipt separate from model input.
    if not metadata or not metadata.get("queries"):
        return
    query = metadata["queries"][0]
    evidence["guidance_query"] = {
        "id": str(uuid4()),
        "purpose": query["purpose"],
        "channel": metadata["retrieval_method"],
        "observed_at": observed.isoformat() if observed else None,
        "status": query.get("outcome") or query["state"],
        "returned_rows": query.get("returned_rows"),
        "profile_sha256": metadata["profile_sha256"],
    }


async def _guidance(service, tenant, scope, evidence):
    if not knowledge_config.configured():
        return [], "not_queried"
    profile, fingerprint = knowledge_config.load()
    purpose = profile.purposes["investigation_guidance"]
    # Reuse the KB's applicability checks without inventing a member for an object-only case.
    facets = {}
    for name, facet in profile.applicability.facets.items():
        values = {
            value
            for source in ("alerts", "logs")
            for item in evidence[source]
            for path in facet.paths
            if (
                value := normalize(
                    item["observations"].get(path.removeprefix("$.ocsf_json.")), facet
                )
            )
        }
        if values:
            facets[name] = sorted(values)
    kinds = dict.fromkeys(o.kind for o in (scope.object, *scope.additional_objects))
    topic = (
        " ".join(kinds)
        + " "
        + scope.goal
        + " "
        + " ".join(
            term
            for name, terms in facets.items()
            if profile.applicability.facets[name].topic
            for term in terms
        )
    )
    question = purpose.template.replace("{topic}", topic)
    if len(question) > profile.topics.max_query_characters:
        return [], "not_queried"
    key = {
        "purpose": "investigation_guidance",
        "object_key": "knowledge:proactive:guidance",
        "object_type": "knowledge_topic",
        "namespace": "case",
        "purpose_label": purpose.label,
        "value": question,
        "use": purpose.use,
        "alert_ids": [],
        "source_paths": [],
        "facets": facets,
        "filters": {"doc_kinds": purpose.doc_kinds, "tag": purpose.tag},
        "limit": purpose.limit,
        "score_threshold": purpose.score_threshold,
        "profile_sha256": fingerprint,
        "candidate_limit": purpose.candidate_limit,
        "keyword_terms": [scope.goal],
        "ioc_tags": [],
    }
    try:
        rows, observed, metadata = await knowledge_source.query(
            service, tenant, {"parameters": {"selectors": [key]}}
        )
    except (SourceUnavailable, SQLAlchemyError, httpx.TransportError) as exc:
        _record_guidance(evidence, getattr(exc, "metadata", None))
        raise
    _record_guidance(evidence, metadata, observed)
    return [
        {
            **{k: r[k] for k in ("record_id", "purpose", "content_sha256")},
            "title": r["record"].get("title"),
            "content": r["record"].get("content"),
        }
        for r in rows
    ], ("matched" if rows else "empty")


async def collect(
    service, tenant_id, scope, *, lake=None, still_current=None, observations_only=False
):
    """One independent receipt per source. A missing source never erases the others."""
    result = {"sources": {}, "gaps": []}
    sources = [
        ("logs", "日志"),
        ("alerts", "告警"),
    ]
    if not observations_only:
        sources.extend([
            ("knowledge", "调查知识"),
            ("asset_background", "资产及已有漏洞背景"),
        ])
    for name, label in sources:
        if still_current and not await still_current():
            return None
        try:
            if name == "logs":
                rows, state = await _logs(tenant_id, scope, lake, still_current=still_current)
            elif name == "alerts":
                rows, state = await _alerts(service, tenant_id, scope, result["logs"])
            elif name == "asset_background":
                rows, state = await collect_background(service, tenant_id, scope, result)
            else:
                rows, state = await _guidance(service, tenant_id, scope, result)
        except LakeReadError as exc:
            rows, state = [], "unavailable" if exc.state == "unavailable" else "failed"
        except (
            StoreError,
            SourceUnavailable,
            SQLAlchemyError,
            httpx.HTTPError,
            OSError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            log.warning(
                "proactive_collection_failed source=%s type=%s",
                name,
                type(exc).__name__,
            )
            rows, state = [], "failed"
        result[name] = rows
        result["sources"][name] = state
        if state in ("failed", "unavailable", "partial", "not_queried"):
            detail = {
                "failed": "查询失败",
                "unavailable": "来源不可用",
                "partial": "仅核对了部分记录",
                "not_queried": "未查询",
            }[state]
            result["gaps"].append(label + detail)
    return result
