"""Preview and apply the same, single-member Case delta under chain locks."""

from dataclasses import dataclass, field
from uuid import UUID, uuid5

from sqlalchemy import text

from .baseline_store import StoreError
from .case_allocation import Allocator
from .case_allocation_contracts import FollowIncident
from .case_relations import record
from .case_relationship_reader import receiving_status
from .investigation_memory import membership_references, prepare_membership_correction
from .investigation_memory_contracts import MembershipCorrection
from .investigation_memory_events import source_identity
from .investigation_memory_store import _save_change, read_memory

# A past answer may still depend on a member removed from the Case. Include the
# original journal owners, then verify live references by replaying that Case.
_CASES = """
WITH relevant AS (
 SELECT case_id FROM socai2.case_alerts WHERE tenant_id=:t AND alert_id=:a
 UNION SELECT case_id FROM socai2.case_alert_exclusions WHERE tenant_id=:t AND alert_id=:a
 UNION SELECT case_id FROM socai2.case_incidents
       WHERE tenant_id=:t AND incident_id=ANY(CAST(:events AS uuid[]))
 UNION SELECT case_id FROM socai2.memory_events WHERE tenant_id=:t AND kind='answered'
       AND EXISTS (SELECT FROM jsonb_array_elements(source_refs) r
         JOIN socai2.alert_materials m ON m.tenant_id=:t AND m.alert_id=:a AND r->>'id'=m.id::text
         WHERE r->>'type'='alert_material')
 UNION SELECT CAST(:receiver AS uuid)
), roots AS (
 SELECT continuation_root_case_id FROM socai2.cases WHERE tenant_id=:t AND id IN (SELECT * FROM relevant)
)
SELECT c.id, c.handling_status, c.scope_revision, c.row_version, c.source_namespace,
 c.continuation_root_case_id, c.receiving_case_id, c.previous_case_id,
 ARRAY(SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=:t AND case_id=c.id ORDER BY alert_id) members,
 ARRAY(SELECT incident_id FROM socai2.case_incidents WHERE tenant_id=:t AND case_id=c.id
       AND incident_id=ANY(CAST(:events AS uuid[])) ORDER BY incident_id) links,
 (SELECT operation_key FROM socai2.case_alert_exclusions
       WHERE tenant_id=:t AND alert_id=:a AND case_id=c.id) exclusion
FROM socai2.cases c WHERE c.tenant_id=:t AND
 (c.id IN (SELECT * FROM relevant) OR c.continuation_root_case_id IN (SELECT * FROM roots))
ORDER BY (c.id=c.continuation_root_case_id) DESC NULLS LAST,c.id
"""


@dataclass
class CasePlan:
    cases: list = field(default_factory=list)
    questions: list = field(default_factory=list)
    dependencies: list = field(default_factory=list)
    corrections: dict = field(default_factory=dict)
    receiver: UUID | None = None
    root: UUID | None = None
    successor: bool = False
    transfer: list = field(default_factory=list)

    async def apply(
        self, store, alert, source, target, decision, actor, allocation, tasks
    ):
        for cid, state in self.corrections.items():
            item = MembershipCorrection(
                decision_id=decision,
                incident_id=source,
                target_incident_id=target,
                alert_id=alert,
                actor_id=actor.user_id,
                recorded_at=await store.now(),
                sequence=state.sequence + 1,
                reason="所引告警的事件归属已纠正，原答需复核",
            )
            await _save_change(
                store,
                state,
                source_identity(cid, item),
                prepare_membership_correction(state, item),
            )
        if not self.receiver:
            return None
        # Do not sweep up unrelated, previously unreceived target members.
        key = uuid5(decision, "case-follow")
        allocator = Allocator(store, allocation, tasks, actor, key, self.root)
        current = await allocator.allocate(self.receiver, set(), {target: {alert}})
        receipt = await allocator.receipt(
            self.receiver, self.receiver, current, followed_incident_id=target
        )
        added = [
            (part.case_id, part.added_alert_ids)
            for part in receipt.allocations
            if part.added_alert_ids
        ]
        if (
            added != [(current, [alert])]
            or (current != self.receiver) != self.successor
            or sorted(r.incident_id for r in receipt.incident_receivers)
            != self.transfer
        ):
            raise StoreError("membership_preview_changed")
        await record(
            store,
            self.receiver,
            FollowIncident(incident_id=target, operation_key=key),
            actor,
            "case_event_followed",
            receipt,
        )
        return receipt.model_dump(mode="json")


