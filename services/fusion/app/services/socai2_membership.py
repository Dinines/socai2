"""Transaction-local assignment. The reader and writer share the same decision function."""

import os
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

from app.models.alert import FusionDecision
from app.models.platform_detection import DetectionReceipt
from app.services.delivery_recovery import DeliveryHold
from app.services.membership_preview import (
    MembershipPolicy,
    Snapshot,
    decide_membership,
)
from app.services.membership_preview.identity import freeze, identity_issue
from app.services.membership_preview.snapshot import _candidates, _lookup_original
from app.services.receipt_json import encoded, lake_input


def load_membership_policy() -> MembershipPolicy:
    path = Path(os.environ["SOCAI2_MEMBERSHIP_CONFIG_FILE"])
    if not path.is_absolute():
        raise ValueError("absolute_membership_policy_path_required")
    return MembershipPolicy.model_validate_json(path.read_bytes())


async def lock_ingress(conn, tenant) -> datetime:
    # A repeatable-read snapshot established while waiting could miss the very
    # first activity. Read committed takes a fresh snapshot after the wait.
    if not conn.is_in_transaction() or not await conn.fetchval(
        """SELECT current_setting('transaction_isolation')='read committed'
              AND public.current_tenant_id()=$1""", tenant
    ):
        raise DeliveryHold("membership_transaction_scope_invalid")
    received_at = await conn.fetchval("SELECT clock_timestamp()")
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext('socai2.membership'),hashtext($1))", str(tenant)
    )
    return received_at


async def decide_locked(conn, alert, policy, received_at):
    """The caller owns the tenant lock through receipt, membership and initial tasks."""
    if issue := identity_issue(alert):
        raise DeliveryHold(issue)
    original = await _lookup_original(conn, alert)
    incoming = freeze(alert)
    if original is None:
        async def select():
            candidates, count = await _candidates(conn, alert.tenant_id, (), None)
            state = Snapshot(incoming, received_at, None, candidates, (), count)
            return decide_membership(state, policy)

        def targets(result):
            return {UUID(c["incident_id"]) for c in result["candidates"]
                    if c["eligible"] or c["active_matches"]}

        report = await select()
        participating = targets(report)
        if participating:
            # Closing/filling a prospective target may complete during the
            # wait. Do not lock unrelated work or accept an unlocked winner.
            locked = await conn.fetch(
                """SELECT id FROM socai2.incidents WHERE tenant_id=$1 AND id=ANY($2::uuid[])
                   ORDER BY id FOR UPDATE""", alert.tenant_id, sorted(participating),
            )
            report = await select()
            if not targets(report).issubset({row["id"] for row in locked}):
                raise DeliveryHold("membership_candidates_changed_during_lock")
    else:
        report = decide_membership(Snapshot(incoming, received_at, original, (), (), None), policy)
    if report["action"] == "unverifiable":
        raise DeliveryHold("unproven_first_delivery")
    return report


def assign(fused, report):
    """Discard any earlier Redis/prepared assignment, including prose about it."""
    from app.services.fusion_engine import render_narrative

    join = report["action"] == "join"
    target = UUID(report["target_incident_id"]) if join else uuid4()
    count = next((c["member_count"] for c in report["candidates"]
                  if c["incident_id"] == report["target_incident_id"]), 0)
    result = fused.model_copy(update={
        "incident_id": target,
        "fusion_decision": FusionDecision.CORRELATED if join else FusionDecision.NEW_INCIDENT,
        "correlation_basis": None,  # legacy primary-entity-v2 cannot encode this decision
        "duplicate_of": None,
        "narrative": None,
    })
    render_narrative(result, count + 1)
    return result


def correlation(report, artifact_id):
    # Preserve the existing page schema. Detailed paths and policy live in
    # the decision, not in an invented Redis entity or a synthetic time range.
    return {
        "method": report["rule_version"], "rule_id": None, "object_keys": [],
        "window_start": None, "window_end": None, "reason": ", ".join(report["reasons"]),
        "relation_strength": "shared_object" if report["action"] == "join" else "legacy_unverified",
        "source_refs": [{"type": "artifact", "id": str(artifact_id), "external": None,
                         "source_path": "$.fused.fusion_decision", "row_keys": [], "role": "execution_receipt"}],
    }


