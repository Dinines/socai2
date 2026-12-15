"""Case writes share capacity allocation and immutable operation receipts."""
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from .baseline_store import C, StoreError, digest
from .case_allocation import Allocator, I, editable, incident_selection, lock_chains
from .case_allocation_contracts import (
    CaseAllocationReceipt,
    CaseMoveReceipt,
    CaseReplacementReceipt,
)
from .case_opening_goal import CaseCreateWithGoal, created_case_id, save_opening


def intent(request, actor):
    return digest({'actor': str(actor.user_id), 'request': request.model_dump(mode='json')})


async def replay(store, case_id, request, actor, action, model):
    previous = await store.receipt(case_id, request.operation_key, action)
    if previous is None:
        return None
    if previous['request_hash'] != intent(request, actor):
        raise StoreError('operation_key_conflict')
    return model.model_validate(previous['outcome'])


async def record(store, case_id, request, actor, action, out):
    await store.event(case_id, request.operation_key, actor.snapshot(), action,
        {'request_hash': intent(request, actor), 'outcome': out.model_dump(mode='json')}, [])
    return out


async def create(store, request, actor, policy, task_policy):
    cid = created_case_id(store.tenant_id, request.operation_key)
    inserted = (await store.db.execute(insert(C).values(id=cid, tenant_id=store.tenant_id,
        continuation_root_case_id=cid, receiving_case_id=cid,
        title=request.title, description=request.description, severity=request.severity,
        severity_source='manual' if request.severity else None, tags=request.tags,
        created_by=actor.user_id).on_conflict_do_nothing(index_elements=[C.c.id]).returning(C.c.id))).scalar_one_or_none()
    await store.case(cid)
    if inserted is None:
        prior = await replay(store, cid, request, actor, 'case_created', CaseAllocationReceipt)
        if prior is None:
            raise StoreError('operation_key_conflict')
        return prior
    allocator = Allocator(store, policy, task_policy, actor, request.operation_key, cid)
    incidents = await incident_selection(store, request.incident_ids, policy.source_page_size)
    current = await allocator.allocate(cid, set(request.alert_ids), incidents, created=True)
    receipt = await allocator.receipt(cid, None, current)
    if isinstance(request, CaseCreateWithGoal):
        await save_opening(store, cid, request, actor, receipt)
    return await record(store, cid, request, actor, 'case_created', receipt)


async def associate(store, case_id, request, actor, policy, task_policy):
    # Check the original receipt even when current receiver is closed/has moved.
    await store.case(case_id, lock=False)
    prior = await replay(store, case_id, request, actor, 'case_associated', CaseAllocationReceipt)
    if prior is not None:
        return prior
    roots = await lock_chains(store, [case_id])
    prior = await replay(store, case_id, request, actor, 'case_associated', CaseAllocationReceipt)
    if prior is not None:
        return prior
    editable(await store.case(case_id), request.expected_scope_revision)
    allocator = Allocator(store, policy, task_policy, actor, request.operation_key, roots[case_id])
    incidents = await incident_selection(store, request.incident_ids, policy.source_page_size)
    current = await allocator.allocate(case_id, set(request.alert_ids), incidents)
    return await record(store, case_id, request, actor, 'case_associated', await allocator.receipt(case_id, case_id, current))


async def replace(store, case_id, request, actor, policy, task_policy):
    prior = await replay(store, case_id, request, actor, 'case_members_replaced', CaseReplacementReceipt)
    if prior is not None:
        return prior
    roots = await lock_chains(store, [case_id])
    prior = await replay(store, case_id, request, actor, 'case_members_replaced', CaseReplacementReceipt)
    if prior is not None:
        return prior
    editable(await store.case(case_id), request.expected_scope_revision)
    allocator = Allocator(store, policy, task_policy, actor, request.operation_key, roots[case_id])
    before = await store.members(case_id)
    source = await allocator.remove(case_id, before - set(request.alert_ids))
    current = await allocator.allocate(case_id, set(request.alert_ids), {})
    allocation = await allocator.receipt(case_id, case_id, current)
    source = source.model_copy(update={'scope_revision': (await store.case(case_id))['scope_revision'],
        'changed': source.changed or any(item.case_id == case_id and item.changed for item in allocation.allocations)})
    out = CaseReplacementReceipt(source=source, allocation=allocation)
    return await record(store, case_id, request, actor, 'case_members_replaced', out)


async def move(store, case_id, request, actor, policy, task_policy):
    if case_id == request.target_case_id:
        raise StoreError('case_move_requires_different_target', 422)
    prior = await replay(store, case_id, request, actor, 'case_members_moved_out', CaseMoveReceipt)
    if prior is not None:
        return prior
    roots = await lock_chains(store, [case_id, request.target_case_id])
    cases = {cid: await store.case(cid) for cid in sorted([case_id, request.target_case_id])}
    prior = await replay(store, case_id, request, actor, 'case_members_moved_out', CaseMoveReceipt)
    if prior is not None:
        return prior
    source, target = cases[case_id], cases[request.target_case_id]
    editable(source, request.expected_source_scope_revision)
    editable(target, request.expected_target_scope_revision)
    if source['source_namespace'] is None or target['source_namespace'] is None:
        raise StoreError('case_source_scope_unverified')
    if source['source_namespace'] != target['source_namespace']:
        raise StoreError('case_source_namespace_mismatch')
    selected = set(request.alert_ids)
    if not selected <= await store.members(case_id):
        raise StoreError('case_move_member_not_in_source')
    target_root = roots[request.target_case_id]
    # lock_chains holds the root through allocation. Removing members first
    # would make room for them in the source even if it was full.
    root = cases.get(target_root) or await store.case(target_root)
    if root['receiving_case_id'] == case_id:
        raise StoreError('case_move_requires_different_target', 422)
    allocator = Allocator(store, policy, task_policy, actor, request.operation_key, target_root)
    removed = await allocator.remove(case_id, selected)
    current = await allocator.allocate(request.target_case_id, selected, {}, membership_source='move')
    allocation = await allocator.receipt(request.target_case_id, request.target_case_id, current)
    removed = removed.model_copy(update={'scope_revision': (await store.case(case_id))['scope_revision']})
    out = CaseMoveReceipt(source=removed, allocation=allocation, moved_alert_ids=sorted(selected))
    await record(store, request.target_case_id, request, actor, 'case_members_moved_in', out)
    return await record(store, case_id, request, actor, 'case_members_moved_out', out)


