"""Freeze read-only inventory background separately from plan observations."""

import json
from ipaddress import ip_address

from sqlalchemy import text

from . import asset_context
from .baseline_enrichment_sources import QUERIES
from .baseline_store import digest
from .case_allocation_policy import CaseAllocationPolicy
from .case_preparation_contracts import PlanAssetBackground
from .lake_queries import stamp


def _targets(scope, evidence, now):
    targets = {}
    observed = set()

    def add(value, role, start, end, namespace=None, protocol=None, port=None):
        if not isinstance(value, str) or not value.strip() or end < start:
            return
        try:
            kind, value = "ip", str(ip_address(value))
        except ValueError:
            kind, value = "host", value.lower().removesuffix(".")
        key = (value, role, protocol, port)
        if namespace is None and key in observed:
            return
        if namespace is not None:
            observed.add(key)
        target = {
            "normalized_value": value,
            "object_key": digest([kind, value]),
            "object_type": kind,
            "namespace": namespace,
            "role": role,
            "protocol": protocol,
            "port": port,
            "observed_from": start.isoformat(),
            "observed_to": end.isoformat(),
        }
        ref = digest(target)
        targets[ref] = dict(target, target_ref=ref, local_assets=[])

    for item in (*evidence["alerts"], *evidence["logs"]):
        obs = item["observations"]
        when = stamp(obs["event_time"])
        if when > now:
            continue
        namespace = item.get("source_namespace") or item.get("record_ref", {}).get(
            "source_namespace"
        )
        for attr in ("device.ip", "device.hostname", "device.name"):
            add(obs.get(attr), "device", when, when, namespace)
        for role in ("src_endpoint", "dst_endpoint"):
            add(
                obs.get(role + ".ip"),
                role,
                when,
                when,
                namespace,
                obs.get("connection_info.protocol_name"),
                obs.get(role + ".port"),
            )

    # A supplied address is only a lookup key. No observation or source domain is invented.
    end = min(scope.time_to, now)
    for obj in (scope.object, *scope.additional_objects):
        if obj.address:
            add(obj.address, "device", scope.time_from, end)
        if obj.kind == "connection":
            for side in ("src", "dst"):
                add(
                    str(getattr(obj, side + "_ip")),
                    side + "_endpoint",
                    scope.time_from,
                    end,
                    protocol=obj.protocol,
                    port=getattr(obj, side + "_port"),
                )
    return list(targets.values())


def _view(result):
    target, status = result["target"], result["mapping_status"]
    gaps = []
    if target["namespace"] is None:
        gaps.append("仅按指定地址和时段查询，缺少对应观察和来源域")
    if status not in ("matched", "unregistered"):
        gaps.append(
            {
                "conflict": "登记身份冲突",
                "platform_only": "未核实本地资产与平台身份关联",
                "unproven": "无法核实登记身份或有效期",
            }.get(status, "资产身份来源不可用")
        )
    elif status == "unregistered" and result["sources"]["scans"] != "completed":
        gaps.append("未取得完整的既有扫描发现，请核对服务和覆盖范围")
    elif status == "matched" and any(
        result["sources"][s] not in ("completed", "empty")
        for s in ("local", "platform")
    ):
        gaps.append("部分已有漏洞来源未能完整读取")
    findings = []
    for ref in result["refs"]:
        if ref["applicability"] != "valid":
            continue
        row = ref["snapshot"][0]
        findings.append(
            {
                "ref_id": ref["ref_id"],
                "observed_at": ref["observed_at"],
                "severity": ref["severity"],
                "component": row.get("component"),
                "protocol": row.get("protocol"),
                "port": row.get("port"),
                "title": row.get("title"),
                "basis": "未登记目标的已有服务扫描发现，仅说明潜在影响"
                if row["channel"] == "scan"
                else "本地登记资产已有发现，未核实平台关联，仅说明潜在影响"
                if row["channel"] == "local" and not result["links"]
                else "登记资产已有发现，仅说明潜在影响",
            }
        )
    if result["refs"] and not findings:
        gaps.append("已有发现均不适用于该对象、服务或时点")
    return PlanAssetBackground(
        target=target["normalized_value"],
        role=target["role"],
        as_of=target["observed_to"],
        mapping_status=status,
        sources=result["sources"],
        findings=findings,
        gaps=gaps,
    ).model_dump(mode="json")


async def collect_background(service, tenant, scope, evidence):
    limit = CaseAllocationPolicy.load().default_limit
    profile = asset_context.policy(tenant)
    async with service.transaction(tenant, readonly=True) as store:
        targets = _targets(scope, evidence, await store.now())
        if not targets:
            return [], "not_queried"
        selected = targets[:limit]
        keys = [
            {
                "object_key": t["object_key"],
                "namespace": t["namespace"],
                "object_type": t["object_type"],
                "value": t["normalized_value"],
            }
            for t in selected
        ]
        params = {
            "tenant": tenant,
            "keys": json.dumps(list({digest(k): k for k in keys}.values())),
            "fetch_limit": limit + 1,
        }
        rows = (await store.db.scalars(text(QUERIES["assets"]), params)).all()
        asset_context.attach_local_assets(selected, rows[:limit])
    query = {
        "tenant_id": str(tenant),
        "instance": profile.get("instance"),
        "profile_digest": profile.get("digest"),
        "max_age_seconds": profile.get("finding_ttl_seconds"),
        "limit": limit,
        "truncated": len(rows) > limit,
        "unavailable": profile.get("reason"),
        "scan_enabled": profile.get("scan_enabled", False),
        "scan_window_seconds": profile.get("scan_window_seconds"),
        "scan_namespaces": profile.get("scan_namespaces"),
        "registration_complete": profile.get("registration_complete", False),
        "include_title": True,
    }
    results = await asset_context.collect(
        service,
        [
            {
                "replay": False,
                "scope": dict(
                    query,
                    as_of=t["observed_to"],
                    registration_complete=bool(
                        t["namespace"] and query["registration_complete"]
                    ),
                ),
                "target": t,
            }
            for t in selected
        ],
    )
    items = [_view(r) for r in results]
    evidence["asset_basis"] = results
    if all(
        item["mapping_status"] == "unavailable"
        and item["sources"]["local"] == "not_queried"
        for item in items
    ):
        return items, "unavailable"
    if len(targets) > limit or any(item["gaps"] for item in items):
        return items, "partial"
    return items, "matched" if any(item["findings"] for item in items) else "empty"
