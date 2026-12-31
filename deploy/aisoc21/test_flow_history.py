import json

import pytest
from flow_history import enable


def knowledge(**history):
    return (
        json.dumps(
            {
                "history": {"sync_after_adopted_triage": False, **history},
                "purposes": {"historical_case_reference": {"doc_kinds": ["other"]}},
            },
            indent=2,
        ).encode()
        + b"\n"
    )


@pytest.mark.parametrize("source", [{}, {"source": "document"}])
def test_enable_preserves_profile_fingerprint_and_memory_limits(source):
    current = {
        "use_history": False,
        "max_packet_bytes": 4096,
        "max_concurrency": 2,
        "observation_paths": ["/event"],
    }
    original = knowledge(**source)
    memory, index = enable(json.dumps(current).encode(), original)
    assert json.loads(memory) == {**current, "use_history": True}
    assert index == original
    assert enable(memory, index) == (memory, index)


@pytest.mark.parametrize(
    "invalid",
    [
        knowledge(source="alert_reference"),
        knowledge(source=None),
        knowledge(sync_after_adopted_triage=True),
        knowledge(sync_after_adopted_triage=0),
        knowledge(network_activity={}),
        b'{"history": {}, "purposes": {"investigation_guidance": {}}}',
        b'{"history": null}',
    ],
)
def test_reject_unavailable_or_writable_history(invalid):
    with pytest.raises(ValueError):
        enable(b'{"use_history": true}', invalid)


@pytest.mark.parametrize(
    "invalid",
    [b"{}", b'{"use_history": 0}', b'{"use_history": true, "use_history": false}'],
)
def test_require_unambiguous_switch(invalid):
    with pytest.raises(ValueError):
        enable(invalid, knowledge())
