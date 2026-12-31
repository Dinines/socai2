"""Project the latest material, compatible judgements and retained observations."""

import json
from datetime import timedelta
from ipaddress import ip_address

from sqlalchemy import text

from . import asset_context
from .baseline_store import StoreError, digest


async def evidence(store, params, run, material, basis):
    # Read frozen, completed tool responses only. Exact object keys tie each reference
    # to its actual material path. An inventory hit alone does not prove identity.
    paths = (
        await store.db.execute(
            text("""
       SELECT id,object_key,namespace,source_path,object_type FROM socai2.alert_objects
       WHERE tenant_id=:tenant AND alert_id=:id AND material_id=:material ORDER BY id
       """),
            dict(params, material=material),
        )
    ).all()
    objects = {}
    for obj in paths:
        objects.setdefault((obj.object_key, obj.namespace), []).extend(
            [str(obj.id), obj.source_path]
        )
    basis["objects"] = [
        {"key": str(o.id), "path": o.source_path, "type": o.object_type} for o in paths
    ]
    if not paths:
        basis["gaps"].append("observation_paths_missing")
    rows = (
        await store.db.execute(
            text("""
       SELECT a.id,a.content_json->>'tool_name' tool,a.content_json->'rows' items
       FROM socai2.artifacts a JOIN socai2.run_steps s
       ON (s.tenant_id,s.run_id,s.id,s.output_artifact_id)=(a.tenant_id,a.run_id,a.step_id,a.id)
       WHERE a.tenant_id=:tenant AND a.run_id=:run AND a.alert_id=:id AND a.kind='tool_response'
       AND s.state='completed' AND a.material_state='complete'
       AND a.content_json->>'state'='completed' AND a.content_json->>'tool_name' IN ('assets','threat_intel')
       ORDER BY a.id"""),
            dict(params, run=run),
        )
    ).all()
    tools = {}
    for row in rows:
        for item in row.items or []:
            refs = objects.get((item.get("object_key"), item.get("namespace")))
            record = item.get("record") or {}
            if not refs or not item.get("record_id"):
                continue
            asset = row.tool == "assets"
            if not asset and item.get("match_basis") != "exact_typed_ioc":
                continue
            end = record.get("valid_to" if asset else "expires_at")
            start = record.get("valid_from" if asset else "first_seen")
            if start and (
                not asset_context.time_of(start)
                or asset_context.time_of(start) > basis["as_of"]
            ):
                continue
            if end:
                until = asset_context.time_of(end)
                if not until or until <= basis["as_of"]:
                    continue
                basis["expirations"].append(until.isoformat())
            key = row.tool + ":" + str(item["record_id"])
            factor = tools.setdefault(
                key,
                {
                    "key": key,
                    "role": row.tool,
                    "effect": "context" if asset else "support",
                    "reason": str(
                        record.get("criticality" if asset else "severity") or "unknown"
                    ),
                    "refs": [],
                },
            )
            factor["refs"] = sorted(
                set(factor["refs"] + refs + [str(row.id), str(item["record_id"])])
            )
    basis["tools"] = list(tools.values())
    for tool in ("assets", "threat_intel"):
        if not any(f["role"] == tool for f in basis["tools"]):
            basis["gaps"].append(tool + "_unavailable")


