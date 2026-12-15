"""Only C3 and C6 move to evidence-based instructions for new investigations."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from app.socai2 import baseline_context as c1
from app.socai2 import case_followup_input as followup
from app.socai2 import case_model_boundary as boundary
from app.socai2.baseline_store import StoreError, encoded
from pydantic import ValidationError
from test_socai2_case_followup_boundary import fixture
from test_socai2_case_model_boundary import configured as configured  # noqa: PLC0414
from test_socai2_case_model_boundary import prepared_sample
from test_socai2_case_model_boundary import sample as sample  # noqa: PLC0414

KEY = "case_guidance_version"


@pytest.mark.asyncio
async def test_guidance_is_selected_at_capture_and_not_defaulted_on_read(sample, configured):
    previous, _ = prepared_sample(sample)
    payload = previous.model_dump(mode="json")
    assert KEY not in payload
    assert encoded(c1.Context.model_validate(payload).model_dump(mode="json")) == encoded(payload)
    schema = Path(c1.__file__).with_name("baseline_context.schema.json")
    assert json.loads(schema.read_bytes()) == c1.Context.model_json_schema()
    for bad in (None, "unknown"):
        with pytest.raises(ValidationError):
            c1.Context.model_validate({**payload, KEY: bad})

    row = {k: v for k, v in payload.items() if k not in {
        "schema_version", "case_id", "scope", "questions", "omissions", "citation_roles",
        "case_input_profile",
    }}
    row.update(incidents={}, tasks={}, current_assessment=None)
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalar_one=lambda: row)))
    request = SimpleNamespace(comparison_result_id=None, window_start=None, window_end=None)
    fresh = await c1.capture(db, None, previous.case_id, request)
    assert fresh.case_input_profile == configured.case_io.identity
    assert fresh.model_dump(mode="json")[KEY] == c1.GUIDANCE_VERSION
    assert c1.Context.model_validate_json(fresh.model_dump_json()) == fresh


def test_version_preserves_materials_catalogue_and_deep(sample, configured):
    profile = configured.case_io
    original = profile.config
    prior, before, analysis = fixture(copy.deepcopy(sample))
    sample["context"][KEY] = c1.GUIDANCE_VERSION
    fresh, after = prepared_sample(sample)
    assert KEY not in before["case_boundary"]
    assert after["case_boundary"][KEY] == c1.GUIDANCE_VERSION
    assert before["case_boundary"]["profile"] == after["case_boundary"]["profile"]
    assert before["input_ledger"] == after["input_ledger"]
    assert before["source_map"] == after["source_map"]
    initial = boundary.messages(before, prior, [])[0]
    revised = boundary.messages(after, fresh, [])[0]
    assert initial[1:] == revised[1:]
    for old, new in (
        (initial[0]["content"], revised[0]["content"]),
        (before["case_boundary"]["c3_completion"]["system"],
         after["case_boundary"]["c3_completion"]["system"]),
    ):
        assert old.replace(boundary._PRIOR_CLAUSES["C3"], boundary._EVIDENCE_GUIDANCE, 1) == new
        assert boundary._EVIDENCE_GUIDANCE in new

    for stage in ("C6", "Deep"):
        options = {"previous": analysis, "prior_id": UUID(int=1)}
        if stage == "Deep":
            options["question_id"] = prior.questions[0].id
        a = followup.build(stage, prior, before, {}, **options)
        b = followup.build(stage, fresh, after, {}, **options)
        assert a["ready"] and b["ready"]
        assert a["source_map"] == b["source_map"]
        assert a["messages"][1:] == b["messages"][1:]
        if stage == "Deep":
            assert a["messages"] == b["messages"]
        else:
            old = a["messages"][0]["content"]
            new = b["messages"][0]["content"]
            assert old.replace(boundary._PRIOR_CLAUSES[stage], boundary._EVIDENCE_GUIDANCE, 1) == new
            assert boundary._EVIDENCE_GUIDANCE in new
    assert original == profile.config


def test_no_guidance_fallback_for_mixed_receipts_or_unknown_configuration(sample):
    prior, before = prepared_sample(sample)
    sample["context"][KEY] = c1.GUIDANCE_VERSION
    fresh, after = prepared_sample(sample)
    for context, base in ((prior, after), (fresh, before)):
        with pytest.raises(StoreError, match="case_input_profile_changed"):
            boundary.messages(base, context, [])
        with pytest.raises(StoreError, match="case_input_profile_changed"):
            followup.build("C6", context, base, {})
    for bad in (None, "unknown"):
        with pytest.raises(StoreError):
            boundary.selected_profile(fresh.model_copy(update={KEY: bad}))
        conflicting = copy.deepcopy(before)
        conflicting["case_boundary"][KEY] = bad
        with pytest.raises(StoreError):
            boundary.messages(conflicting, prior, [])
    for stage, clause in boundary._PRIOR_CLAUSES.items():
        for incompatible in ("", clause + clause):
            with pytest.raises(StoreError):
                boundary.instruction_clause(incompatible, stage, after["case_boundary"])