async def _automatic_selection(store, root, case_id, incident_id, task_policy, incident_policy):
    """Recheck the receiver and all incident members under lock, before allocation."""
    from .analysis_incident_executor import IncidentTaskPolicy
    from .case_incident_material import freeze, source_sql

    if not isinstance(incident_policy, IncidentTaskPolicy):
        return None
    await store.case(case_id)
    event = await store.one(select(I.c.id).where(*store.where(I, I.c.id == incident_id)).with_for_update())
    if event is None:
        return None
    require_delivery = getattr(incident_policy, "activity", None) is None
    params = {"tenant": store.tenant_id, "root": root, "case": case_id,
              "incident": incident_id, "window": task_policy.automatic_window_seconds}
    delivery_columns = ""
    if require_delivery:
        # Legacy policies require an I receipt from the very same statement snapshot.
        params["incident_limit"] = incident_policy.max_alerts_per_diagnosis
        delivery_columns = f""", {source_sql()} AS candidate,
            ARRAY(SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=:tenant AND case_id=:case) AS owned"""
    sql = f"""
    WITH members AS MATERIALIZED (
        SELECT ia.alert_id, a.source_namespace
        FROM socai2.incident_alerts ia
        LEFT JOIN socai2.alerts a ON a.tenant_id=ia.tenant_id AND a.id=ia.alert_id
        WHERE ia.tenant_id=:tenant AND ia.incident_id=:incident
    ), chain AS MATERIALIZED (
        SELECT id FROM socai2.cases WHERE tenant_id=:tenant AND continuation_root_case_id=:root
    )
    SELECT ARRAY(SELECT alert_id FROM members) AS members{delivery_columns}
    FROM socai2.incidents i
    JOIN socai2.case_incidents ci ON ci.tenant_id=i.tenant_id AND ci.incident_id=i.id AND ci.case_id=i.active_case_id
    JOIN socai2.cases c ON c.tenant_id=ci.tenant_id AND c.id=ci.case_id
    JOIN socai2.cases root ON root.tenant_id=c.tenant_id AND root.id=c.continuation_root_case_id
    JOIN socai2.analysis_subject_state s ON s.tenant_id=c.tenant_id AND s.subject_type='case' AND s.subject_id=c.id
    WHERE i.tenant_id=:tenant AND i.id=:incident AND i.active_case_id=:case
      AND root.id=:root AND root.receiving_case_id=c.id AND c.handling_status<>'resolved'
      AND statement_timestamp() < coalesce(s.last_normal_completed_at,c.created_at) + make_interval(secs => :window)
      AND c.source_namespace=i.source_namespace
      AND NOT EXISTS (SELECT 1 FROM members WHERE source_namespace IS DISTINCT FROM i.source_namespace)
      AND EXISTS (
          SELECT alert_id FROM members
          EXCEPT SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=:tenant AND case_id IN (SELECT id FROM chain)
          EXCEPT SELECT alert_id FROM socai2.case_alert_exclusions WHERE tenant_id=:tenant AND case_id IN (SELECT id FROM chain)
      )"""
    row = (await store.db.execute(text(sql), params)).mappings().one_or_none()
    if row is None or (require_delivery and freeze(incident_id, row["candidate"], row["owned"])[0] is None):
        return None
    return {incident_id: set(row["members"])}


async def follow(store, case_id, incident_id, request, actor, policy, task_policy, *, automatic=False, incident_policy=None):
    """Receive eligible members and record affected questions in the allocation transaction."""
    prior = await replay(store, case_id, request, actor, 'case_event_followed', CaseAllocationReceipt)
    if prior is not None:
        return prior
    roots = await lock_chains(store, [case_id])
    prior = await replay(store, case_id, request, actor, 'case_event_followed', CaseAllocationReceipt)
    if prior is not None:
        return prior
    if automatic:
        incidents = await _automatic_selection(store, roots[case_id], case_id, incident_id, task_policy, incident_policy)
        if incidents is None:
            return None
    else:
        event = await store.one(select(I).where(*store.where(I, I.c.id == incident_id)))
        if event is None:
            raise StoreError('case_incident_not_found', 404)
        from .case_relationship_reader import receiving_status
        status = await receiving_status(store, event, task_policy)
        if event['active_case_id'] != case_id or not status.can_receive_automatically:
            return None
        incidents = await incident_selection(store, [incident_id], policy.source_page_size)
        event = await store.one(select(I).where(*store.where(I, I.c.id == incident_id)).with_for_update())
        if event['active_case_id'] != case_id:
            return None
    allocator = Allocator(store, policy, task_policy, actor, request.operation_key, roots[case_id])
    current = await allocator.allocate(case_id, set(), incidents)
    receipt = await allocator.receipt(case_id, case_id, current, followed_incident_id=incident_id)
    return await record(store, case_id, request, actor, 'case_event_followed', receipt)
