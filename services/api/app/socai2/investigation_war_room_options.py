"""Resolve opaque War Room choices from the current case, never from caller pointers."""

from collections import defaultdict
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import column, func, select, true
from sqlalchemy.dialects.postgresql import JSONB

from .baseline_contracts import Question
from .baseline_store import RES, F, R, StoreError
from .investigation_answer_contracts import REVIEW_SCHEMA, CandidatePreview
from .investigation_batch_contracts import RESULT_SCHEMA
from .investigation_candidates import current_candidate
from .investigation_catalog import build_catalog
from .investigation_confirmation import _compatible
from .investigation_memory_contracts import CandidateSource
from .investigation_memory_store import current_materials_match
from .investigation_recheck import material_digest
from .investigation_war_room import catalog_key
from .investigation_war_room_contracts import (
    CandidateEvidence,
    CandidateFeedbackCheck,
    CandidateKnowledgeRef,
    CandidateOption,
    CatalogAnswer,
    CatalogOption,
    RequiredCheck,
)


def candidate_key(case_id, question_id, version, source):
    return uuid5(
        case_id,
        f"war-room:candidate:{question_id}:{version}:{source.kind}:{source.analysis_id}",
    )


async def current_catalog(store, case_id, revision, *, lock):
    # The latest frozen baseline for this scope supplies the directory. Do not
    # fall back to a retired context when its alert material is no longer current.
    query = (
        select(R.c.id)
        .where(
            *store.where(
                R,
                R.c.case_id == case_id,
                R.c.scope_revision == revision,
                R.c.kind == "baseline",
                R.c.state.in_(("running", "completed")),
                R.c.input_artifact_id.is_not(None),
            )
        )
        .order_by(R.c.started_at.desc(), R.c.id.desc())
        .limit(1)
    )
    row = await store.one(query)
    if row is None:
        return None
    run_id = row["id"]
    context_id, context = await store.read_context_record(case_id, run_id)
    catalog = build_catalog(run_id, context_id, context)
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    if not await current_materials_match(store, case_id, pointers, lock=lock):
        return None
    return catalog


def catalog_choices(catalog):
    for item in catalog.questions:
        if item.role == "business":
            yield (
                item.question_id,
                CatalogOption(
                    option_id=catalog_key(
                        catalog.case_id,
                        catalog.run_id,
                        catalog.context_artifact_id,
                        item.question_id,
                    ),
                    run_id=catalog.run_id,
                    text=item.text,
                    evidence_requirements=item.evidence_requirements,
                    scope=item.scope,
                ),
            )


async def catalog_answers(store, catalog):
    """Only expose a unique, accepted answer from the directory's own baseline."""
    row = await store.one(
        select(RES.c.id, RES.c.questions).where(
            *store.where(
                RES,
                RES.c.case_id == catalog.case_id,
                RES.c.source_run_id == catalog.run_id,
                RES.c.kind == "baseline",
                RES.c.validation_state == "accepted",
            )
        )
    )
    if not row or not isinstance(row.get("questions"), list):
        return {}
    answers, seen = {}, set()
    for item in row["questions"]:
        try:
            question = Question.model_validate(item)
        except ValidationError:
            continue
        if question.id in seen:
            answers.pop(question.id, None)
            continue
        seen.add(question.id)
        answers[question.id] = CatalogAnswer(
            result_id=row["id"],
            state=question.state,
            answer=question.answer,
            scope=question.scope,
            evidence_refs=question.evidence_refs,
            limitations=question.limitations,
        )
    return answers


async def candidate_index(store, case_id, question_id=None):
    # Fetch only routing metadata. This index cannot confer eligibility. The
    # immutable review, preparation, run and member bindings are verified again
    # by current_candidate, under lock on submission.
    reviews = func.jsonb_array_elements(F.c.content_json["questions"]).table_valued(
        column("value", JSONB)
    )
    item = reviews.c.value
    query = (
        select(
            F.c.id,
            F.c.schema_version,
            F.c.content_json["analysis_id"].as_string(),
            item["question_id"].as_string(),
            item["version"],
        )
        .select_from(F)
        .join(reviews, true())
        .where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.run_id.is_(None),
                F.c.step_id.is_(None),
                F.c.kind == "source_snapshot",
                F.c.material_state == "complete",
                F.c.schema_version.in_((REVIEW_SCHEMA, RESULT_SCHEMA)),
                item["status"].as_string() == "candidate",
            )
        )
        .order_by(F.c.captured_at.desc(), F.c.id)
    )
    if question_id is not None:
        query = query.where(item["question_id"].as_string() == str(question_id))
    rows = await store.db.execute(query)
    index = defaultdict(list)
    for artifact_id, schema, identity, qid, version in rows:
        try:
            source = CandidateSource(
                kind="single" if schema == REVIEW_SCHEMA else "batch",
                analysis_id=identity,
            )
            key = UUID(qid)
        except (TypeError, AttributeError, ValueError):
            raise StoreError("memory_candidate_invalid") from None
        if (
            type(version) is not int
            or version < 1
            or artifact_id != uuid5(source.analysis_id, schema)
        ):
            raise StoreError("memory_candidate_invalid")
        index[key].append((version, source))
    return index


