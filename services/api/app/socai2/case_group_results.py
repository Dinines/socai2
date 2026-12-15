"""Compare activity outcomes in a grouped synthesis, without adding evidence."""

from collections import defaultdict

from .baseline_store import digest, encoded
from .investigation_activity import ActivityPolicy
from .investigation_activity_store import capture_activity


async def frozen_results(store, case_id, run_id, index):
    """C1 alone defines membership and material versions, including after a correction."""
    context = await store.read_context(case_id, run_id)
    policy = (context.update_context or {}).get("activity_policy")
    if not policy:
        return None
    snapshot = await capture_activity(
        store, "case", case_id, ActivityPolicy(**policy), case_context=context
    )
    if snapshot["fingerprint"] != index.get("fingerprint"):
        return None
    versions = {
        aid: (item.material or {}).get("source_version")
        for aid, item in context.alerts.items()
    }
    return snapshot, versions


def _paths(pointer):
    # Only accept an unambiguous spelling of the exact configured leaf.
    keys = [s.replace("~1", "/").replace("~0", "~") for s in pointer.split("/")[1:]]
    paths = {pointer}
    if all(not set(".[]").intersection(k) for k in keys):
        paths.add("$." + ".".join(keys))
    return paths


def _visible_rows(data, paths):
    result = defaultdict(list)
    for row in data["records"]:
        ref = row["ref"]
        if (ref["type"] == "alert_material" and len(row["alert_ids"]) == 1
                and ref.get("source_path") in paths and not row.get("original_scope")
                and not ref.get("row_keys") and not row.get("knowledge")
                and not row.get("membership_basis")):
            result[row["alert_ids"][0]].append(row)
    return result


def comparison(context, data):
    """Use one visible representative per typed result in each comparable scope.

    group_context has already checked all record owners, references and visible
    value hashes. Labels never enter owner, source_ids or the evidence set here.
    """
    frozen = data.get("frozen_results")
    if not frozen:
        return {"gap": "activity_snapshot_unavailable"}
    snapshot, versions = frozen
    path = snapshot["policy"]["result_path"]
    rows = _visible_rows(data, _paths(path))
    groups = defaultdict(dict)
    missing = []
    for alias, member in sorted(context["members"].items()):
        aid = member["alert_id"]
        item = snapshot["members"].get(aid, {})
        field = item.get("fields", {}).get(path)
        version = versions.get(aid)
        if (not item.get("group_key") or item["gaps"] or not field
                or member["material_id"] != item["material_id"] or member["revision"] != item["revision"]
                or member["partition"] != digest([item["group_key"], version, field])):
            missing.append(alias)
            continue
        scope = digest([item["group_key"], version, field["role"]])
        bucket = groups[scope].setdefault(member["partition"], {"members": []})
        bucket["members"].append(alias)
        if "representative" in bucket:
            continue
        matches = [
            r for r in rows[aid]
            if r["ref"]["id"] == item["material_id"] and r["ref"]["role"] == field["role"]
            and digest(r["value"]) == digest(field["value"])
        ]
        if len(matches) == 1:
            row = matches[0]
            bucket["representative"] = {
                "member": alias, "source_id": row["id"], "ref": row["ref"],
                "revision": item["revision"], "value": row["value"],
            }

    scopes = []
    for scope, partitions in sorted(groups.items()):
        if len(partitions) < 2:
            continue
        for bucket in partitions.values():
            if "representative" not in bucket:
                bucket["gap"] = "result_not_visible"
        scopes.append({"scope": scope, "partitions": list(partitions.values())})
    if scopes or missing:
        return {"fingerprint": snapshot["fingerprint"], "path": path, "scopes": scopes, "missing": missing}
    return None


def describe(contrast):
    if not contrast:
        return []
    if contrast.get("gap"):
        return ["[本轮活动范围无法核实，结果是否一致尚待核对]"]
    lines = []
    if contrast["missing"]:
        lines.append(f"[{len(contrast['missing'])} 条记录缺少可核的活动范围或结果，不能据此推断结果一致]")
    if contrast["scopes"]:
        lines.append("[同一活动内的不同结果｜每种结果各列一条代表，仅供核对，不能作为支持或反向依据]")
    for group in contrast["scopes"]:
        items = []
        for partition in group["partitions"]:
            rep = partition.get("representative")
            if not rep:
                items.append("另一结果缺少可核字段")
                continue
            role = "来源标签" if rep["ref"]["role"] == "source_label" else "原始观察"
            items.append(f"{rep['member']} [{rep['source_id']}] {role} "
                         f"{rep['ref']['source_path']}={encoded(rep['value']).decode()}")
        lines.append(" / ".join(items))
    return lines
