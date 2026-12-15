"""A long view must not hide non-capacity guard rejections."""
from pathlib import Path

import pytest
from app.socai2 import case_group_plan as plan
from app.socai2.baseline_store import StoreError
from app.socai2.runtime_policy import active_policy


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_group_capacity_and_tail_protection(stage, monkeypatch):
    policy = Path(__file__).resolve().parents[3] / "deploy/local-investigation/investigation-policy-case-v1.toml"
    monkeypatch.setenv("SOCAI2_INVESTIGATION_POLICY", str(policy))
    active_policy.cache_clear()
    try:
        messages = [{"role": "user", "content": "材料"}]
        assert plan.capacity_only(messages, stage) is None
        assert plan.check_wire({"messages": messages}, stage)
        messages[0]["content"] = "a" * (plan._MAX_MESSAGE_CHARS + 1)
        assert plan.capacity_only(messages, stage) == "case_group_message_too_large"
        assert not plan.check_wire({"messages": messages}, stage)
        messages[0]["content"] += "末条"
        monkeypatch.setattr(plan, "classify_message", lambda text: "blocked" if "末条" in text else None)
        assert plan.capacity_only(messages, stage) is None
        with pytest.raises(StoreError, match="case_group_message_guard"):
            plan.check_wire({"messages": messages}, stage)
    finally:
        active_policy.cache_clear()