def _evidence(report):
    """Retain relevant references, never a copy of every prior link and its basis."""
    candidates = []
    for candidate in report["candidates"]:
        if not (candidate["strong_match"] or not candidate["complete"]
                or any(m["weak_paths"] for m in candidate["members"])):
            continue
        members = []
        for m in candidate["members"]:
            # The material is immutable. Its identifier and the precise paths
            # suffice to recover observations, including the before/after outcome.
            item = {key: m[key] for key in (
                "alert_id", "alert_version", "latest_material_id", "matches", "weak_paths",
                "eligible", "reasons", "identity_conflicts", "field_conflicts", "event_time",
                "gap_seconds", "time_path", "time_issue", "outcome_change"
            ) if key in m}
            if m.get("membership"):
                item["membership_id"] = m["membership"]["id"]
            item["checks"] = {name: check for name, check in m.get("checks", {}).items()
                              if name in m["matches"] or check["different"]}
            members.append(item)
        candidates.append({**candidate, "members": members})
    return {**report, "candidates": candidates}


async def record_conflict(conn, alert, report, received_at):
    original = report["original"]
    incoming = report["incoming"]
    reference = incoming["source_reference"]
    if lake := lake_input(alert):
        reference = {**reference, "source_version": lake["lake_ref"]["source_version"]}
    if "platform_detection" in alert.field_metadata:
        reference = {
            **reference, "delivery_id": str(alert.field_metadata["platform_detection"]["delivery_id"]),
            **{key: alert.raw_event[key] for key in ("alert_version", "match_id", "rule_version")},
        }
    await conn.execute(
        """INSERT INTO socai2.membership_conflicts
           (tenant_id,alert_id,material_id,artifact_id,first_content_digest,content_digest,source_reference,received_at)
           VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8)
           ON CONFLICT (tenant_id,alert_id,content_digest) DO NOTHING""",
        alert.tenant_id, alert.deterministic_id(), UUID(original["first_material"]["id"]),
        UUID(original["first_decision"]["artifact_id"]), original["first_content_digest"],
        incoming["content_digest"], encoded(reference), received_at,
    )


async def record_detection(conn, alert, report, artifact_id):
    """Bind only an accepted delivery to the immutable first-result artifact."""
    metadata = DetectionReceipt.model_validate(alert.field_metadata["platform_detection"])
    tenant, aid = alert.tenant_id, alert.deterministic_id()
    digest = report["incoming"]["content_digest"]
    if report["action"] == "replay":
        # Never retrofit an existing alert without a prior acceptance.
        if not await conn.fetchval(
            """SELECT 1 FROM socai2.ingress_versions
               WHERE tenant_id=$1 AND alert_id=$2 AND receipt_id=$3 AND content_digest=$4""",
            tenant, aid, artifact_id, digest,
        ):
            raise DeliveryHold("platform_first_receipt_unproven")
    else:
        await conn.execute(
            """INSERT INTO socai2.ingress_versions
               (tenant_id,alert_id,receipt_id,source,connector_type,connector_id,source_alert_id,alert_version,content_digest)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
            tenant, aid, artifact_id, alert.source, alert.connector_type, alert.connector_id,
            alert.source_alert_id, alert.raw_event["alert_version"], digest,
        )
    binding = tenant, metadata.delivery_id, artifact_id
    if not await conn.fetchval(
        """INSERT INTO socai2.platform_detection_deliveries (tenant_id,delivery_id,receipt_id)
           VALUES ($1,$2,$3) ON CONFLICT (tenant_id,delivery_id) DO NOTHING RETURNING 1""",
        *binding,
    ) and not await conn.fetchval(
        """SELECT 1 FROM socai2.platform_detection_deliveries
           WHERE tenant_id=$1 AND delivery_id=$2 AND receipt_id=$3""", *binding,
    ):
        raise DeliveryHold("platform_delivery_already_bound")


async def record_assignment(conn, fused, report, *, material_id, artifact_id, membership_id,
                            received_at, decided_at, alert_task, incident_task):
    keys = (fused.tenant_id, fused.incident_id, fused.id)
    version = await conn.fetchval(
        """INSERT INTO socai2.membership_changes
           (tenant_id,incident_id,alert_id,member_version,change_kind,changed_at,outcome_changed)
           SELECT $1,$2,$3,coalesce(max(member_version),0)+1,'added',$4,$5
           FROM socai2.membership_changes WHERE tenant_id=$1 AND incident_id=$2
           RETURNING member_version""",
        *keys, decided_at, report.get("outcome_changed", False),
    )
    await conn.execute(
        """INSERT INTO socai2.membership_history
           (tenant_id,incident_id,alert_id,member_version,membership_id,linked_at)
           VALUES ($1,$2,$3,$4,$5,$6)""",
        *keys, version, membership_id, decided_at,
    )
    await conn.execute(
        """INSERT INTO socai2.membership_decisions
           (tenant_id,incident_id,alert_id,member_version,material_id,artifact_id,rule_version,action,
            report,received_at,decided_at,alert_task_id,incident_task_id)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10,$11,$12,$13)""",
        *keys, version, material_id, artifact_id, report["rule_version"], report["action"],
        encoded(_evidence(report)), received_at, decided_at, alert_task, incident_task,
    )
