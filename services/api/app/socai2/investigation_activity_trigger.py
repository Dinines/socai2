"""Periodic activity decisions. Processing a snapshot never implies evidence coverage."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .baseline_store import digest
from .case_incident_material import bindings
from .case_update_inputs import rows
from .investigation_activity import compare_activity


@dataclass(frozen=True)
class ActivityInput:
    snapshot: dict
    signals: dict


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    action: Literal["skip", "wait", "submit"]
    reason: str
    first_pending_at: AwareDatetime | None = None
    deadline_at: AwareDatetime | None = None


class PendingMember(BaseModel):
    """The timer belongs to one received version until that version is processed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    material_id: str | None
    membership_id: str | None = None
    first_pending_at: AwareDatetime
    deadline_at: AwareDatetime


class TriggerRecord(BaseModel):
    """Immutable link to a received activity version, separate from the Run input."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject_type: Literal["incident", "case"]
    subject_id: UUID
    phase: Literal["scan", "prepare", "freeze"]
    observed_at: AwareDatetime
    activity_id: UUID
    fingerprint: str
    basis_attempt_id: UUID | None
    task_id: UUID | None = None
    attempt_id: UUID | None = None
    run_id: UUID | None = None
    input_digest: str
    signals: dict
    change: Literal["unchanged", "accumulated", "material"]
    reasons: list[str]
    decision: Decision
    pending_members: dict[str, PendingMember] = Field(default_factory=dict)


def decide_activity(
    change: str,
    *,
    now: datetime,
    max_wait_seconds: int,
    pending: Decision | PendingMember | None = None,
    business_reason: str | None = None,
    blocked: str | None = None,
) -> Decision:
    """Use the first observation of pending work, never a sliding arrival deadline."""
    if change not in {"unchanged", "accumulated", "material"}:
        raise ValueError("invalid activity comparison")
    first = pending.first_pending_at if pending else None
    deadline = pending.deadline_at if pending else None
    if change == "accumulated" and (first is None or deadline is None):
        first, deadline = now, now + timedelta(seconds=max_wait_seconds)
    if blocked:
        return Decision(action="skip", reason=blocked, first_pending_at=first, deadline_at=deadline)
    if business_reason or change == "material":
        return Decision(action="submit", reason=business_reason or "material",
                        first_pending_at=first, deadline_at=deadline)
    if change == "unchanged":
        return Decision(action="skip", reason="no_changes")

    due = now >= deadline
    return Decision(
        action="submit" if due else "wait",
        reason="activity_due" if due else "accumulated",
        first_pending_at=first,
        deadline_at=deadline,
    )


def incident_signals(change_view: dict) -> dict:
    """Keep validated A and applicable H independent of the moving selection directory."""
    return {member["alert_id"]: {
        field: digest(member[field]) if member[field] is not None else None
        for field in ("triage", "feedback")
    } for member in change_view["members"]}


def _applicable_units(iid, item, members, row):
    # C1 checks the original directory and actually analyzed owners, including
    # exclusions for unread members. Never infer coverage from selection alone.
    applicable = [binding for binding in bindings(iid, item, members).values()
                  if not binding.reason and binding.alert_ids]
    if "content" not in row:
        # Older diagnoses use the pre-ledger unit structure.
        return sorted(digest([b.unit["kind"], rows([b.unit["value"]]) if b.unit["kind"] != "incident"
                              else b.unit["value"], b.metadata(), b.unit.get("source_refs", [])])
                      for b in applicable)

    # project() sorts its semantic view independently of the immutable unit
    # offsets. Match by field, typed value and original scope, never by index or
    # by the field name alone (empty-array markers have no scope).
    allowed = {}
    for binding in applicable:
        unit = binding.unit
        field = unit["path"][2:].split("[", 1)[0]
        allowed[digest([field, unit["value"], unit["scope"]])] = binding.alert_ids
    return sorted(
        digest([unit, owners]) for unit in row["content"]
        if unit.get("scope") and (owners := allowed.get(digest([unit["kind"], unit["value"], unit["scope"]])))
    )


def case_signals(view: dict, receiving: dict) -> dict:
    """Only current terminal I material intersecting this Case and effective task feedback."""
    members = set(view["alerts"])
    incidents = {}
    for iid, item in receiving.items():
        row = view["incidents"].get(iid)
        if not row or not members.intersection(row["member_ids"]):
            continue
        # The upstream input digest and selected ID directory change on a new
        # member even when there is no new conclusion. Preserve evidence scopes.
        content = _applicable_units(iid, item, members, row)
        if content:
            incidents[iid] = digest(content)
    return {"incidents": incidents, "human_feedback": digest(view["human_feedback"])}


def business_change(subject_type: str, previous: dict, current: dict) -> str | None:
    """Compare business inputs separately from the full-scope observation delta."""
    if subject_type == "case":
        if previous["human_feedback"] != current["human_feedback"]:
            return "human_feedback"
        # A stale or missing I is not a new upstream judgment. A late A alone
        # never enters this comparison.
        if any(previous["incidents"].get(iid) != value for iid, value in current["incidents"].items()):
            return "incident_result"
        return None
    if subject_type != "incident":
        raise ValueError("invalid activity subject")
    # compare_activity checks new, lost and newly selected members against
    # the directory. Sliding out of the selection is not a withdrawal.
    for aid in previous.keys() & current.keys():
        if current[aid]["feedback"] is not None and previous[aid]["feedback"] != current[aid]["feedback"]:
            return "alert_feedback"
        if current[aid]["triage"] is not None and previous[aid]["triage"] != current[aid]["triage"]:
            return "triage"
    return None


def evaluate_activity(
    current: dict, signals: dict, *, previous: dict | None, basis: TriggerRecord | None,
    last: TriggerRecord | None, now: datetime, blocked: str | None = None,
    capacity_changed: bool = False, origins: dict[str, tuple[str, datetime]] | None = None,
) -> tuple[dict, Decision, dict[str, PendingMember]]:
    """One comparison for both the due check and the frozen execution input."""
    if (basis is None) != (previous is None) or (basis and basis.fingerprint != previous["fingerprint"]):
        raise ValueError("activity basis mismatch")
    selected = signals if current["subject_type"] == "incident" else None
    promoted = selected.keys() - basis.signals.keys() if selected and basis else ()
    change = compare_activity(previous, current, selected=selected, newly_selected=promoted)
    business_reason = business_change(current["subject_type"], basis.signals, signals) if basis else None
    # Re-intersect with the *new* committed basis. A scan while another task
    # was running can contain both now-processed members and later arrivals.
    wait = current["policy"]["max_wait_seconds"]
    pending_members = {}
    for aid in change["added"]:
        if current["subject_type"] == "incident" and previous is None:
            # A first diagnosis has its own bounded wait. There is no prior
            # processed directory to which these would be ordinary additions.
            continue
        material_id = current["members"][aid]["material_id"]
        member = last.pending_members.get(aid) if last else None
        membership, first = (origins or {}).get(aid, (None, now))
        if (not member or member.material_id != material_id or member.membership_id != membership):
            member = PendingMember(material_id=material_id, membership_id=membership, first_pending_at=first,
                                   deadline_at=first + timedelta(seconds=wait))
        pending_members[aid] = member
    pending = min(pending_members.values(), key=lambda m: m.deadline_at, default=None)
    decision = decide_activity(
        change["kind"], now=now, max_wait_seconds=wait,
        pending=pending, blocked=blocked,
        business_reason="capacity_changed" if capacity_changed else business_reason,
    )
    return change, decision, pending_members
