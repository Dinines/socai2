"""Freeze predecessor locators in the allocation transaction, not in the new Case's evidence."""

from uuid import UUID, uuid5

from pydantic import AwareDatetime, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.exc import MultipleResultsFound

from app.models.socai2 import CaseAssessmentMembers, CaseAssessments

from .baseline_contracts import Contract
from .baseline_store import F, StoreError, digest, encoded
from .investigation_activity_store import read_activity
from .investigation_memory_contracts import AnswerVersion
from .investigation_memory_store import read_memory
from .investigation_replies import case_replies

SCHEMA = "socai2.case-successor-reference.v1"
INVALID = "case_successor_reference_invalid"
_ASSESSMENT = CaseAssessments.__table__
_MEMBERS = CaseAssessmentMembers.__table__


class Topic(Contract):
    case_id: UUID
    sequence: int
    question_key: str
    version: int
    pending: bool
    replies: dict[UUID, str]


class Assessment(Contract):
    case_id: UUID
    assessment_id: UUID
    scope_revision: int
    sha256: str
    replies: dict[UUID, str]


class Activity(Contract):
    case_id: UUID
    artifact_id: UUID
    sha256: str


class Handoff(Contract):
    artifact_id: UUID
    case_id: UUID
    root_case_id: UUID
    previous_case_id: UUID
    previous_scope_revision: int
    previous_memory_sequence: int
    previous_handoff_id: UUID | None
    captured_at: AwareDatetime
    topics: dict[UUID, Topic]
    assessment: Assessment | None
    activity: Activity | None


def _require(ok):
    if not ok:
        raise StoreError(INVALID)


async def _record(store, case) -> Handoff | None:
    if not case["previous_case_id"]:
        return None
    identity = uuid5(case["id"], SCHEMA)
    query = (
        select(F)
        .where(
            *store.where(
                F,
                or_(
                    F.c.id == identity,
                    (F.c.schema_version == SCHEMA) & (F.c.case_id == case["id"]),
                ),
            )
        )
        .limit(2)
    )
    try:
        row = await store.one(query)
    except MultipleResultsFound:
        raise StoreError(INVALID) from None
    if row is None:
        # A continuation created before this schema has no trustworthy cutoff.
        return None
    content = row["content_json"]
    _require(
        row["case_id"] == case["id"]
        and row["id"] == identity
        and row["run_id"] is None
        and row["step_id"] is None
        and row["kind"] == "source_snapshot"
        and row["schema_version"] == SCHEMA
        and row["material_state"] == "complete"
        and row["blob_ref"] is None
        and isinstance(content, dict)
        and row["sha256"] == digest(content)
        and row["size_bytes"] == len(encoded(content))
    )
    try:
        saved = Handoff.model_validate(content)
    except ValidationError:
        raise StoreError(INVALID) from None
    _require(
        saved.case_id == case["id"]
        and saved.artifact_id == identity
        and saved.root_case_id == case["continuation_root_case_id"]
        and saved.previous_case_id == case["previous_case_id"]
        and saved.captured_at == row["captured_at"]
    )
    return saved


async def _assessment(store, case_id, assessment_id):
    if assessment_id is None:
        return None
    a = _ASSESSMENT.c
    row = await store.one(
        select(
            a.id,
            a.revision,
            a.scope_revision,
            a.origin,
            a.conclusion,
            a.reason,
            a.human_verdict,
            a.formed_at,
            a.adopted_by,
            a.adopted_at,
        ).where(
            *store.where(
                _ASSESSMENT,
                a.case_id == case_id,
                a.id == assessment_id,
                a.validity == "accepted",
                a.origin.in_(("model", "human")),
            )
        )
    )
    if row is None:
        return None
    members = (
        await store.db.execute(
            select(_MEMBERS.c.alert_id)
            .where(
                *store.where(
                    _MEMBERS,
                    _MEMBERS.c.case_id == case_id,
                    _MEMBERS.c.assessment_id == assessment_id,
                )
            )
            .order_by(_MEMBERS.c.alert_id)
        )
    ).scalars()
    return {
        **dict(row),
        "id": str(row["id"]),
        "adopted_by": str(row["adopted_by"]) if row["adopted_by"] else None,
        "formed_at": row["formed_at"].isoformat(),
        "adopted_at": row["adopted_at"].isoformat(),
        "alert_ids": [str(member) for member in members],
    }


