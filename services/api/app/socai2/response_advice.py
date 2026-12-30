"""Single-subject response advice. No execution parameters or side effects."""

from datetime import datetime
from typing import Annotated, Literal, get_args
from uuid import UUID, uuid5

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from .baseline_contracts import Contract
from .enums import BusinessVerdict
from .response_advice_catalog import (
    RULES,
    VERSION,
    Action,
    Category,
    Fact,
    Intent,
    Subject,
    TargetType,
    Verdict,
    Version,
)

Text = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=4000, pattern=r"\S")]
Key = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=512, pattern=r"^\S+$")]
Revision = Annotated[int, Field(strict=True, gt=0)]
Gap = Literal[
    "no_eligible_target",
    "insufficient_evidence",
    "incomplete_scope",
    "invalid_response",
    "generation_failed",
    "generation_unknown",
    "not_generated",
    "source_changed",
]


class AdviceSource(Contract):
    subject_type: Subject
    subject_id: UUID
    run_id: UUID | None
    result_id: UUID | None
    material_revision: Revision | None
    diagnosis_revision: Revision | None
    scope_revision: Annotated[int, Field(strict=True, ge=0)] | None
    assessment_id: UUID | None
    assessment_revision: Revision | None

    @model_validator(mode="after")
    def source_version(self):
        case = self.subject_type == "case"
        if (self.run_id is None) != (self.result_id is None) or (not case and self.run_id is None):
            raise ValueError("incomplete analysis identity")
        if (
            (self.material_revision is not None) != (self.subject_type == "alert")
            or (self.diagnosis_revision is not None) != (self.subject_type == "incident")
            or (self.scope_revision is not None) != case
            or (self.assessment_id is not None) != case
            or (self.assessment_revision is not None) != case
        ):
            raise ValueError("invalid subject revision")
        return self

    def check_target(self, kind: TargetType, ref: str) -> None:
        if kind in get_args(Subject) and (kind != self.subject_type or ref != str(self.subject_id)):
            raise ValueError("subject target must refer to the source itself")

    def item_id(self, sequence: int) -> UUID:
        return uuid5(
            self.subject_id, f"{VERSION}:{self.subject_type}:{self.result_id}:{self.assessment_id}:{sequence}"
        )


class Candidate(Contract):
    """Trusted resolver output only. Facts indicate verified fields, not model assertions."""

    ref: Key
    target_type: TargetType
    facts: frozenset[Fact]
    confirmed: bool
    member_refs: tuple[UUID, ...]
    evidence_ids: frozenset[Key] = Field(min_length=1)
    signal_ids: frozenset[Key] = frozenset()
    address_pair: frozenset[Key] = frozenset()


class Evidence(Contract):
    ref: Key
    role: Literal["observation", "source_label", "prior_analysis", "human_statement"]


class AdviceContext(Contract):
    """Frozen, tenant-scoped maps. Only aliases and selected facts go to the model."""

    source: AdviceSource
    verdict: BusinessVerdict | Literal["true_positive"] | None
    members: frozenset[UUID]
    targets: dict[Key, Candidate]
    evidence: dict[Key, Evidence]
    knowledge: dict[Key, Key]
    playbooks: dict[Key, Key]

    @model_validator(mode="after")
    def scoped_targets(self):
        if (self.verdict == "malicious" and self.source.subject_type == "alert") or (
            self.verdict == "true_positive" and self.source.subject_type != "alert"
        ):
            raise ValueError("verdict belongs to a different subject type")
        if self.source.subject_type == "alert" and self.members:
            raise ValueError("an alert has no member scope")
        for target in self.targets.values():
            self.source.check_target(target.target_type, target.ref)
            if not target.evidence_ids.issubset(self.evidence) or not self.members.issuperset(
                target.member_refs
            ):
                raise ValueError("target outside frozen scope")
            if not target.signal_ids.issubset(target.evidence_ids) or any(
                self.evidence[key].role != "observation" for key in target.signal_ids
            ):
                raise ValueError("monitoring requires target observations")
            if target.address_pair and (
                len(target.address_pair) != 2 or not target.address_pair <= target.signal_ids
            ):
                raise ValueError("incomplete address pair")
            if len(target.member_refs) != len(set(target.member_refs)):
                raise ValueError("duplicate member")
        return self

    @property
    def classification(self) -> Verdict:
        if self.verdict is None:
            return "unknown"
        return "malicious" if self.verdict == "true_positive" else self.verdict

    def eligible(self, target: Candidate, action: Action) -> bool:
        rule = RULES[action]
        if target.target_type not in rule.targets or not target.facts.issuperset(rule.required):
            return False
        if rule.one_of and target.facts.isdisjoint(rule.one_of):
            return False
        if self.classification == "unknown":
            return action in ("verify_activity", "collect_evidence")
        if action == "no_intervention":
            return self.verdict in ("benign", "false_positive") and "missing_material" not in target.facts
        if rule.intervention:
            return (
                self.classification == "malicious"
                and target.confirmed
                and any(self.evidence[key].role == "observation" for key in target.evidence_ids)
            )
        return True

    def choices(self) -> dict[str, list[Action]]:
        """Per-target menu for the dedicated advice session."""
        return {
            key: options
            for key, target in self.targets.items()
            if (options := [code for code in RULES if self.eligible(target, code)])
        }


