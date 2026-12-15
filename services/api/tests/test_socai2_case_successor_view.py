"""Capacity and citation boundaries for optional prior-Case material."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_case_model_boundary as base_tests
from app._vendor.llm_contract_rules import _MAX_MESSAGE_CHARS
from app.socai2 import case_model_boundary
from app.socai2.baseline_model_view import blocked, blocked_message
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_c3_passages import VERSION, select_passages
from app.socai2.case_successor_view import KEY, RULE, add_reference, drop_wire_reference
from app.socai2.investigation_reply_context import add_case_replies

configured = base_tests.configured


def _receipt(text):
    return {
        "reply_id": str(uuid4()),
        "created_at": "2026-12-14T00:00:00Z",
        "body": text,
        "target": {"kind": "assessment", "revision": 1},
    }


def _context():
    history = {
        "reference": {"artifact_id": str(uuid4())},
        "questions": [],
        "activity": None,
        "human_replies": [_receipt(uuid4().hex)],
        "assessment": {
            "id": str(uuid4()),
            "origin": "human",
            "conclusion": uuid4().hex,
            "reason": uuid4().hex,
            "human_verdict": "needs_review",
            "formed_at": "2026-12-14T00:00:00Z",
            "scope_changed": False,
            "alert_ids": [str(uuid4())],
        },
    }
    context = SimpleNamespace(
        update_context={
            KEY: history,
            "human_replies": [
                {
                    "reply": _receipt(uuid4().hex),
                    "reason": "assessment",
                    "version_status": "current",
                }
            ],
        }
    )
    messages = [
        {"role": "system", "content": uuid4().hex},
        {"role": "user", "content": uuid4().hex},
    ]
    boundary = {
        "c3_passages": {
            "version": VERSION,
            "parts": [{"kind": "scope", "length": len(messages[1]["content"])}],
        },
        "c3_completion": {"system": messages[0]["content"]},
    }
    add_case_replies(context, messages, boundary, 32768, stage="C3")
    return history, context, messages, boundary


def test_same_case_responses_and_required_material_have_priority():
    _, ctx, messages, boundary = _context()
    original = deepcopy(messages)
    add_reference(ctx, messages, boundary, len(encoded(messages)), stage="C3")
    assert messages == original and all(
        r["reason"] == "input_budget" for r in boundary[KEY]["items"]
    )
    assert all(r["reason"] == "assessment" for r in boundary["human_replies"])


def test_only_available_prior_items_used_without_citable_aliases_or_new_sources():
    history, ctx, messages, boundary = _context()
    old = deepcopy(messages)
    symbol = "Member" + uuid4().hex
    history["human_replies"][0]["body"] = symbol
    boundary["member_aliases"] = {str(uuid4()): symbol}
    add_reference(ctx, messages, boundary, 32768, stage="C3")
    assert [r["reason"] for r in boundary[KEY]["items"]] == ["offered", "input_guard"]
    assert symbol not in messages[1]["content"] and RULE in messages[0]["content"]
    assert history["assessment"]["reason"] in messages[1]["content"]
    assert str(history["assessment"]["id"]) not in messages[1]["content"]
    business, sources = select_passages(
        {"case_boundary": boundary, "source_map": {}}, messages, {}, ["conflicts"]
    )
    assert business == old[1:] and not sources


@pytest.mark.parametrize("field", ["messages", "input"])
def test_full_wire_fallback_keeps_the_exact_original_body_and_source_index(field):
    _, ctx, messages, boundary = _context()
    old = deepcopy(messages)
    add_reference(ctx, messages, boundary, 32768, stage="C3")
    prepared = {"messages": messages, "case_boundary": boundary}
    body = {field: deepcopy(messages)}
    drop_wire_reference(
        body, prepared, "model_token_budget_insufficient", {"context_fits": True}
    )
    assert body[field] == prepared["messages"] == old
    assert boundary["c3_passages"]["body_sha256"] == digest(old[1]["content"])
    assert all(
        "position" not in r and r["reason"] == "model_token_budget_insufficient"
        for r in boundary[KEY]["items"]
    )


def test_changed_section_cannot_be_removed_as_if_it_were_optional():
    _, ctx, messages, boundary = _context()
    add_reference(ctx, messages, boundary, 32768, stage="C3")
    messages[1]["content"] += uuid4().hex
    with pytest.raises(StoreError, match="case_successor_view_mismatch"):
        drop_wire_reference(
            {"messages": messages}, {"case_boundary": boundary}, "wire_budget"
        )


@pytest.mark.parametrize("role", ["system", "user"])
def test_c3_escaped_limit_retains_current_sources_and_completion(role, configured):
    history, ctx, short, sample = _context()
    history["human_replies"] = []
    ctx.case_input_profile = configured.case_io.identity
    limit = case_model_boundary.draft_limit()
    add_reference(ctx, short, sample, limit, stage="C3")
    width = sample[KEY]["length"]
    suffix = RULE if role == "system" else "\n" + short[1]["content"][-width:]
    # The plaintext fits by one character. JSON quotes and escapes cross the cap.
    initial = "a" * (_MAX_MESSAGE_CHARS - len(suffix) - 1)
    assert not blocked(initial) and not blocked_message(initial + suffix)
    assert blocked(initial + suffix)
    system = initial if role == "system" else "s"
    user = initial if role == "user" else "a" * 7
    user = user[:-4] + "\nh\nx"
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    index = {
        "version": VERSION,
        "parts": [
            {"kind": "scope", "length": len(user) - 4},
            {"kind": "heading", "length": 1},
            {"kind": "source", "length": 1, "heading": 1, "ids": ["N1_1"]},
        ],
        "body_sha256": digest(user),
    }
    boundary = {"profile": ctx.case_input_profile, "c3_passages": deepcopy(index)}
    original = deepcopy(messages)
    add_reference(ctx, messages, boundary, limit, stage="C3")
    assert boundary[KEY]["items"][0]["reason"] == "input_guard"
    assert boundary["c3_passages"] == index and messages == original
    prepared = {
        "case_boundary": boundary,
        "messages": messages,
        "source_map": {"N1_1": {}},
    }
    wire, sources = case_model_boundary.messages(prepared, ctx, [])
    business, selected = select_passages(prepared, wire, {}, ["questions"])
    assert business == original[1:] and selected == sources == {"N1_1": {}}