def _reply_index(replies):
    return {r.reply_id: digest(r.model_dump(mode="json")) for r in replies}


async def save_handoffs(store, receipt, actor):
    # Receipt order is chain order. If one allocation spills twice, the second
    # continuation can read the just-written first one without waiting on a Run.
    for item in receipt.allocations:
        if not item.created or not item.previous_case_id:
            continue
        cid = item.previous_case_id
        previous = await store.case(cid)
        _require(
            previous["continuation_root_case_id"] == receipt.continuation_root_case_id
        )
        inherited = await _record(store, previous)
        state = await read_memory(store, cid)
        replies = await case_replies(store, cid)
        # Same catalog key does not resolve a different analyst's open question.
        # Carry locators, never a prior C1 or a nested predecessor snapshot.
        recent = {q.question_key for q in state.questions}
        topics = (
            {
                qid: ref
                for qid, ref in inherited.topics.items()
                if ref.pending or ref.question_key not in recent
            }
            if inherited
            else {}
        )
        for q in state.questions:
            topics[q.question_id] = Topic(
                case_id=cid,
                sequence=state.sequence,
                question_key=q.question_key,
                version=q.version,
                pending=not q.current_answer
                or q.current_answer.verdict == "unresolved"
                or bool(q.pending_reasons or q.next_step),
                replies=_reply_index(
                    r
                    for r in replies
                    if r.target.kind == "question"
                    and r.target.question_id == q.question_id
                ),
            )
        assessment = inherited.assessment if inherited else None
        aid = previous["current_assessment_id"]
        judgment = await _assessment(store, cid, aid)
        if judgment:
            assessment = Assessment(
                case_id=cid,
                assessment_id=aid,
                scope_revision=previous["scope_revision"],
                sha256=digest(judgment),
                replies=_reply_index(
                    r
                    for r in replies
                    if r.target.kind == "assessment" and r.target.assessment_id == aid
                ),
            )
        activity = inherited.activity if inherited else None
        snapshot = await read_activity(store, "case", cid)
        if snapshot:
            activity = Activity(
                case_id=cid,
                artifact_id=snapshot["artifact_id"],
                sha256=digest(snapshot),
            )
        record = Handoff(
            artifact_id=uuid5(item.case_id, SCHEMA),
            case_id=item.case_id,
            root_case_id=receipt.continuation_root_case_id,
            previous_case_id=cid,
            previous_scope_revision=previous["scope_revision"],
            previous_memory_sequence=state.sequence,
            previous_handoff_id=inherited.artifact_id if inherited else None,
            captured_at=await store.now(),
            topics=topics,
            assessment=assessment,
            activity=activity,
        )
        await store.save_input_artifact(
            item.case_id,
            None,
            record.artifact_id,
            record.model_dump(mode="json"),
            kind="source_snapshot",
            schema=SCHEMA,
            captured_at=record.captured_at,
            refs=[],
            actor_id=actor.user_id,
        )


