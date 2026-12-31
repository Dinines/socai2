"""Opt in to an existing, preflighted document index on the dispatcher."""

import json


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate profile field")
    return result


def _profile(raw: bytes) -> dict:
    try:
        profile = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except ValueError:
        raise ValueError("Invalid profile JSON") from None
    if not isinstance(profile, dict) or not profile:
        raise ValueError("Profile must be an object")
    return profile


def enable(memory: bytes, knowledge: bytes) -> tuple[bytes, bytes]:
    """Guard rollout invariants after knowledge_config.load and Vectors.check."""
    current = _profile(memory)
    profile = _profile(knowledge)
    history = profile.get("history")
    purposes = profile.get("purposes")
    if (
        not isinstance(history, dict)
        or history.get("source", "document") != "document"
        or history.get("sync_after_adopted_triage", False) is not False
        or history.get("network_activity") is not None
        or not isinstance(purposes, dict)
        or not isinstance(purposes.get("historical_case_reference"), dict)
        or not purposes["historical_case_reference"]
    ):
        raise ValueError("Expected read-only document history purpose")
    if type(current.get("use_history")) is not bool:
        raise ValueError("Expected explicit memory history switch")
    if current["use_history"]:
        return memory, knowledge
    current["use_history"] = True
    # The full original knowledge file, including whitespace, binds saved references.
    return (
        json.dumps(current, ensure_ascii=False, allow_nan=False) + "\n"
    ).encode(), knowledge
