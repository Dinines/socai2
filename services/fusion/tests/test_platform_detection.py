"""RawAlert/source-v1 accepts independent firings and keeps native alerts intact."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from app.models.alert import RawAlert
from app.services.event_schema import validate_raw_alert
from app.services.membership_preview.identity import (
    content_digest,
    freeze,
    identity_issue,
    thaw,
)
from pydantic import ValidationError


def detection(count=3):
    end = datetime.now(UTC)
    seconds = max(60, count) if count > 1 else None
    ids = [str(uuid4()) for _ in range(count)]
    rule = str(uuid4())
    return {
        "schema_version": "v1",
        "identity_version": "source-v1",
        "tenant_id": str(uuid4()),
        "connector_id": str(uuid4()),
        "source": "lyc-platform",
        "connector_type": "lyc-platform",
        "source_alert_id": str(uuid4()),
        "rule_id": rule,
        "rule_name": "Detection",
        "title": "Detection",
        "severity": "high",
        "created_at": end.isoformat(),
        "event_time": end.isoformat(),
        "source_event_ids": ids,
        "field_metadata": {
            "platform_detection": {
                "schema_version": "spirithub.detection.v1",
                "delivery_id": str(uuid4()),
            }
        },
        "raw_event": {
            "alert_version": 1,
            "match_id": str(uuid4()),
            "trigger_event_id": ids[0],
            "rule_version": 2,
            "rule_content_hash": sha256(rule.encode()).hexdigest(),
            "threshold": count,
            "window_count": count,
            "window_seconds": seconds,
            "window_start_at": (end - timedelta(seconds=seconds or 0)).isoformat(),
            "window_end_at": end.isoformat(),
            "detection_sources": [
                {
                    "event_id": event_id,
                    "ingest_id": str(uuid4()),
                    "occurred_at": (end - timedelta(seconds=count - i - 1)).isoformat(),
                    "raw_index": "raw",
                    "raw_document_id": str(uuid4()),
                    "event_index": "events",
                    "event_document_id": event_id,
                }
                for i, event_id in enumerate(ids)
            ],
        },
    }


@pytest.mark.parametrize("count", [1, 3])
def test_detection_identity_evidence_and_delivery_metadata(count):
    message = detection(count)
    verdict = validate_raw_alert(message)
    assert (
        verdict.ok
        and verdict.source_event_id == message["raw_event"]["trigger_event_id"]
    )
    first = RawAlert.model_validate_json(json.dumps(message))
    assert identity_issue(first) is None
    assert thaw(freeze(first)) == first
    assert first.raw_event == message["raw_event"]
    assert first.source_event_ids == message["source_event_ids"]
    message["field_metadata"]["platform_detection"]["delivery_id"] = str(uuid4())
    message["field_metadata"]["delivery_attempt"] = 2
    retry = RawAlert.model_validate(message)
    assert retry.deterministic_id() == first.deterministic_id()
    assert content_digest(retry) == content_digest(first)
    message["raw_event"]["alert_version"] += 1
    changed = RawAlert.model_validate(message)
    assert changed.deterministic_id() == first.deterministic_id()
    assert content_digest(changed) != content_digest(first)
    message["source_alert_id"] = str(uuid4())
    independent = RawAlert.model_validate(message)
    assert independent.deterministic_id() != first.deterministic_id()


def test_external_direct_alert_does_not_take_platform_semantics_from_vendor_fields():
    message = detection()
    message.pop("field_metadata")
    message.pop("connector_id")
    message["raw_event"] = {
        "platform_detection": {},
        "detection_sources": [],
        "rule_version": None,
    }
    assert validate_raw_alert(message).ok
    direct = RawAlert.model_validate(message)
    assert identity_issue(direct) is None
    assert direct.raw_event == message["raw_event"]


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m["field_metadata"]["platform_detection"].pop("delivery_id"),
        lambda m: m["field_metadata"]["platform_detection"].update(
            schema_version="unknown"
        ),
        lambda m: m["raw_event"].pop("rule_version"),
        lambda m: m["raw_event"].pop("alert_version"),
        lambda m: m["raw_event"].pop("detection_sources"),
    ],
)
def test_malformed_envelope_stops_before_consumption(change):
    message = detection()
    change(message)
    assert not validate_raw_alert(message).ok
    with pytest.raises(ValidationError):
        RawAlert.model_validate(message)


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.pop("connector_id"),
        lambda m: m.update(source_alert_id=m["source_event_ids"][0]),
        lambda m: m["source_event_ids"].reverse(),
        lambda m: m["raw_event"].update(rule_version=True),
        lambda m: m["raw_event"].update(trigger_event_id=str(uuid4())),
        lambda m: m["raw_event"].update(window_seconds=None),
        lambda m: m["raw_event"].update(window_count=2),
        lambda m: m["raw_event"].update(threshold=4),
        lambda m: m["raw_event"]["detection_sources"][0].pop("raw_document_id"),
        lambda m: m["raw_event"]["detection_sources"].reverse(),
    ],
)
def test_inconsistent_firing_cannot_reach_fusion(change):
    message = detection()
    change(message)
    with pytest.raises(ValidationError):
        RawAlert.model_validate(message)
