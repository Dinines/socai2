"""Append a human review of one frozen case report."""

from uuid import UUID, uuid4

from pydantic import Field, field_validator
from sqlalchemy import select

from app.models import socai2 as m

from .baseline_contracts import Actor, Contract
from .baseline_store import StoreError, digest
from .case_assessment_sources import SOURCES, adopted_result_id
from .case_attack_store import read as read_chain
from .case_report_editions import (
    CaseReportEdition,
    ReportSection,
    load_sources,
    original,
    read,
    save,
)
from .case_report_sections import build_sections

ACTION = "case_report_reviewed"
ASSESS = m.CaseAssessments.__table__


class ReviewReport(Contract):
    operation_key: UUID
    run_id: UUID
    original_id: UUID
    chain_version_id: UUID | None
    assessment_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    conclusion: str | None = Field(None, min_length=1, pattern=r"\S")
    impact: str | None = Field(None, min_length=1, pattern=r"\S")

    @field_validator("reason", "conclusion", "impact")
    @classmethod
    def nonblank(cls, text):
        if text is not None and (not text.strip() or "\x00" in text):
            raise ValueError("Nonblank text required")
        return text


async def _assessment(store, base, assessment_id):
    """A human judgment has no Result source. Verify the predecessor it revised."""
    run = await store.run(base.case_id, base.run_id)
    selected = None
    seen = set()
    while assessment_id and assessment_id not in seen:
        seen.add(assessment_id)
        row = await store.one(
            select(ASSESS).where(
                *store.where(
                    ASSESS,
                    ASSESS.c.case_id == base.case_id,
                    ASSESS.c.id == assessment_id,
                    ASSESS.c.scope_revision == run["scope_revision"],
                    ASSESS.c.validity == "accepted",
                )
            )
        )
        if not row:
            break
        if row["origin"] == "human":
            selected = selected or row
            assessment_id = row["previous_assessment_id"]
            continue
        sources = (
            (
                await store.db.execute(
                    select(SOURCES)
                    .where(
                        *store.where(
                            SOURCES,
                            SOURCES.c.case_id == base.case_id,
                            SOURCES.c.assessment_id == assessment_id,
                        )
                    )
                    .limit(2)
                )
            )
            .mappings()
            .all()
        )
        if selected and adopted_result_id(row, sources) == base.result_id:
            return selected
        break
    raise StoreError("report_assessment_mismatch")


async def _chain(store, base, version_id):
    if version_id is None and base.chain_version_id is None:
        return None
    if version_id is None or base.chain_version_id is None:
        raise StoreError("report_chain_mismatch")
    view = await read_chain(store, base.case_id, base.run_id, version_id)
    chain = view.chain
    if (
        not chain
        or chain.original_id != base.chain_version_id
        or chain.result_id != base.result_id
    ):
        raise StoreError("report_chain_mismatch")
    return chain


def _compose(base, result, report, chain, assessment, body):
    sections = {
        s["key"]: s
        for s in build_sections(result, chain, report=report, risk=base.risk)
    }
    changes, pending = [], []
    if chain is None:
        pending.append("本轮无攻击链，入口与传播路径待核。")
    else:
        if chain.version_id != base.chain_version_id:
            changes.append(f"采用攻击链第 {chain.revision} 版")
        for label, items in [
            ("活动", chain.process.activities),
            ("关系", chain.process.relations),
        ]:
            for i, item in enumerate(items, 1):
                if (
                    chain.version_id != base.chain_version_id
                    and item.last_review
                    and not item.carried_from
                ):
                    changes.append(
                        f"{label}{i} · {item.review} · {item.last_review.reason}"
                    )
                if item.review in {"excluded", "needs_evidence"}:
                    state = "已排除" if item.review == "excluded" else "待补证"
                    pending.append(
                        f"{label}{i} {state}，依赖该项的路径、结论、影响及建议待核。"
                    )
    if pending and chain:
        for key in ("overview", "impact", "recommendations"):
            sections[key]["items"].insert(0, "涉及断链或待补证部分的判断待核。")
    if assessment:
        sections["overview"]["items"].append(
            f"人工判断第 {assessment['revision']} 版 · {assessment['human_verdict']} · {assessment['conclusion']}"
        )
        sections["overview"]["refs"].append(str(assessment["id"]))
    for key, label, value in (
        ("overview", "人工复核结论", body.conclusion),
        ("impact", "人工复核影响", body.impact),
    ):
        if value:
            sections[key]["items"].append(f"{label} · {value}")
            sections[key]["refs"].append(str(body.operation_key))
    reviewed = [ReportSection.model_validate(value) for value in sections.values()]
    before = {s.key: s for s in base.sections}
    changes.extend(f"更新 · {s.title}" for s in reviewed if before.get(s.key) != s)
    return reviewed, changes, pending


async def review(
    store, case_id: UUID, result_id: UUID, body: ReviewReport, actor: Actor
) -> CaseReportEdition:
    case = await store.case(case_id)
    intent = digest(
        [str(case_id), str(result_id), str(actor.user_id), body.model_dump(mode="json")]
    )
    prior = await store.receipt(case_id, body.operation_key, ACTION)
    if prior:
        if prior["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        return await read(store, case_id, result_id, UUID(prior["report_id"]))
    if case["handling_status"] not in ("new", "in_progress"):
        raise StoreError("case_reopen_required")
    base = await original(store, case_id, result_id)
    if (
        base.kind != "original"
        or base.report_id != body.original_id
        or base.run_id != body.run_id
    ):
        raise StoreError("report_identity_mismatch")
    result, report = await load_sources(store, case_id, result_id)
    if (
        result["source_run_id"] != base.run_id
        or result["report_artifact_id"] != base.source_report_id
    ):
        raise StoreError("result_delivery_link_invalid")
    chain = await _chain(store, base, body.chain_version_id)
    assessment = (
        await _assessment(store, base, body.assessment_id)
        if body.assessment_id
        else None
    )
    sections, changes, pending = _compose(base, result, report, chain, assessment, body)
    edition = CaseReportEdition(
        case_id=case_id,
        run_id=base.run_id,
        result_id=result_id,
        report_id=uuid4(),
        chain_version_id=body.chain_version_id,
        source_report_id=base.source_report_id,
        kind="reviewed",
        created_at=await store.now(),
        sections=sections,
        risk=base.risk,
        reviewer=actor.name,
        reason=body.reason,
        original_id=base.report_id,
        changes=changes,
        pending=pending,
        assessment_id=body.assessment_id,
    )
    await save(store, edition, actor_id=actor.user_id)
    await store.event(
        case_id,
        body.operation_key,
        actor.snapshot(),
        ACTION,
        {"request_hash": intent, "report_id": str(edition.report_id)},
        [
            (
                "case_id",
                case_id,
                {"report_id": str(base.report_id)},
                {"report_id": str(edition.report_id)},
            )
        ],
        activity_reason=body.reason,
    )
    return edition
