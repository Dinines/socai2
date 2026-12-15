"""Read-only stage drafts from a whole-Case C1 and a fixed prefix of formal memory."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from .baseline_context import Omission
from .baseline_contracts import Contract, Scope
from .baseline_store import StoreError, digest
from .investigation_catalog import CatalogAlert, InvestigationCatalog
from .investigation_memory_contracts import (
    AnswerVersion,
    BoundField,
    CaseMemory,
    CheckedMember,
    CheckedReplacement,
    PendingRevision,
    QuestionMemory,
    QuestionOpened,
    Text,
    Verdict,
    Version,
)

SCHEMA = "socai2.investigation-stage-report.v1"
ACTION = "investigation_stage_report_prepared"


class StageReportRequest(Contract):
    operation_key: UUID
    run_id: UUID
    context_artifact_id: UUID
    expected_sequence: int = Field(strict=True, ge=0, lt=2**63)


class StageReportReceipt(Contract):
    report_id: UUID
    sequence: Version
    scope_revision: Version


class QuestionPosition(Contract):
    question_id: UUID
    version: Version
    answer_sequence: Version | None


class ReportBasis(StageReportReceipt):
    case_id: UUID
    run_id: UUID
    context_artifact_id: UUID
    actor_id: UUID
    captured_at: AwareDatetime

    def receipt(self) -> StageReportReceipt:
        return StageReportReceipt(
            report_id=self.report_id,
            sequence=self.sequence,
            scope_revision=self.scope_revision,
        )


class StageReportIndex(ReportBasis):
    """Only pin positions and a digest. The source records own the actual answers."""

    questions: list[QuestionPosition] = Field(min_length=1)
    report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReportQuestion(Contract):
    question_id: UUID
    version: Version
    origin: QuestionOpened
    status: Verdict | Literal["unanswered", "needs_review"]
    answer: AnswerVersion | None
    previous_answer_sequence: Version | None
    pending_reasons: list[str]
    next_step: str | None
    pending_inflow_sequences: list[Version]
    pending_revision_fields: list[PendingRevision]
    correction_sequences: list[Version]
    checked_members: list[CheckedMember]
    checked_replacements: list[CheckedReplacement]


class ReportMember(CatalogAlert):
    support_for: list[UUID] = Field(default_factory=list)
    counter_for: list[UUID] = Field(default_factory=list)
    checked_for: list[UUID] = Field(default_factory=list)
    pending_for: list[UUID] = Field(default_factory=list)


class StageReportDraft(ReportBasis):
    publication: Literal["draft"] = "draft"
    scope: Scope
    questions: list[ReportQuestion]
    members: list[ReportMember]
    omissions: list[Omission]

    def index(self) -> StageReportIndex:
        return StageReportIndex(
            **self.model_dump(include=set(ReportBasis.model_fields)),
            questions=[
                QuestionPosition(
                    question_id=q.question_id,
                    version=q.version,
                    answer_sequence=q.answer.sequence if q.answer else None,
                )
                for q in self.questions
            ],
            report_sha256=digest(self.model_dump(mode="json")),
        )


class StageQuestionView(Contract):
    question_id: UUID
    version: Version
    proposition: Text
    status: Literal["supported", "refuted", "unresolved", "needs_review", "unanswered"]
    answer_sequence: Version | None
    answer: Text | None
    support: list[BoundField]
    counter: list[BoundField]
    gaps: list[Text]
    pending_reasons: list[Text]
    next_step: Text | None


class StageReportSummary(StageReportReceipt):
    run_id: UUID
    captured_at: AwareDatetime


class StageReportView(StageReportSummary):
    publication: Literal["draft"]
    questions: list[StageQuestionView] = Field(min_length=1)


class StageReportPage(Contract):
    case_id: UUID
    reports: list[StageReportSummary]
    report: StageReportView | None


def report_summary(source: ReportBasis) -> StageReportSummary:
    return StageReportSummary(
        report_id=source.report_id,
        run_id=source.run_id,
        sequence=source.sequence,
        scope_revision=source.scope_revision,
        captured_at=source.captured_at,
    )


def report_view(draft: StageReportDraft) -> StageReportView:
    questions = []
    for question in draft.questions:
        answer = question.answer
        questions.append(
            StageQuestionView(
                question_id=question.question_id,
                version=question.version,
                proposition=question.origin.proposition,
                status=question.status,
                answer_sequence=answer.sequence if answer else None,
                answer=answer.answer if answer else None,
                support=answer.support if answer else [],
                counter=answer.counter if answer else [],
                gaps=answer.gaps if answer else [],
                pending_reasons=question.pending_reasons,
                next_step=question.next_step,
            )
        )
    return StageReportView(
        **report_summary(draft).model_dump(),
        publication=draft.publication,
        questions=questions,
    )


def _question(q: QuestionMemory) -> ReportQuestion:
    answer = q.current_answer
    previous = q.previous_answer_sequences
    return ReportQuestion(
        question_id=q.question_id,
        version=q.version,
        origin=q.origin,
        status=answer.verdict if answer else q.applicability,
        answer=answer,
        previous_answer_sequence=previous[-1] if previous else None,
        pending_reasons=q.pending_reasons,
        next_step=q.next_step,
        pending_inflow_sequences=q.pending_inflow_sequences,
        pending_revision_fields=q.pending_revision_fields,
        correction_sequences=q.correction_sequences,
        checked_members=q.checked_members,
        checked_replacements=q.checked_replacements,
    )


def assemble_report(
    state: CaseMemory,
    catalog: InvestigationCatalog,
    *,
    report_id: UUID,
    scope_revision: int,
    actor_id: UUID,
    captured_at: datetime,
) -> StageReportDraft:
    if not state.questions:
        raise StoreError("stage_report_no_questions", 422)
    members = {a.alert_id: ReportMember(**a.model_dump()) for a in catalog.alerts}
    if (
        catalog.case_id != state.case_id
        or catalog.scope.kind != "whole_case"
        or not members
        or len(members) != len(catalog.alerts)
        or set(catalog.scope.alert_ids) != members.keys()
    ):
        raise StoreError("stage_report_scope_mismatch")

    arrivals = {b.sequence: {m.alert_id for m in b.added} for b in state.inflows}
    corrections = {c.sequence: c.field for c in state.corrections}
    questions = [_question(q) for q in state.questions]
    for q in questions:
        answer = q.answer
        origin_ids = (
            set(q.origin.scope.alert_ids) if q.origin.scope is not None else set()
        )
        if not origin_ids <= members.keys():
            raise StoreError("stage_report_scope_mismatch")
        if answer:
            scope = answer.recheck.scope if answer.recheck else q.origin.scope
            if (
                scope is None
                or not set(scope.alert_ids) <= members.keys()
                or (
                    scope.kind == "whole_case"
                    and set(scope.alert_ids) != members.keys()
                )
            ):
                raise StoreError("stage_report_scope_mismatch")
            for aid in {f.alert_id for f in answer.support}:
                members[aid].support_for.append(q.question_id)
            for aid in {f.alert_id for f in answer.counter}:
                members[aid].counter_for.append(q.question_id)

        # A completed check can be unrelated to the proposition. Never use its
        # presence, or even its historical direction, as a current citation.
        checked = {c.field.alert_id for c in q.checked_members}
        checked.update(c.field.alert_id for c in q.checked_replacements)
        pending = {p.previous.alert_id for p in q.pending_revision_fields}
        for seq in q.pending_inflow_sequences:
            ids = arrivals[seq]
            if q.origin.scope is not None and q.origin.scope.kind == "selected_alerts":
                ids = ids & origin_ids
            pending.update(ids)
        if q.status == "needs_review":
            for seq in q.correction_sequences:
                if seq > (q.previous_answer_sequence or 0):
                    field = corrections[seq]
                    pending.add(state._used[(field.material_id, field.path)])
        if not (pending | checked) <= members.keys():
            raise StoreError("stage_report_scope_mismatch")
        for aid in checked:
            members[aid].checked_for.append(q.question_id)
        for aid in pending:
            members[aid].pending_for.append(q.question_id)

    return StageReportDraft(
        report_id=report_id,
        case_id=state.case_id,
        run_id=catalog.run_id,
        context_artifact_id=catalog.context_artifact_id,
        sequence=state.sequence,
        scope_revision=scope_revision,
        actor_id=actor_id,
        captured_at=captured_at,
        scope=catalog.scope,
        questions=questions,
        members=list(members.values()),
        omissions=catalog.omissions,
    )