class AdviceFields(Contract):
    action_type: Action
    priority: Literal["urgent", "high", "normal", "low"]
    risk_level: Literal["low", "medium", "high", "critical", "unknown"]
    instruction: Text
    timing: Text
    reason: Text
    preconditions: tuple[Text, ...] = Field(max_length=12)
    business_impact: Text
    limitations: tuple[Text, ...] = Field(max_length=12)
    verification: Text
    escalation_condition: Text | None
    observation_minutes: Annotated[int, Field(gt=0, strict=True)] | None

    @model_validator(mode="after")
    def action_conditions(self):
        if (self.action_type == "monitor_activity") != (self.observation_minutes is not None):
            raise ValueError("only monitoring requires a positive observation window")
        if self.action_type in ("monitor_activity", "no_intervention") and self.escalation_condition is None:
            raise ValueError("missing escalation condition")
        if RULES[self.action_type].intervention and not self.preconditions:
            raise ValueError("missing intervention preconditions")
        return self


class AdviceChoice(AdviceFields):
    target_id: Key
    evidence_ids: tuple[Key, ...] = Field(min_length=1, max_length=50)
    knowledge_ids: tuple[Key, ...] = Field(max_length=12)
    playbook_ids: tuple[Key, ...] = Field(max_length=12)


class AdviceAnswer(Contract):
    """The sole accepted model output. Array order determines priority of presentation."""

    items: tuple[AdviceChoice, ...] = Field(min_length=1, max_length=3)


class AdviceItem(AdviceFields):
    id: UUID
    sequence: int = Field(strict=True, ge=1, le=3)
    category: Category
    intent: Intent
    target_type: TargetType
    target_ref: Key
    member_refs: tuple[UUID, ...]
    evidence_refs: tuple[Key, ...] = Field(min_length=1, max_length=50)
    knowledge_refs: tuple[Key, ...] = Field(max_length=12)
    playbook_refs: tuple[Key, ...] = Field(max_length=12)

    @model_validator(mode="after")
    def consistent_type(self):
        rule = RULES[self.action_type]
        if (
            self.category != rule.category
            or self.intent != rule.intent
            or self.target_type not in rule.targets
        ):
            raise ValueError("action and target mismatch")
        for refs in (self.member_refs, self.evidence_refs, self.knowledge_refs, self.playbook_refs):
            if len(refs) != len(set(refs)):
                raise ValueError("duplicate reference")
        return self


class ResponseAdvice(AdviceSource):
    schema_version: Version
    generated_at: AwareDatetime | None
    status: Literal["complete", "partial", "unavailable"]
    items: tuple[AdviceItem, ...] = Field(max_length=3)
    gaps: tuple[Gap, ...]

    @model_validator(mode="after")
    def delivery(self):
        if not self.items and not self.gaps:
            raise ValueError("missing gap reason")
        expected = "unavailable" if not self.items else "partial" if self.gaps else "complete"
        if self.status != expected or bool(self.items) != (self.generated_at is not None):
            raise ValueError("inconsistent advice status")
        seen = set()
        for position, item in enumerate(self.items, 1):
            self.check_target(item.target_type, item.target_ref)
            if item.sequence != position or item.id != self.item_id(position):
                raise ValueError("invalid advice identity or order")
            if self.subject_type == "alert" and item.member_refs:
                raise ValueError("alert cannot have members")
            identity = (item.action_type, item.target_ref)
            if identity in seen or (item.action_type == "no_intervention" and len(self.items) != 1):
                raise ValueError("duplicate or contradictory advice")
            seen.add(identity)
        return self


def assemble(
    context: AdviceContext, answer: AdviceAnswer, generated_at: datetime, *, incomplete_scope=False
) -> ResponseAdvice:
    """Restore trusted identities in order. Never promote another choice over a rejected first item."""
    items = []
    source = context.source
    for sequence, choice in enumerate(answer.items, 1):
        target = context.targets.get(choice.target_id)
        if target is None or not context.eligible(target, choice.action_type):
            raise ValueError("action outside target menu")
        if not target.evidence_ids.issuperset(choice.evidence_ids):
            raise ValueError("evidence outside target")
        evidence = [context.evidence[key] for key in choice.evidence_ids]
        rule = RULES[choice.action_type]
        if rule.intervention and not any(item.role == "observation" for item in evidence):
            raise ValueError("intervention requires a cited direct observation")
        if not set(choice.knowledge_ids).issubset(context.knowledge) or not set(choice.playbook_ids).issubset(
            context.playbooks
        ):
            raise ValueError("unknown supplementary reference")
        items.append(
            AdviceItem(
                **choice.model_dump(include=set(AdviceFields.model_fields)),
                id=source.item_id(sequence),
                sequence=sequence,
                category=rule.category,
                intent=rule.intent,
                target_type=target.target_type,
                target_ref=target.ref,
                member_refs=target.member_refs,
                evidence_refs=tuple(item.ref for item in evidence),
                knowledge_refs=tuple(context.knowledge[key] for key in choice.knowledge_ids),
                playbook_refs=tuple(context.playbooks[key] for key in choice.playbook_ids),
            )
        )
    return ResponseAdvice(
        **source.model_dump(),
        schema_version=VERSION,
        generated_at=generated_at,
        status="partial" if incomplete_scope else "complete",
        items=tuple(items),
        gaps=("incomplete_scope",) if incomplete_scope else (),
    )