async def alert_basis(store, alert_id, as_of):
    params = {"tenant": store.tenant_id, "id": alert_id}
    row = (
        await store.db.execute(
            text("""
    SELECT a.latest_material_id material,t.id triage,t.verdict tv,t.source_run_id run,
           f.id feedback,f.verdict fv,r.state
    FROM socai2.alerts a
    LEFT JOIN socai2.alert_assessments t ON (t.tenant_id,t.alert_id,t.input_material_id,t.id)=
      (a.tenant_id,a.id,a.latest_material_id,a.latest_triage_id) AND t.kind='triage'
    LEFT JOIN socai2.runs r ON (r.tenant_id,r.alert_id,r.id)=(a.tenant_id,a.id,t.source_run_id)
    LEFT JOIN socai2.alert_assessments f ON (f.tenant_id,f.alert_id,f.input_material_id,f.id)=
      (a.tenant_id,a.id,a.latest_material_id,a.latest_feedback_id) AND f.kind='human_feedback'
    WHERE a.tenant_id=:tenant AND a.id=:id FOR UPDATE OF a"""),
            params,
        )
    ).one_or_none()
    if not row:
        raise StoreError("subject_not_found", 404)
    basis = {
        "as_of": as_of,
        "material": str(row.material) if row.material else None,
        "feedback": {"id": str(row.feedback), "verdict": row.fv}
        if row.feedback
        else None,
        "triage": None,
        "findings": [],
        "gaps": [],
        "expirations": [],
    }
    if row.triage and row.state == "completed":
        basis["triage"] = {
            "id": str(row.triage),
            "verdict": row.tv,
            "run_id": str(row.run),
        }
    else:
        basis["gaps"].append("current_triage_missing")
    await evidence(
        store, params, row.run if basis["triage"] else None, row.material, basis
    )
    scopes = (
        await store.db.execute(
            text("""
       SELECT DISTINCT scope FROM socai2.asset_finding_queries
       WHERE tenant_id=:tenant AND subject_kind='alert' AND subject_id=:id
       AND run_id=:run AND completed_at IS NOT NULL ORDER BY scope"""),
            dict(params, run=row.run),
        )
    ).scalars()
    for scope in scopes:
        if scope["members"].get(str(alert_id)) != basis["material"]:
            continue
        try:
            result = await asset_context.read_risk_inputs(store, scope)
        except StoreError as exc:
            basis["gaps"].append(exc.code)
            continue
        for finding in result["findings"]:
            observed = asset_context.time_of(finding["observed_at"])
            if not observed or observed > as_of:
                basis["gaps"].append("observation_time_unknown")
                continue
            until = observed + timedelta(seconds=scope["max_age_seconds"])
            if until <= as_of:
                basis["gaps"].append("finding_expired")
                continue
            basis["expirations"].append(until.isoformat())
            basis["findings"].append(finding)
        basis["gaps"].extend(str(g["reason"]) for g in result["gaps"])
    if not basis["findings"]:
        basis["gaps"].append("valid_impact_missing")
    return basis


async def publish(store, basis, grade, work, policy):
    from .risk_rules import policy_snapshot

    policy = policy_snapshot(policy)
    params = {"tenant": store.tenant_id, "kind": work.kind, "id": work.subject_id}
    where = "tenant_id=:tenant AND kind=:kind AND subject_id=:id AND is_current"
    last = (
        await store.db.execute(
            text("SELECT * FROM socai2.risk_versions WHERE " + where), params
        )
    ).one_or_none()
    deps = {k: v for k, v in basis.items() if k != "as_of"}
    if (
        last
        and last.valid_until > basis["as_of"]
        and last.policy == policy
        and last.dependencies == deps
    ):
        # A terminal failure invalidated the earlier grade. Re-establish a current
        # revision even when the next successful evaluation has identical inputs.
        failed = (
            await store.db.execute(
                text("""
            SELECT EXISTS(SELECT FROM socai2.risk_work WHERE tenant_id=:tenant AND kind=:kind
            AND subject_id=:id AND action='grade' AND error IS NOT NULL AND finished_at>:at)"""),
                dict(params, at=last.assessed_at),
            )
        ).scalar_one()
        if not failed:
            return last.revision
    revision = last.revision + 1 if last else 1
    if last:
        await store.db.execute(
            text("UPDATE socai2.risk_versions SET is_current=false WHERE " + where),
            params,
        )
    params.update(rev=revision)
    changes = {
        k: {"before": last.dependencies.get(k) if last else None, "after": v}
        for k, v in deps.items()
        if not last or last.dependencies.get(k) != v
    }
    await store.db.execute(
        text("""
      INSERT INTO socai2.risk_versions(tenant_id,kind,subject_id,revision,is_current,level,rule_id,assessed_at,
          valid_until,dependencies,policy,gaps,previous_revision,changes)
      VALUES(:tenant,:kind,:id,:rev,true,:level,:rule,:at,:until,CAST(:deps AS jsonb),CAST(:policy AS jsonb),
          CAST(:gaps AS jsonb),:previous,CAST(:changes AS jsonb))"""),
        dict(
            params,
            level=grade["level"],
            rule=grade["rule_id"],
            at=basis["as_of"],
            until=grade["valid_until"],
            deps=json.dumps(deps),
            policy=json.dumps(policy),
            gaps=json.dumps(grade["gaps"]),
            previous=last.revision if last else None,
            changes=json.dumps(changes),
        ),
    )
    if grade["factors"]:
        await store.db.execute(
            text("""
          INSERT INTO socai2.risk_factors(tenant_id,kind,subject_id,revision,key,role,effect,reason,refs)
          VALUES(:tenant,:kind,:id,:rev,:key,:role,:effect,:reason,CAST(:refs AS jsonb))"""),
            [
                dict(params, **{**factor, "refs": json.dumps(factor["refs"])})
                for factor in grade["factors"]
            ],
        )
    await store.db.execute(
        text("""
       INSERT INTO socai2.risk_work(tenant_id,kind,subject_id,action,source,due_at)
       VALUES(:tenant,:kind,:id,'grade',:source,:until) ON CONFLICT DO NOTHING"""),
        dict(params, source=f"expiry:{revision}", until=grade["valid_until"]),
    )
    return revision


