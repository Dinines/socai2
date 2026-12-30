"""One explicit model pass over a saved packet, with no automatic adoption."""

from datetime import datetime, timedelta
from time import monotonic

from . import knowledge_answer
from .baseline_store import StoreError
from .investigation_answer_contracts import (
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    REVIEW_SCHEMA,
    MemoryFollowupRequest,
)
from .investigation_answer_gateway import execute_call, prepare_call
from .investigation_answer_review import prepare_questions, review_answers
from .investigation_answer_store import (
    ACTION,
    analysis_id_for,
    artifact_id,
    followup_id_for,
    make_receipt,
    prior_claim,
    read_analysis,
    save_part,
)
from .investigation_catalog import build_catalog
from .investigation_context import read_context
from .investigation_context_history import current_history
from .investigation_followup import prepare_followup, review_followup
from .investigation_memory_store import current_materials_match, read_memory
from .investigation_periodic import request_intent
from .investigation_recheck import material_digest
from .investigation_task_budget import claim_budget, execution_origin


async def _current(store, case, context, pointers):
    # The caller holds the case lock. The digest includes the whole frozen
    # membership, even for a question that mentions only selected alerts.
    return (
        case["handling_status"] != "resolved"
        and context.scope_revision == case["scope_revision"]
        and context.sequence == (await read_memory(store, context.case_id)).sequence
        and await current_materials_match(store, context.case_id, pointers)
        and await current_history(store,context)
    )


async def analyze_context(service, tenant_id, case_id, command, actor, gateway):
    followup = isinstance(command, MemoryFollowupRequest)
    identity = (
        followup_id_for(case_id, command.analysis_id)
        if followup
        else analysis_id_for(case_id, command.prepared_artifact_id)
    )
    key = command.operation_key
    async with service.transaction(tenant_id) as store:
        origin = await execution_origin(service, store, case_id, actor, command)
        intent = request_intent(case_id, actor.user_id, command, origin)
        case = await store.case(case_id)
        prior = await prior_claim(store, case_id, identity, key, intent)
        if prior is not None:
            return prior
        parent = (
            await read_analysis(store, case_id, command.analysis_id)
            if followup
            else None
        )
        prepared_id = (
            parent.prepared_artifact_id if parent else command.prepared_artifact_id
        )
        context = await read_context(store, case_id, prepared_id)
        original_id, original = await store.read_context_record(case_id, context.run_id)
        if original_id != context.context_artifact_id:
            raise StoreError("memory_context_changed")
        catalog = build_catalog(context.run_id, original_id, original)
        pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
        if not await _current(store, case, context, pointers):
            raise StoreError("memory_context_changed")
        decision = await claim_budget(store, context, command, actor, parent=parent)
        started = await store.now()

    if parent is None:
        messages, mapping, schema = prepare_questions(context)
        targets = None
    else:
        messages, mapping, schema, targets = prepare_followup(context, parent)
    reserve = decision.final_reservation if decision else None
    gateway, request = await prepare_call(
        service,
        tenant_id,
        gateway,
        messages,
        schema,
        started,
        parent=parent,
        limits=decision.limits if decision else None,
        used=[step.step() for step in decision.baseline] if decision else (),
        reservation=reserve,
    )
    if parent is not None:
        request["followup_targets"] = targets
    deadline = datetime.fromisoformat(request["deadline_at"])
    if reserve:
        deadline -= timedelta(seconds=reserve["seconds"])
    async with service.transaction(tenant_id) as store:
        case = await store.case(case_id)
        prior = await prior_claim(store, case_id, identity, key, intent)
        if prior is not None:
            return prior
        # A task may have bound this Run while the independent request was
        # being measured. Never submit a wire metered under different limits.
        if (
            await claim_budget(store, context, command, actor, parent=parent)
            != decision
        ):
            raise StoreError("memory_analysis_already_claimed")
        if not await _current(store, case, context, pointers):
            raise StoreError("memory_context_changed")
        before_claim = monotonic()
        now = await store.now()
        if deadline <= now:
            raise StoreError(
                "final_model_time_reserved" if reserve else "deadline_reached", 422
            )
        claim = {
            "operation_key": str(key),
            "prepared_artifact_id": str(context.artifact_id),
            "run_id": str(context.run_id),
            "sequence": context.sequence,
            "scope_revision": context.scope_revision,
            "material_digest": pointers,
            "request": request,
            "mapping": mapping,
        }
        source_id = context.artifact_id
        if origin is not None:
            claim["service_origin"] = origin.model_dump(mode="json")
        if parent is not None:
            claim["parent_analysis_id"] = str(command.analysis_id)
            source_id = artifact_id(command.analysis_id, REVIEW_SCHEMA)
        await save_part(
            store,
            case_id,
            actor.user_id,
            identity,
            REQUEST_SCHEMA,
            claim,
            source_id,
            now,
        )
        selected = {}
        if request.get("cite_history"):
            selected = await knowledge_answer.record_selection(store, context, identity, request)
        await store.event(
            case_id,
            key,
            actor.snapshot(),
            ACTION,
            {"request_hash": intent, "analysis_id": str(identity)},
            [],
        )

    # The intent is durable before any generation. Never poll or retry a
    # possibly executed call, even if the client has timed out.
    remaining = (deadline - now).total_seconds() - (monotonic() - before_claim)
    response = await execute_call(gateway, request, remaining)
    async with service.transaction(tenant_id) as store:
        await save_part(
            store,
            case_id,
            actor.user_id,
            identity,
            RESPONSE_SCHEMA,
            {"response": response},
            identity,
            await store.now(),
        )

        if selected:
            await knowledge_answer.record_delivery(store, identity, selected, response["execution"])

    changes = []
    if response["execution"] != "returned" or response["error"] is not None:
        # A transport failure is not a new judgment about the old evidence.
        questions = parent.questions if parent else []
        issues = [response["error"] or "model_result_unavailable"]
    elif parent is None:
        questions, issues = review_answers(response["content"], context, mapping)
    else:
        questions, issues, changes = review_followup(
            response["content"], context, parent, targets
        )
    async with service.transaction(tenant_id) as store:
        case = await store.case(case_id)
        current = await _current(store, case, context, pointers)
        freshness = "current" if current else "stale"
        review = {
            "questions": [q.model_dump(mode="json") for q in questions],
            "issues": issues,
            "freshness": freshness,
        }
        if parent is not None:
            review["changes"] = [change.model_dump(mode="json") for change in changes]
        await save_part(
            store,
            case_id,
            actor.user_id,
            identity,
            REVIEW_SCHEMA,
            review,
            artifact_id(identity, RESPONSE_SCHEMA),
            await store.now(),
        )
        if selected:
            await knowledge_answer.record_citations(store, identity, selected, questions, response)
        return make_receipt(
            identity, response["execution"], freshness, questions, issues
        )
