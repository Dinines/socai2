"""Key evidence cited by formal answers in a particular saved stage draft."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, JsonValue

from .baseline_contracts import Contract, Scope
from .baseline_store import StoreError, encoded
from .case_data import material_role
from .investigation_catalog import build_catalog
from .investigation_context_inputs import read_frozen_material
from .investigation_memory_contracts import (
    AnswerVersion,
    BoundField,
    FieldRef,
    Verdict,
    Version,
)
from .investigation_recheck import material_digest, verify_continuation
from .investigation_revision import checked_leaf
from .investigation_stage_report import ReportQuestion, StageReportDraft

_INVALID = "report_evidence_invalid"
_SOURCE = "report_evidence_source_mismatch"


class ReportJudgment(Contract):
    question_id: UUID
    version: Version
    question: str
    proposition: str
    answer_sequence: Version
    verdict: Verdict
    answer: str
    gaps: list[str]
    next_step: str | None
    limits: list[str]
    disputed: list[str]
    actor_id: UUID
    recorded_at: AwareDatetime
    method: Literal["manual", "recheck", "direction_review", "candidate_confirmation"]
    run_id: UUID
    context_artifact_id: UUID
    source_question_id: str
    source_question_path: str
    scope: Scope


class EvidenceUse(Contract):
    question_id: UUID
    version: Version
    answer_sequence: Version
    direction: Literal["support", "counter"]


class CitedField(Contract):
    field: BoundField
    uses: list[EvidenceUse]


class ReportEvidence(Contract):
    case_id: UUID
    report_id: UUID
    sequence: Version
    judgments: list[ReportJudgment]
    observations: list[CitedField]
    source_labels: list[CitedField]
    needs_review: list[UUID]
    unanswered: list[UUID]


class ExpandedEvidence(CitedField):
    case_id: UUID
    report_id: UUID
    sequence: Version
    value: JsonValue


def _judgment(q: ReportQuestion, answer: AnswerVersion) -> ReportJudgment:
    origin, review = q.origin, answer.recheck
    # A confirmed candidate may also have undergone a member recheck. Keep
    # who confirmed it separate from which Run supplied the cited fields.
    if answer.confirmation:
        method = "candidate_confirmation"
    elif answer.direction_review:
        method = "direction_review"
    elif review:
        method = "recheck"
    else:
        method = "manual"
    return ReportJudgment(
        question_id=q.question_id,
        version=q.version,
        question=origin.text,
        proposition=origin.proposition,
        answer_sequence=answer.sequence,
        verdict=answer.verdict,
        answer=answer.answer,
        gaps=answer.gaps,
        next_step=answer.next_step,
        limits=answer.limits,
        disputed=answer.disputed,
        actor_id=answer.actor_id,
        recorded_at=answer.recorded_at,
        method=method,
        run_id=review.run_id if review else origin.run_id,
        context_artifact_id=review.context_artifact_id
        if review
        else origin.context_artifact_id,
        source_question_id=review.target_question_id if review else origin.question_key,
        source_question_path=review.target_question_path
        if review
        else origin.source_path,
        scope=review.scope if review else origin.scope,
    )


def _citations(
    draft: StageReportDraft, selected: tuple[UUID, str] | None = None
) -> dict[tuple[UUID, str], CitedField]:
    """Expanding one field only builds the list of uses for that field."""
    fields: dict[tuple[UUID, str], CitedField] = {}
    for q in draft.questions:
        answer = q.answer
        if answer is None:
            continue
        for direction, refs in (
            ("support", answer.support),
            ("counter", answer.counter),
        ):
            for field in refs:
                key = field.material_id, field.path
                if selected is not None and key != selected:
                    continue
                item = fields.get(key)
                if item is None:
                    item = fields[key] = CitedField(field=field, uses=[])
                elif item.field != field or item.uses[-1].question_id == q.question_id:
                    raise StoreError(_INVALID)
                item.uses.append(
                    EvidenceUse(
                        question_id=q.question_id,
                        version=q.version,
                        answer_sequence=answer.sequence,
                        direction=direction,
                    )
                )
    return fields


def report_evidence(draft: StageReportDraft) -> ReportEvidence:
    entries = _citations(draft).values()
    return ReportEvidence(
        case_id=draft.case_id,
        report_id=draft.report_id,
        sequence=draft.sequence,
        judgments=[_judgment(q, q.answer) for q in draft.questions if q.answer],
        observations=[e for e in entries if e.field.role == "observation"],
        source_labels=[e for e in entries if e.field.role == "source_label"],
        needs_review=[
            q.question_id for q in draft.questions if q.status == "needs_review"
        ],
        unanswered=[q.question_id for q in draft.questions if q.status == "unanswered"],
    )


async def _source(store, case_id, contexts, run_id, context_id, key):
    if run_id not in contexts:
        identity, context = await store.read_context_record(case_id, run_id)
        catalog = build_catalog(run_id, identity, context)
        questions = {
            q.question_id: q for q in catalog.questions if q.role == "business"
        }
        from .investigation_catalog import manual_questions

        questions.update(manual_questions(context))
        contexts[run_id] = context, catalog, questions
    context, catalog, questions = contexts[run_id]
    if (
        catalog.case_id != case_id
        or catalog.context_artifact_id != context_id
        or key not in questions
    ):
        raise StoreError(_SOURCE)
    return context, catalog, questions[key]


async def _answer_source(store, case_id, contexts, q):
    origin = q.origin
    source = await _source(
        store,
        case_id,
        contexts,
        origin.run_id,
        origin.context_artifact_id,
        origin.question_key,
    )
    question = source[2]
    if (
        question.source_path != origin.source_path
        or question.text != origin.text
        or question.scope != origin.scope
        or question.evidence_requirements != origin.evidence_requirements
    ):
        raise StoreError(_SOURCE)
    review = q.answer.recheck
    if not review:
        return source
    target = await _source(
        store,
        case_id,
        contexts,
        review.run_id,
        review.context_artifact_id,
        review.target_question_id,
    )
    verify_continuation(
        q,
        review.run_id,
        review.context_artifact_id,
        review.target_question_id,
        source,
        target,
        current=False,
    )
    context, catalog, selected = target
    revision = context.case.get("scope_revision")
    if (
        selected.source_path != review.target_question_path
        or selected.scope != review.scope
        or type(revision) is not int
        or revision != review.scope_revision
        or material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
        != review.material_digest
    ):
        raise StoreError(_SOURCE)
    return target


def _value(row, field):
    value = checked_leaf(row, field.path)
    parts = [p.replace("~1", "/").replace("~0", "~") for p in field.path.split("/")[1:]]
    if (
        str(row["id"]) != str(field.material_id)
        or type(row["revision"]) is not int
        or row["revision"] != field.revision
        or material_role(parts, value) != field.role
    ):
        raise StoreError(_SOURCE)
    return value


class ReportFieldReader:
    """Resolve citations from one verified draft. Group reads by material ID.

    Catalogs and checked question scopes are reusable within the request.
    Keep original rows only for the material currently being expanded.
    """

    def __init__(self, store, draft: StageReportDraft):
        self.store = store
        self.case_id = draft.case_id
        self.questions = {q.question_id: q for q in draft.questions}
        self.contexts = {}
        self.sources = {}
        self.members = {}
        self.material_id = None
        self.rows = {}

    async def _source(self, question_id):
        if question_id not in self.sources:
            context, catalog, question = await _answer_source(
                self.store, self.case_id, self.contexts, self.questions[question_id]
            )
            self.sources[question_id] = context, catalog, set(question.scope.alert_ids)
            if catalog.run_id not in self.members:
                self.members[catalog.run_id] = {a.alert_id: a for a in catalog.alerts}
        return self.sources[question_id]

    async def _row(self, context, catalog, field):
        member = self.members[catalog.run_id][field.alert_id]
        if member.material_id != field.material_id or member.revision != field.revision:
            raise StoreError(_SOURCE)
        if catalog.run_id not in self.rows:
            # A missing row affects all its fields. A missing leaf affects only itself.
            self.rows[catalog.run_id] = None
            self.rows[catalog.run_id] = await read_frozen_material(
                self.store, catalog, member, context
            )
        row = self.rows[catalog.run_id]
        if row is None or str(row["alert_id"]) != str(field.alert_id):
            raise StoreError(_SOURCE)
        return row

    async def value(self, entry: CitedField) -> JsonValue:
        field = entry.field
        if field.material_id != self.material_id:
            self.rows.clear()
            self.material_id = field.material_id
        values = {}
        try:
            for use in entry.uses:
                context, catalog, members = await self._source(use.question_id)
                if field.alert_id not in members:
                    raise StoreError(_SOURCE)
                if catalog.run_id not in values:
                    row = await self._row(context, catalog, field)
                    values[catalog.run_id] = _value(row, field)
            if not values:
                raise StoreError(_SOURCE)
            original = next(iter(values.values()))
            if len(values) > 1 and any(
                encoded(v) != encoded(original) for v in values.values()
            ):
                raise StoreError(_SOURCE)
            return original
        except (
            StoreError,
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            AttributeError,
        ):
            raise StoreError(_SOURCE) from None


async def expand_report_evidence(
    store, draft: StageReportDraft, field: FieldRef
) -> ExpandedEvidence:
    """Only follow a citation that exists in this report, never a live pointer."""
    key = field.material_id, field.path
    entry = _citations(draft, key).get(key)
    if entry is None:
        raise StoreError("report_evidence_not_found", 404)
    original = await ReportFieldReader(store, draft).value(entry)
    return ExpandedEvidence(
        case_id=draft.case_id,
        report_id=draft.report_id,
        sequence=draft.sequence,
        field=entry.field,
        uses=entry.uses,
        value=original,
    )
