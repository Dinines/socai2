"""Immutable reader editions tied to exactly one published result and chain revision."""

import logging
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid5

from pydantic import Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .baseline_context import reference
from .baseline_contracts import Contract
from .baseline_store import RES, F, StoreError, digest
from .case_attack_chain import VERSION, ChainVersion
from .severity_opinion import Opinion
from .subject_risk_opinions import read as read_opinion

SCHEMA = "socai2.case-report-edition.v1"


class ReportSection(Contract):
    key: str
    title: str
    items: list[str]
    refs: list[str]


class CaseReportEdition(Contract):
    case_id: UUID
    run_id: UUID
    result_id: UUID
    report_id: UUID
    chain_version_id: UUID | None
    source_report_id: UUID | None
    kind: Literal["original", "reviewed"]
    created_at: datetime
    sections: list[ReportSection] = Field(min_length=9, max_length=9)
    risk: dict[str, Any]
    reviewer: str | None = None
    reason: str | None = None
    original_id: UUID | None = None
    changes: list[str] = Field(default_factory=list)
    pending: list[str] = Field(default_factory=list)
    assessment_id: UUID | None = None


class CaseReportPage(Contract):
    case_id: UUID
    result_id: UUID
    items: list[CaseReportEdition]


def _checked(row):
    if (
        not row
        or row["material_state"] != "complete"
        or row["blob_ref"] is not None
        or digest(row["content_json"]) != row["sha256"]
    ):
        raise StoreError("report_source_unavailable")
    return row["content_json"]


async def load_sources(store, case_id, result_id):
    result = await store.one(
        select(RES).where(
            *store.where(
                RES,
                RES.c.case_id == case_id,
                RES.c.id == result_id,
                RES.c.kind == "baseline",
            )
        )
    )
    if not result:
        raise StoreError("case_result_not_found", 404)
    report = {}
    if result["report_artifact_id"]:
        row = await store.one(
            select(F).where(
                *store.where(
                    F,
                    F.c.case_id == case_id,
                    F.c.run_id == result["source_run_id"],
                    F.c.id == result["report_artifact_id"],
                    F.c.kind == "report_json",
                )
            )
        )
        if row:
            report = _checked(row)
            if report.get("result_id") != str(result_id):
                raise StoreError("result_delivery_link_invalid")
    return dict(result), report


async def save(store, edition, actor_id=None):
    refs = [
        reference("artifact", item, "execution_receipt")
        for item in (
            edition.original_id,
            edition.chain_version_id,
            edition.source_report_id,
        )
        if item
    ]
    await store.save_input_artifact(
        edition.case_id,
        edition.run_id,
        edition.report_id,
        edition.model_dump(mode="json"),
        kind="report_json",
        schema=SCHEMA,
        captured_at=edition.created_at,
        refs=refs,
        actor_id=actor_id,
    )
    return edition


def _versions(store, case_id, result_id):
    return (
        select(F)
        .join(
            RES,
            (RES.c.tenant_id == F.c.tenant_id)
            & (RES.c.case_id == F.c.case_id)
            & (RES.c.source_run_id == F.c.run_id),
        )
        .where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.kind == "report_json",
                F.c.schema_version == SCHEMA,
                RES.c.id == result_id,
                F.c.content_json["result_id"].astext == str(result_id),
            )
        )
    )


def _parse(row):
    value = CaseReportEdition.model_validate(_checked(row))
    if (value.case_id, value.run_id, value.report_id) != (
        row["case_id"],
        row["run_id"],
        row["id"],
    ):
        raise StoreError("report_identity_mismatch")
    return value


async def read(store, case_id, result_id, report_id):
    row = await store.one(
        _versions(store, case_id, result_id).where(F.c.id == report_id)
    )
    if not row:
        raise StoreError("case_report_not_found", 404)
    return _parse(row)


async def original(store, case_id, result_id):
    return await read(store, case_id, result_id, uuid5(result_id, SCHEMA))


async def editions(store, case_id, result_id):
    rows = await store.db.execute(
        _versions(store, case_id, result_id).order_by(F.c.captured_at, F.c.id)
    )
    return [_parse(row) for row in rows.mappings()]


async def capture(store, run, result_id):
    from .case_report_sections import build_sections

    cid, rid = run["case_id"], run["id"]
    result, report = await load_sources(store, cid, result_id)
    row = await store.one(
        select(F).where(
            *store.where(
                F,
                F.c.case_id == cid,
                F.c.run_id == rid,
                F.c.kind == "attack_chain",
                F.c.schema_version == VERSION,
                F.c.content_json["revision"].as_integer() == 1,
                F.c.content_json["result_id"].astext == str(result_id),
            )
        )
    )
    chain = ChainVersion.model_validate(_checked(row)) if row else None
    if chain and (chain.case_id, chain.run_id, chain.version_id) != (
        cid,
        rid,
        row["id"],
    ):
        raise StoreError("report_chain_mismatch")
    case = await store.case(cid, lock=False)
    risk = {
        "level": case["severity"],
        "reason": None,
        "confirmed": [],
        "potential": [],
        "limitations": [],
        "residual_risks": [],
    }
    try:
        saved = await read_opinion(store, run, "candidate")
        if saved and saved.get("run_id") == str(rid) and saved.get("stage") == "C6":
            opinion = Opinion.model_validate(saved["unit"]["value"])
            risk.update(
                opinion_level=opinion.level,
                reason=opinion.reason,
                confirmed=opinion.impact_basis.confirmed,
                potential=opinion.impact_basis.potential,
                limitations=opinion.limitations,
            )
    except (ValidationError, StoreError, KeyError, TypeError):
        risk["limitations"].append("本轮风险意见不可核实。")
    edition = CaseReportEdition(
        case_id=cid,
        run_id=rid,
        result_id=result_id,
        report_id=uuid5(result_id, SCHEMA),
        kind="original",
        created_at=await store.now(),
        chain_version_id=chain.version_id if chain else None,
        source_report_id=result["report_artifact_id"],
        risk=risk,
        sections=build_sections(result, chain, report=report, risk=risk),
    )
    return await save(store, edition)


async def capture_if_possible(store, run, result_id):
    # Existing C6 and approved-scope reports stay readable if an optional projection fails.
    try:
        async with store.db.begin_nested():
            await capture(store, run, result_id)
    except (KeyError, ValueError, TypeError, StoreError, SQLAlchemyError) as exc:
        logging.getLogger(__name__).warning(
            "report_edition_unavailable type=%s", type(exc).__name__
        )
