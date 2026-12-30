"""Validate the platform's completed detection inside a source-v1 alert.

Only the reserved envelope metadata selects this contract. A vendor's raw
document may contain any of the same field names without changing its route.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from app.models.alert import RawAlert


Positive = Annotated[int, Field(strict=True, ge=1)]
Locator = Annotated[str, Field(min_length=1, pattern=r"\S")]


class DetectionReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["spirithub.detection.v1"]
    delivery_id: UUID


class DetectionSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    ingest_id: UUID
    occurred_at: AwareDatetime
    event_index: Locator
    event_document_id: Locator
    raw_index: Locator
    raw_document_id: Locator


class DetectionEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_version: Positive
    match_id: UUID
    trigger_event_id: UUID
    rule_version: Positive
    rule_content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    threshold: Positive
    window_seconds: Annotated[int, Field(strict=True, ge=1, le=604800)] | None
    window_start_at: AwareDatetime
    window_end_at: AwareDatetime
    window_count: Positive
    detection_sources: list[DetectionSource] = Field(min_length=1)


def platform_trigger(payload: dict[str, Any]) -> str:
    """Cheap schema preflight for the Kafka consumer. Deep checks run in RawAlert."""
    receipt = DetectionReceipt.model_validate(
        payload["field_metadata"]["platform_detection"]
    )
    raw = payload.get("raw_event")
    if (
        not receipt.delivery_id.int
        or payload.get("identity_version") != "source-v1"
        or not isinstance(raw, dict)
        or not DetectionEvidence.model_fields.keys() <= raw.keys()
        or not isinstance(raw.get("trigger_event_id"), str)
    ):
        raise ValueError("invalid platform detection envelope")
    return str(UUID(raw["trigger_event_id"]))


def validate_detection(alert: RawAlert) -> None:
    receipt = DetectionReceipt.model_validate(
        alert.field_metadata["platform_detection"]
    )
    evidence = DetectionEvidence.model_validate(alert.raw_event)
    refs = evidence.detection_sources
    ids = [row.event_id for row in refs]
    if (
        alert.identity_version != "source-v1"
        or not alert.tenant_id.int
        or not alert.source_alert_id
        or not alert.source_alert_id.int
        or not alert.connector_id
        or not alert.connector_id.int
        or not receipt.delivery_id.int
        or not evidence.match_id.int
        or "lake_ingress" in alert.field_metadata
        or "severity" not in alert.model_fields_set
        or any(
            not s or s.strip() != s
            for s in (alert.source, alert.connector_type, alert.rule_id)
        )
        or not alert.title.strip()
        or not alert.rule_name
        or not alert.rule_name.strip()
    ):
        raise ValueError("incomplete platform detection identity")
    if (
        alert.source_alert_id in ids
        or evidence.trigger_event_id not in ids
        or len(set(ids)) != len(ids)
        or alert.source_event_ids != [str(i) for i in ids]
        or any(not row.event_id.int or not row.ingest_id.int for row in refs)
        or refs != sorted(refs, key=lambda row: (row.occurred_at, row.event_id))
    ):
        raise ValueError("inconsistent platform detection sources")
    start, end = evidence.window_start_at, evidence.window_end_at
    if (
        alert.event_time != end
        or end - start != timedelta(seconds=evidence.window_seconds or 0)
        or refs[0].occurred_at < start
        or refs[-1].occurred_at != end
        or evidence.window_count != len(refs)
        or evidence.threshold > len(refs)
        or (evidence.window_seconds is None and len(refs) != 1)
        or (evidence.window_seconds is not None and evidence.threshold < 2)
    ):
        raise ValueError("inconsistent platform detection window")