def _question(q, last):
    # A paused answer is not an applicable one. Keep the original positive and
    # negative locations, including the two ends of any earlier relation.
    scope = last.recheck.scope if last and last.recheck else q.origin.scope
    fields = {
        k: [f.model_dump(mode="json") for f in getattr(last, k)] if last else []
        for k in ("support", "counter")
    }
    return {
        "question_id": str(q.question_id),
        "version": q.version,
        "question_key": q.question_key,
        "origin": q.origin.model_dump(mode="json"),
        "scope": scope.model_dump(mode="json") if scope is not None else None,
        "applicability": q.applicability,
        "last_answer_sequence": last.sequence if last else None,
        "answer": q.current_answer.model_dump(
            mode="json",
            include={
                "sequence",
                "actor_id",
                "recorded_at",
                "verdict",
                "answer",
                "change_reason",
                "gaps",
                "limits",
                "alternatives",
                "disputed",
                "next_step",
            },
        )
        if q.current_answer
        else None,
        **fields,
        "pending_reasons": q.pending_reasons,
        "next_step": q.next_step,
        "pending_inflow_sequences": q.pending_inflow_sequences,
        "pending_revision_sequences": q.pending_revision_sequences,
        "correction_sequences": q.correction_sequences,
    }


async def read_handoff(store, case_id):
    case = await store.case(case_id, lock=False)
    saved = await _record(store, case)
    if saved is None:
        return None
    reply_refs = {}
    anchors = [
        a for a in [*saved.topics.values(), saved.assessment, saved.activity] if a
    ]
    for cid in {saved.previous_case_id, *(a.case_id for a in anchors)}:
        source = await store.case(cid, lock=False)
        _require(
            cid != case_id
            and source["continuation_root_case_id"] == saved.root_case_id
            and source["source_namespace"] == case["source_namespace"]
        )

    memory = {}
    questions = []
    for qid, ref in saved.topics.items():
        locator = (ref.case_id, ref.sequence)
        if locator not in memory:
            last = {}

            def remember(_, change, seen=last):
                if isinstance(change.payload, AnswerVersion):
                    seen[change.payload.question_id] = change.payload

            state = await read_memory(
                store, ref.case_id, ref.sequence, on_change=remember
            )
            memory[locator] = (state, last)
        state, last = memory[locator]
        q = next((item for item in state.questions if item.question_id == qid), None)
        _require(q and q.question_key == ref.question_key and q.version == ref.version)
        questions.append({"case_id": str(ref.case_id), **_question(q, last.get(qid))})
        reply_refs.setdefault(ref.case_id, {}).update(ref.replies)

    assessment = None
    if ref := saved.assessment:
        judgment = await _assessment(store, ref.case_id, ref.assessment_id)
        _require(judgment and digest(judgment) == ref.sha256)
        assessment = {
            "case_id": str(ref.case_id),
            **judgment,
            "scope_changed": judgment["scope_revision"] != ref.scope_revision,
        }
        reply_refs.setdefault(ref.case_id, {}).update(ref.replies)
    statements = []
    for cid, expected in reply_refs.items():
        if not expected:
            continue
        selected = await case_replies(store, cid, reply_ids=expected)
        _require(_reply_index(selected) == expected)
        statements.extend(
            r.model_dump(mode="json", exclude={"author_name_snapshot"})
            for r in selected
        )
    activity = None
    if ref := saved.activity:
        snapshot = await read_activity(store, "case", ref.case_id, ref.artifact_id)
        _require(snapshot and digest(snapshot) == ref.sha256)
        activity = {
            "case_id": str(ref.case_id),
            "scope_revision": snapshot["scope_revision"],
            "statistics": snapshot["statistics"],
            "change": snapshot["delta"]["kind"],
            "change_reasons": snapshot["delta"]["reasons"],
            "result_path": snapshot["policy"]["result_path"],
            "outcomes": [
                [
                    {k: variant[k] for k in ("role", "value", "count")}
                    for variant in group["results"].values()
                ]
                for group in snapshot["groups"].values()
            ],
            "artifact_id": str(ref.artifact_id),
        }
    return {
        "reference": saved.model_dump(mode="json"),
        "questions": questions,
        "assessment": assessment,
        "human_replies": statements,
        "activity": activity,
    }


async def freeze_handoff(store, context):
    handoff = await read_handoff(store, context.case_id)
    if not handoff:
        return context
    update = {**(context.update_context or {}), "predecessor_reference": handoff}
    return context.model_copy(update={"update_context": update})
