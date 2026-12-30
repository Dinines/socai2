"""One explicit human decision per version, with optional frozen evidence."""

from uuid import uuid4

from sqlalchemy import select

from .baseline_evidence import citation_roles
from .baseline_semantics import material_event
from .baseline_store import F, StoreError, digest
from .case_attack_chain import (
    VERSION,
    ChainActivity,
    ChainRelation,
    ChainReview,
    ChainReviewReceipt,
    ChainReviewRequest,
)
from .case_attack_store import _checked, _save, read

ACTION = "case_attack_chain_reviewed"
STATES = {
    "confirm": "confirmed",
    "correct": "corrected",
    "exclude": "excluded",
    "supplement": "needs_evidence",
    "needs_evidence": "needs_evidence",
}


def _item_id(request):
    return request.item_id or digest(["manual", str(request.operation_key)])


def _addition(request, items, nodes):
    refs = []
    for selection in request.evidence_from:
        source = items.get(selection.item_id)
        if source is None or selection.index >= len(source.evidence):
            raise StoreError("chain_invalid_selection", 422)
        ref = source.evidence[selection.index]
        if ref not in refs:
            refs.append(ref)
    if request.add_activity:
        return ChainActivity(
            id=_item_id(request),
            manual=True,
            evidence=refs,
            **request.add_activity.model_dump(),
        )
    link = request.add_relation
    if link.left == link.right or link.left not in nodes or link.right not in nodes:
        raise StoreError("chain_invalid_selection", 422)
    return ChainRelation(
        id=_item_id(request),
        manual=True,
        evidence=refs,
        reason=request.reason,
        directed=link.kind != "same_session",
        **link.model_dump(),
    )


def revise(process, request, reviewer, now):
    nodes = {item.id: item for item in process.activities}
    items = {**nodes, **{edge.id: edge for edge in process.relations}}
    if request.item_id:
        item = items.get(request.item_id)
        if not item or max(request.evidence, default=-1) >= len(item.evidence):
            raise StoreError("chain_invalid_selection", 422)
        if not item.manual and request.decision != "confirm" and not request.evidence:
            raise StoreError("chain_invalid_selection", 422)
        indices = request.evidence
    else:
        item = _addition(request, items, nodes)
        indices = list(range(len(item.evidence)))
    selected = [item.evidence[i] for i in indices]
    if isinstance(item, ChainRelation):
        ends = [nodes[item.left], nodes[item.right]]
        if request.stage or request.marks:
            raise StoreError("chain_mark_requires_activity", 422)
        if (
            not item.manual
            and selected
            and any(not any(ref in end.evidence for ref in selected) for end in ends)
        ):
            raise StoreError("chain_both_endpoints_required", 422)
        if request.decision in {"confirm", "correct"} and any(
            end.review in {"excluded", "needs_evidence"} or end.conflicts
            for end in ends
        ):
            raise StoreError("chain_endpoint_unresolved", 409)
    if request.decision == "confirm" and item.conflicts:
        raise StoreError("chain_conflicting_evidence", 409)
    if request.decision == "confirm" and item.review == "excluded":
        raise StoreError("chain_item_excluded", 409)
    if isinstance(item, ChainActivity):
        if request.stage or request.marks:
            if item.kind == "signal" or any(
                ref.role != "observation" for ref in selected
            ):
                raise StoreError("chain_mark_requires_activity", 422)
            if item.conflicts or item.review in {"excluded", "needs_evidence"}:
                raise StoreError("chain_activity_unresolved", 409)
        if request.decision != "confirm":
            for edge in process.relations:
                if item.id in {edge.left, edge.right} and edge.review != "excluded":
                    edge.review = "needs_evidence"
                    edge.annotation = None
        if request.decision == "correct":
            item.stage = request.stage
            item.marks = request.marks.copy()
        elif request.decision != "confirm":
            # Only the version that was explicitly reviewed retains these hypotheses.
            item.stage = None
            item.marks = []
    # An unresolved lead belongs to its own version. Confirming the activity
    # later must not silently adopt the earlier analyst's hypothesis.
    if request.decision != "confirm" or item.review == "needs_evidence":
        item.annotation = request.annotation
    item.review = STATES[request.decision]
    item.carried_from = None
    item.last_review = ChainReview(
        decision=request.decision,
        reason=request.reason,
        reviewer=reviewer,
        reviewed_at=now,
        evidence=indices,
    )
    if request.add_activity:
        process.activities.append(item)
    elif request.add_relation:
        process.relations.append(item)
    return selected