def candidate_option(case_id, preview: CandidatePreview):
    checks = {check.ref: check for check in preview.answer.checks}
    fields = []
    groups = defaultdict(list)
    for entry in preview.fields:
        check = checks[entry.ref]
        allowed = []
        if entry.inflow_sequence is not None:
            group = groups[entry.inflow_sequence, entry.field.alert_id]
            if entry.field.role == "observation":
                allowed = [
                    finding
                    for finding in ("support", "counter", "unrelated")
                    if _compatible(check.direction, finding, preview.answer.verdict)
                ]
                if allowed:
                    group.append(entry.ref)
        fields.append(
            CandidateEvidence(
                ref=entry.ref,
                field=entry.field,
                inflow_sequence=entry.inflow_sequence,
                direction=check.direction,
                reason=check.reason,
                allowed_findings=allowed,
            )
        )
    if not all(groups.values()):
        raise StoreError("memory_candidate_unavailable")
    return CandidateOption(
        option_id=candidate_key(
            case_id, preview.question_id, preview.version, preview.source
        ),
        run_id=preview.run_id,
        version=preview.version,
        sequence=preview.sequence,
        verdict=preview.answer.verdict,
        answer=preview.answer.answer,
        change_reason=preview.answer.change_reason,
        gaps=preview.answer.gaps,
        next_step=preview.answer.next_step,
        fields=fields,
        feedback_checks=[
            CandidateFeedbackCheck(
                **preview.feedback_sources[item.ref].model_dump(),
                decision=item.decision,
                reason=item.reason,
                impact=item.impact,
            )
            for item in preview.feedback_checks
        ],
        required_checks=[
            RequiredCheck(inflow_sequence=n, alert_id=aid, refs=refs)
            for (n, aid), refs in groups.items()
        ],
    )


async def _knowledge_refs(store, case_id, preview: CandidatePreview) -> list[CandidateKnowledgeRef]:
    from .knowledge_answer import read_answer_basis

    rows = await read_answer_basis(
        store, case_id, preview.source.analysis_id, preview.question_id, preview.version
    )
    refs = []
    for row in rows:
        if not row["current"] or "cited" not in row["actions"] or row["alias"] not in preview.knowledge_refs:
            continue
        view = row["snapshot"]["view"]
        refs.append(
            CandidateKnowledgeRef(
                item_id=row["item_id"],
                alias=row["alias"],
                event_time=view["event_time"],
                triage=view.get("triage"),
                feedback=view.get("feedback"),
            )
        )
    return refs


async def candidate_choices(store, case, state, question, sources):
    if question.pending_revision_sequences:
        return [], "revision_pending"
    if not sources:
        return [], "no_candidate"
    choices = []
    unavailable = "candidate_stale"
    for version, source in sources:
        if question.version != version:
            continue
        try:
            preview = await current_candidate(
                store, case, state, source, question.question_id, lock=False
            )
            option = candidate_option(state.case_id, preview)
            if preview.knowledge_refs and source.kind == "single":
                refs = await _knowledge_refs(store, state.case_id, preview)
                option = option.model_copy(update={"knowledge_refs": refs})
            choices.append(option)
        except StoreError as exc:
            if exc.code in {
                "memory_candidate_invalid",
                "memory_candidate_unavailable",
                "memory_candidate_coverage",
                "memory_recheck_link",
            }:
                unavailable = "no_candidate"
            elif exc.code not in {
                "memory_candidate_stale",
                "memory_field_withdrawn",
                "memory_context_changed",
                "memory_material_changed",
            }:
                raise
    return choices, None if choices else unavailable
