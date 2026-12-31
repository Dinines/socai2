"""Pure counterfactual membership decision. Nothing here dispatches or persists."""

import json

from app.services import socai2_projection as projection

from .identity import content_digest, domain, source_reference, thaw
from .observations import Observation, observe
from .policy import (
    ACCOUNT,
    DEVICE,
    GROUP,
    OUTCOME,
    PROCESS,
    RULES,
    SESSION,
    TRIGGER,
    MembershipPolicy,
)
from .snapshot import Candidate, Snapshot


def _weak(left, right):
    paths = []
    for key in ("src_ip", "dst_ip", "hostname", "username", "domain"):
        value = getattr(left, key)
        if value and value.strip() and value == getattr(right, key):
            paths.append({"incoming": key, "member": key})
    for index, tactic in enumerate(left.mitre_tactics):
        if tactic.strip() and tactic in right.mitre_tactics:
            paths.append(
                {
                    "incoming": f"mitre_tactics[{index}]",
                    "member": f"mitre_tactics[{right.mitre_tactics.index(tactic)}]",
                }
            )
    return paths


def _compare(incoming: Observation, member: Observation, policy):
    left, right = incoming.values, member.values
    checks, matches, conflicts = {}, [], []
    rules = incoming.contract.rules if incoming.contract else RULES
    for name, keys in rules.items():
        missing = [k for k in keys if k not in left or k not in right]
        different = [k for k in keys if k in left and k in right and left[k] != right[k]]
        if not missing and not different:
            matches.append(name)
        checks[name] = {
            "incoming_paths": [incoming.paths[k] for k in keys if k in incoming.paths],
            "member_paths": [member.paths[k] for k in keys if k in member.paths],
            "missing_or_invalid": missing,
            "different": different,
        }
    for key in (TRIGGER, GROUP, DEVICE, PROCESS, *ACCOUNT, *SESSION):
        if key in left and key in right and left[key] != right[key]:
            conflicts.append(key)

    reasons = []
    if not member.contract:
        reasons.append("source_not_enabled")
    if domain(incoming.alert) != domain(member.alert):
        reasons.append("cross_source")
    if incoming.conflicts or member.conflicts:
        reasons.append("field_conflict")
    if conflicts:
        reasons.append("identity_conflict")

    change = None
    if OUTCOME in left and OUTCOME in right:
        if left[OUTCOME] != right[OUTCOME]:
            change = {
                "incoming_path": incoming.paths[OUTCOME],
                "member_path": member.paths[OUTCOME],
                "incoming": left[OUTCOME],
                "member": right[OUTCOME],
            }
            if (
                policy.outcome_policy != "allow_session_change"
                or "session" not in matches
                or incoming.at is None
                or member.at is None
            ):
                reasons.append("outcome_conflict")
    elif incoming.outcome_present or member.outcome_present:
        reasons.append("outcome_unproven")
    gap = None
    if incoming.at is not None and member.at is not None:
        gap = abs((incoming.at - member.at).total_seconds())
        if gap > policy.window_seconds:
            reasons.append("outside_window")
    elif not (incoming.contract and incoming.contract.timeless_group and "group" in matches):
        reasons.append("unknown_time")
    if not matches:
        reasons.append("no_strong_match")
    return {
        **member.clock(),
        "source_reference": source_reference(member.alert),
        "checks": checks,
        "matches": matches,
        "weak_paths": _weak(incoming.alert, member.alert),
        "gaps": member.gaps,
        "field_conflicts": member.conflicts,
        "identity_conflicts": conflicts,
        "outcome_change": change,
        "gap_seconds": gap,
        "reasons": reasons,
        "eligible": not reasons,
    }


