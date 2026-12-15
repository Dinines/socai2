"""Real War Room views on explicitly synthetic, versioned investigation inputs."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import investigation_stage_report_store as reports
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_memory_contracts import OpenHumanQuestion
from app.socai2.investigation_stage_report import StageReportRequest
from test_socai2_investigation_inflow import (
    frozen as frozen,  # noqa: PLC0414 -- shared fixture
)
from test_socai2_investigation_inflow import (
    profile as profile,  # noqa: PLC0414 -- shared fixture
)
from test_socai2_investigation_inflow import (
    run as run,  # noqa: PLC0414 -- shared fixture
)
from test_socai2_investigation_memory import answer


async def test_saved_reports_include_manual_questions_without_invented_sources(
    run, monkeypatch
):
    run.context.case["scope_revision"] = 1
    case_id = run.context.case_id
    actor = Actor(user_id=run.actor_id, name=uuid4().hex)
    rows, states = [], {}

    async def save(cid, run_id, artifact_id, content, **kwargs):
        assert cid == case_id and run_id is None
        assert [r["id"] for r in kwargs["refs"]] == [str(run.artifact_id)]
        rows.append(
            {
                "id": artifact_id,
                "content_json": content,
                "blob_ref": None,
                "material_state": "complete",
                "size_bytes": len(encoded(content)),
                "sha256": digest(content),
                "created_by": kwargs["actor_id"],
                "captured_at": kwargs["captured_at"],
            }
        )
        states[run.state.sequence] = run.state.model_copy(deep=True)

    async def read(store, cid, sequence=None):
        assert cid == case_id
        return run.state if sequence is None else states[sequence]

    store = SimpleNamespace(
        case=AsyncMock(return_value={"scope_revision": 1, "handling_status": "open"}),
        receipt=AsyncMock(return_value=None),
        read_context_record=run.read_context_record,
        now=AsyncMock(return_value=datetime.now(UTC)),
        where=lambda table, *args: args,
        db=SimpleNamespace(
            execute=AsyncMock(return_value=SimpleNamespace(mappings=lambda: rows))
        ),
        save_input_artifact=save,
        event=AsyncMock(),
    )
    monkeypatch.setattr(reports, "read_memory", read)
    monkeypatch.setattr(
        reports, "current_materials_match", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(reports, "find_revisions", AsyncMock(return_value=[]))

    async def prepare():
        request = StageReportRequest(
            operation_key=uuid4(),
            run_id=run.run_id,
            context_artifact_id=run.artifact_id,
            expected_sequence=run.state.sequence,
        )
        return await reports.prepare_stage_report(store, case_id, request, actor)

    empty = await reports.read_stage_reports(store, case_id)
    assert empty.report is None and empty.reports == []
    await run.submit(
        OpenHumanQuestion(
            operation_key=uuid4(),
            proposition=uuid4().hex,
            assignee_id=run.actor_id,
        )
    )
    await run.submit(run.question())
    first = await prepare()
    formal = await run.submit(answer(run.state.questions[1], support=[run.field()]))
    second = await prepare()
    page = await reports.read_stage_reports(store, case_id)
    assert [r.report_id for r in page.reports] == [second.report_id, first.report_id]
    assert page.report.report_id == second.report_id
    manual, current = page.report.questions
    assert manual.status == "unanswered" and manual.answer_sequence is None
    assert manual.support == manual.counter == []
    assert current.answer == formal.payload.answer
    assert current.support == formal.payload.support and current.counter == []
    assert current.answer_sequence == formal.payload.sequence
    old = await reports.read_stage_reports(store, case_id, report_id=first.report_id)
    assert old.reports == page.reports and old.report.report_id == first.report_id
    assert all(q.answer is None for q in old.report.questions)
    with pytest.raises(StoreError, match="stage_report_not_found") as missing:
        await reports.read_stage_reports(store, case_id, report_id=uuid4())
    assert missing.value.status == 404
    rows[-1]["sha256"] = "0" * 64
    with pytest.raises(StoreError, match="stage_report_invalid"):
        await reports.read_stage_reports(store, case_id)
    assert len(rows) == store.event.await_count == 2


def test_real_api_only_exports_the_three_review_paths_and_exact_reference_closure():
    import json
    from pathlib import Path

    from investigation_http.main import app

    spec = json.loads(
        (
            Path(__file__).parents[3]
            / "docs/integration/case-war-room-reviews.openapi.json"
        ).read_bytes()
    )
    current = app.openapi()
    prefix = "/api/v1/socai2/cases/{case_id}/war-room/"
    assert {path: set(ops) for path, ops in spec["paths"].items()} == {
        prefix + "stage-reports": {"get"},
        prefix + "direction-reviews": {"get"},
        prefix + "questions/{question_id}/direction-reviews": {"post"},
    }
    for path, methods in spec["paths"].items():
        assert methods == current["paths"][path]
    schemas = {}

    def include(node):
        if isinstance(node, list):
            for entry in node:
                include(entry)
        if not isinstance(node, dict):
            return
        if "$ref" in node:
            assert node["$ref"].startswith("#/components/schemas/")
            name = node["$ref"].split("/")[-1]
            if name not in schemas:
                schemas[name] = current["components"]["schemas"][name]
                include(schemas[name])
        for child in node.values():
            include(child)

    include(spec["paths"])
    assert spec["components"] == {"schemas": schemas}
    assert (
        not {
            "ReviewDirections",
            "DirectionBasis",
            "StageReportDraft",
            "StageReportIndex",
        }
        & schemas.keys()
    )