async def _validate(store, chain, refs):
    if not refs:
        return

    async def artifact(identity):
        return _checked(
            await store.one(
                select(F).where(
                    *store.where(
                        F,
                        F.c.id == identity,
                        F.c.case_id == chain.case_id,
                        F.c.run_id == chain.run_id,
                    )
                )
            )
        )

    allowed = {str(chain.context_id)}
    if chain.graph_snapshot_id:
        allowed.update((await artifact(chain.graph_snapshot_id))["input_artifact_ids"])
    for ref in refs:
        if str(ref.artifact_id) not in allowed:
            raise StoreError("chain_evidence_mismatch")
        source = await artifact(ref.artifact_id)
        if ref.role == "source_label":
            if (
                ref.artifact_id != chain.context_id
                or ref.path != f"$.alerts.{ref.alert_id}.alert"
                or source["citation_roles"].get(ref.path) != "source_label"
            ):
                raise StoreError("chain_label_mismatch")
            continue
        roles = citation_roles(source)
        if not ref.fields or any(
            roles.get(path) != "observation"
            or not path.startswith(ref.path + ".fields.")
            for path in ref.fields
        ):
            raise StoreError("chain_evidence_mismatch")
        if ref.material_id:
            member = source["members"][str(ref.alert_id)]
            material = await store.read_material(
                chain.case_id, chain.run_id, ref.material_id
            )
            if (
                member["material_id"] != str(ref.material_id)
                or material["alert_id"] != ref.alert_id
                or material["revision"] != ref.revision
                or material["material_state"] != "complete"
                or digest(material_event(material)[0]) != member["source_sha256"]
            ):
                raise StoreError("chain_material_mismatch")
        elif ref.receipt_id:
            receipt = await artifact(ref.receipt_id)
            if (
                source["state"] != "completed"
                or source["receipt_id"] != str(ref.receipt_id)
                or ref.row is None
                or not 0 <= ref.row < len(receipt.get("rows") or [])
                or not any(
                    r["receipt_row"] == ref.row and ref.path == f"$.rows.{i}.semantics"
                    for i, r in enumerate(source["rows"])
                )
            ):
                raise StoreError("chain_query_mismatch")
        else:
            raise StoreError("chain_evidence_mismatch")


async def review(store, case_id, request: ChainReviewRequest, actor):
    case = await store.case(case_id)
    # Empty optional marks carry no intent and keep earlier operation keys replayable.
    optional = {"marks", "add_activity", "add_relation", "evidence_from"}
    command = request.model_dump(
        mode="json", exclude={key for key in optional if not getattr(request, key)}
    )
    intent = digest([str(case_id), str(actor.user_id), command])
    prior = await store.receipt(case_id, request.operation_key, ACTION)
    if prior:
        if prior["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        return ChainReviewReceipt.model_validate(prior["outcome"])
    if case["handling_status"] not in ("new", "in_progress"):
        raise StoreError("subject_closed")
    view = await read(store, case_id)
    chain = view.chain
    if (
        not chain
        or view.state != "current"
        or view.assessment_id != request.assessment_id
        or request.version_id != chain.version_id
        or request.run_id != chain.run_id
    ):
        raise StoreError("chain_review_stale")
    next_version = chain.model_copy(deep=True)
    refs = revise(next_version.process, request, actor.name, await store.now())
    await _validate(store, chain, refs)
    next_version.previous_id = chain.version_id
    next_version.revision += 1
    next_version.version_id = uuid4()
    next_version.changed_item_id = _item_id(request)
    run = await store.run(case_id, chain.run_id)
    await _save(
        store,
        run,
        next_version.version_id,
        next_version,
        VERSION,
        [chain.version_id, *dict.fromkeys(ref.artifact_id for ref in refs)],
        user=actor.user_id,
    )
    receipt = ChainReviewReceipt(
        case_id=case_id,
        run_id=chain.run_id,
        operation_key=request.operation_key,
        version_id=next_version.version_id,
        previous_id=chain.version_id,
        revision=next_version.revision,
    )
    await store.event(
        case_id,
        request.operation_key,
        actor.snapshot(),
        ACTION,
        {
            "request_hash": intent,
            "outcome": receipt.model_dump(mode="json"),
            "review": request.model_dump(mode="json"),
        },
        [
            (
                "case_id",
                case_id,
                {"chain_version_id": str(chain.version_id)},
                {"chain_version_id": str(next_version.version_id)},
            )
        ],
        activity_reason=request.reason,
    )
    return receipt