def _candidate(candidate: Candidate, incoming: Observation, policy, delay):
    members, times, reasons = [], [], []
    if candidate.handling_status not in {"new", "in_progress"} or candidate.resolved_at is not None:
        reasons.append("incident_not_open")
    if candidate.source_namespace != projection.STORE_NAMESPACE:
        reasons.append("incident_source_not_supported")
    if candidate.blocked:
        reasons.append("explicitly_blocked")
    if not candidate.members:
        reasons.append("empty_incident")
    if len(candidate.members) >= policy.max_members:
        reasons.append("at_capacity")
    if delay is not None and delay > policy.late_tolerance_seconds:
        reasons.append("too_late")
    if delay is not None and delay < 0:
        reasons.append("future_event_time")
    if not incoming.contract:
        reasons.append("source_not_enabled")
    admissible = not reasons
    active_matches = set()
    complete = True
    for stored in candidate.members:
        ref = json.loads(stored.reference)
        if stored.issues:
            if "current_material_unstable_identity" in stored.issues:
                if "unstable_member_identity" not in reasons:
                    reasons.append("unstable_member_identity")
            else:
                complete = False
            members.append(dict(ref, reasons=list(stored.issues), eligible=False, matches=[], weak_paths=[]))
            continue
        observation = observe(thaw(stored.material), policy)
        report = _compare(incoming, observation, policy)
        members.append({**ref, **report})
        if observation.at is not None:
            times.append(observation.at)
        # A valid match cannot overrule a conflicting member or legitimize
        # a mixed-domain incident. Never union fields across member rows.
        for code in ("cross_source", "source_not_enabled", "field_conflict", "identity_conflict"):
            if code in report["reasons"] and code not in reasons:
                reasons.append(code)
        if not {"cross_source", "source_not_enabled", "unknown_time", "outside_window"}.intersection(report["reasons"]):
            active_matches.update(report["matches"])
            if report["matches"]:
                for code in ("outcome_conflict", "outcome_unproven"):
                    if code in report["reasons"] and code not in reasons:
                        reasons.append(code)
    if not complete:
        reasons.append("incomplete_members")
    # A non-reusable group can bridge unknown clocks, never contradict
    # known ones. The observed envelope is a lower bound on the true span.
    if incoming.at is not None:
        times.append(incoming.at)
    lower_bound = (max(times) - min(times)).total_seconds() if len(times) >= 2 else None
    full_span = len(times) == len(members) + 1
    if lower_bound is not None and lower_bound > policy.max_span_seconds:
        reasons.append("max_span_exceeded")
    if not full_span:
        if not (
            incoming.contract
            and incoming.contract.timeless_group
            and members
            and all("group" in m["matches"] for m in members)
        ):
            reasons.append("unknown_span")
        else:
            known_gaps = [m["gap_seconds"] for m in members if m["gap_seconds"] is not None]
            if known_gaps and min(known_gaps) > policy.window_seconds:
                reasons.append("outside_window")
                admissible = False
    if not any(m["eligible"] for m in members):
        reasons.append("no_eligible_member")
        for item in members:
            reasons.extend(r for r in item["reasons"] if r not in reasons)
    strong = any(m["matches"] for m in members)
    # Keep competing evidence even when a contradictory instance vetoes
    # membership. A closed/full/forbidden or out-of-scope target cannot compete.
    excluded = not admissible or bool(
        {"cross_source", "source_not_enabled", "unstable_member_identity", "max_span_exceeded"}.intersection(reasons)
    )
    if excluded or "unknown_span" in reasons:
        active_matches.clear()
    return {
        "incident_id": str(candidate.incident_id),
        "row_version": candidate.row_version,
        "handling_status": candidate.handling_status,
        "resolved_at": candidate.resolved_at.isoformat() if candidate.resolved_at else None,
        "source_namespace": candidate.source_namespace,
        "member_count": len(members),
        "members": members,
        "span_seconds": lower_bound if full_span else None,
        "span_lower_bound_seconds": lower_bound,
        "strong_match": strong,
        "active_matches": sorted(active_matches),
        "complete": complete,
        "hard_excluded": excluded,
        "reasons": reasons,
        "eligible": not reasons,
    }


def decide_membership(snapshot: Snapshot, policy: MembershipPolicy) -> dict:
    """Apply exactly one selected policy. Existing identities never re-enter selection."""
    alert = thaw(snapshot.incoming)
    original = json.loads(snapshot.original) if snapshot.original else None
    result = {
        "rule_version": policy.rule_version,
        "parameters": policy.model_dump(mode="json", exclude={"sources", "rule_version"}),
        "received_at": snapshot.received_at.isoformat(),
        "incoming": {
            "tenant_id": str(alert.tenant_id),
            "identity_version": alert.identity_version,
            "alert_id": None,
            "source_identity_key": None,
        },
        "action": "unverifiable",
        "target_incident_id": None,
        "reasons": list(snapshot.issues),
        "original": original,
        "candidates": [],
        "complete": not snapshot.issues,
    }
    if snapshot.candidate_count is None and not original:
        return result
    result["incoming"].update(
        alert_id=str(alert.deterministic_id()),
        source_identity_key=alert.fingerprint(),
        source_reference=source_reference(alert),
        content_digest=content_digest(alert),
    )
    if original:
        if original["issues"]:
            result.update(complete=False, reasons=original["issues"])
        elif result["incoming"]["content_digest"] == original["first_content_digest"]:
            result.update(action="replay", reasons=["same_identity_same_content"])
        else:
            result.update(action="conflict", reasons=["same_identity_different_content"])
        return result

    incoming = observe(alert, policy)
    if incoming.contract:
        result["parameters"].update(
            extractor=incoming.contract.extractor,
            rules={name: list(fields) for name, fields in incoming.contract.rules.items()},
            trusted_fields=sorted(incoming.contract.trusted_fields),
            timeless_group=incoming.contract.timeless_group,
        )
    delay = (snapshot.received_at - incoming.at).total_seconds() if incoming.at else None
    result["incoming"].update(
        **incoming.clock(), gaps=incoming.gaps, field_conflicts=incoming.conflicts, delay_seconds=delay
    )
    reports = [
        _candidate(item, incoming, policy, delay)
        for item in sorted(snapshot.candidates, key=lambda item: item.incident_id)
    ]
    result.update(action="new_incident", candidates=reports, candidate_count=snapshot.candidate_count)
    reasons = result["reasons"]
    if not incoming.contract:
        reasons.append("source_not_enabled")
    if len(reports) != snapshot.candidate_count or any(not r["complete"] and not r["hard_excluded"] for r in reports):
        result["complete"] = False
        reasons.append("incomplete_candidates")
    targets = [r for r in reports if r["eligible"]]
    competing = [r for r in reports if r["active_matches"]]
    if len(competing) > 1 and len({rule for r in competing for rule in r["active_matches"]}) > 1:
        reasons.append("conflicting_strong_targets")
    if len(targets) > 1:
        reasons.append("multiple_strong_targets")
    if not targets:
        reasons.append("no_eligible_target")
        if any(m["weak_paths"] for r in reports for m in r["members"]) and not any(r["strong_match"] for r in reports):
            reasons.append("weak_only")
    if not reasons:
        target = targets[0]
        result.update(
            action="join",
            target_incident_id=target["incident_id"],
            reasons=["unique_strong_target"],
            outcome_changed=any(m["eligible"] and m["outcome_change"] for m in target["members"]),
        )
    return result