async def incident_basis(store, incident_id, as_of, *, lock=True):
    """Freeze current membership and adopted inputs without acquiring alert locks."""
    params = {"tenant": store.tenant_id, "id": incident_id, "now": as_of}
    incident = (
        await store.db.execute(
            text(
                """
        SELECT severity_override, coalesce(risk_metadata->>'manual_severity_revision','0') manual_revision
        FROM socai2.incidents WHERE tenant_id=:tenant AND id=:id
    """
                + (" FOR UPDATE" if lock else "")
            ),
            {"tenant": store.tenant_id, "id": incident_id},
        )
    ).one()
    members = (
        await store.db.execute(
            text("""
        SELECT m.id link,m.basis_version,a.id,a.event_time,a.latest_material_id material,
               a.latest_triage_id triage,a.latest_feedback_id feedback,v.revision,v.valid_until,
               v.dependencies, a.source_namespace,
               mat.ocsf_json#>'{device,uid}' device_uid, mat.ocsf_json#>'{dst_endpoint,ip}' destination
        FROM socai2.incident_alerts m
        JOIN socai2.alerts a ON (a.tenant_id,a.id)=(m.tenant_id,m.alert_id)
        LEFT JOIN socai2.alert_materials mat ON (mat.tenant_id,mat.alert_id,mat.id)=
            (a.tenant_id,a.id,a.latest_material_id)
        LEFT JOIN socai2.risk_versions v ON v.tenant_id=a.tenant_id AND v.subject_id=a.id
          AND v.kind='alert' AND v.is_current AND v.valid_until>:now
          AND NOT EXISTS (SELECT FROM socai2.risk_work w WHERE w.tenant_id=a.tenant_id
           AND w.kind='alert' AND w.subject_id=a.id AND w.action='grade'
           AND ((w.finished_at IS NULL AND w.source NOT LIKE 'expiry:%')
             OR (w.error IS NOT NULL AND w.finished_at>v.assessed_at)))
        WHERE m.tenant_id=:tenant AND m.incident_id=:id ORDER BY m.alert_id
    """),
            params,
        )
    ).all()

    basis = {
        "as_of": as_of,
        "members": [],
        "gaps": [] if members else ["members_missing"],
        "manual_revision": incident.manual_revision,
        "override": incident.severity_override,
        "expirations": [],
    }
    for row in members:
        device = destination = None
        if (
            row.source_namespace.strip()
            and isinstance(row.device_uid, str)
            and row.device_uid.strip()
            and isinstance(row.destination, str)
        ):
            try:
                destination = digest(str(ip_address(row.destination)))
                device = digest([row.source_namespace, row.device_uid.strip()])
            except ValueError:
                pass  # Invalid destination cannot establish a sequence.
        member = {
            "id": str(row.id),
            "link": str(row.link),
            "basis_version": row.basis_version,
            "at": row.event_time.isoformat() if row.event_time else None,
            "device": device,
            "destination": destination,
            "material": str(row.material) if row.material else None,
            "triage": str(row.triage) if row.triage else None,
            "feedback": str(row.feedback) if row.feedback else None,
            "revision": row.revision,
        }
        basis["members"].append(member)
        deps = row.dependencies
        if (
            not deps
            or deps["material"] != member["material"]
            or any(
                (deps[k] or {}).get("id") != member[k] for k in ("feedback", "triage")
            )
        ):
            basis["gaps"].append("member_pending")
            continue
        basis["expirations"].append(row.valid_until.isoformat())
        member["inputs"] = deps
    return basis


async def read_incident_risk(store, incident_id):
    from .incident_escalation import IncidentRiskVersion

    row = (
        await store.db.execute(
            text("""
      SELECT v.* FROM socai2.risk_versions v WHERE tenant_id=:tenant AND kind='incident'
       AND subject_id=:id AND is_current AND NOT EXISTS (
         SELECT FROM socai2.risk_work w WHERE w.tenant_id=v.tenant_id AND w.kind=v.kind
           AND w.subject_id=v.subject_id AND w.action='grade'
           AND ((w.finished_at IS NULL AND w.source NOT LIKE 'expiry:%')
             OR (w.error IS NOT NULL AND w.finished_at>v.assessed_at)))
    """),
            {"tenant": store.tenant_id, "id": incident_id},
        )
    ).one_or_none()
    if not row:
        return None
    basis = await incident_basis(store, incident_id, await store.now(), lock=False)
    basis.pop("as_of")
    current = basis == row.dependencies and "manual_conflict" not in row.gaps
    return IncidentRiskVersion(
        tenant_id=store.tenant_id,
        incident_id=incident_id,
        revision=row.revision,
        state="current" if current else "stale",
        level=row.level,
        valid_until=row.valid_until,
    )