async def case_plan(store, alert, source, target, allocation, tasks, *, lock):
    plan = CasePlan()
    receiver = target["active_case_id"] if target else None
    params = {
        "t": store.tenant_id,
        "a": alert,
        "receiver": receiver,
        "events": [source["id"]] + ([target["id"]] if target else []),
    }
    rows = (
        (
            await store.db.execute(
                text(_CASES + (" FOR UPDATE OF c NOWAIT" if lock else "")), params
            )
        )
        .mappings()
        .all()
    )
    cases = {row["id"]: row for row in rows}
    action = None
    chain = []
    if receiver:
        active = cases[receiver]
        root_id = active["continuation_root_case_id"]
        chain = [
            row
            for row in rows
            if root_id and row["continuation_root_case_id"] == root_id
        ]
        status = await receiving_status(store, target, tasks)
        if not status.can_receive_automatically:
            action = status.reason_code
        elif (
            not root_id
            or cases[root_id]["receiving_case_id"] != receiver
            or target["id"] not in active["links"]
        ):
            action = "not_receiving"
        elif active["source_namespace"] != target["source_namespace"]:
            action = "source_mismatch"
        elif any(row["exclusion"] for row in chain):
            action = "excluded"
        elif any(alert in row["members"] for row in chain):
            action = "existing"
        else:
            plan.receiver, plan.root = receiver, root_id
            plan.successor = len(active["members"]) >= allocation.max_alerts
            action = "successor" if plan.successor else "add"
            if plan.successor:
                sql = """SELECT id FROM socai2.incidents WHERE tenant_id=:t
                            AND active_case_id=:receiver ORDER BY id"""
                plan.transfer = list(
                    (
                        await store.db.execute(
                            text(sql + (" FOR UPDATE NOWAIT" if lock else "")), params
                        )
                    ).scalars()
                )
    for cid, row in cases.items():
        existing = alert in row["members"]
        receiving = cid == plan.receiver and not plan.successor
        state = await read_memory(store, cid)
        affected = []
        for question in state.questions:
            refs = membership_references(question, alert)
            scope = question.origin.scope
            inflow = (
                receiving
                and scope
                and (scope.kind != "selected_alerts" or alert in scope.alert_ids)
            )
            if not refs and not inflow:
                continue
            # The review receipt still targets a closed Case. Its historical
            # question remains as it stood at closure.
            if refs and not inflow and row["handling_status"] != "resolved":
                plan.corrections[cid] = state
            affected.append(
                {
                    "case_id": cid,
                    "question_id": question.question_id,
                    "version": question.version,
                    "reason": "incident_inflow" if inflow else "referenced_member",
                    "references": [r.model_dump(mode="json") for r in refs],
                }
            )
        plan.questions.extend(affected)
        excluded = bool(row["exclusion"])
        if existing or excluded or row["links"] or affected or cid == receiver:
            plan.cases.append(
                {
                    "case_id": cid,
                    "scope_revision": row["scope_revision"],
                    "has_member": existing,
                    "excluded": excluded,
                    "linked_incident_ids": row["links"],
                    "receiver": cid == receiver,
                    "action": action
                    if cid == receiver
                    else "excluded"
                    if excluded
                    else "retain",
                    "transfer_incident_ids": plan.transfer if cid == receiver else [],
                }
            )
        plan.dependencies.append([dict(row), state.sequence])
    return plan
