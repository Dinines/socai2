"""Identity and immutable content checks independent of membership policy."""

from uuid import NAMESPACE_URL, uuid5

from app.models.alert import RawAlert
from app.services.event_schema import canonical_source_event_id
from app.services.lake_ingress import decode, json_text
from app.services.receipt_json import (
    canonical_numbers,
    decoded,
    encoded,
    lake_input,
    model_value,
)
from app.services.socai2_projection import digest, input_value


def text_id(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() == value


def domain(alert):
    lake = lake_input(alert)
    namespace = lake["lake_ref"]["source_namespace"] if lake else None
    return alert.tenant_id, alert.source, alert.connector_id, alert.connector_type, namespace


def source_reference(alert):
    """Expose the verified source boundary separately from the storage namespace."""
    return {
        "identity_version": alert.identity_version,
        "source": alert.source,
        "connector_id": str(alert.connector_id) if alert.connector_id else None,
        "connector_type": alert.connector_type,
        "lake_namespace": domain(alert)[-1],
        "source_alert_id": str(alert.source_alert_id) if alert.source_alert_id else None,
        "identity_event_id": alert.identity_event_id,
        "identity_origin": alert.identity_origin,
        "rule_id": alert.rule_id,
    }


def _valid_lake(alert, lake):
    # Same immutable global identity and full-record version as lake_alert_selection.
    raw = alert.raw_event
    ref = lake["lake_ref"]
    doc, _, _, version = decode(raw["source_ocsf_json"].encode())
    uid = doc["metadata"]["uid"]
    subject = uuid5(NAMESPACE_URL, json_text(["socai2.source-subject.v2", "global", "metadata.uid", uid]))
    return (
        text_id(uid)
        and text_id(lake["lake_database"])
        and text_id(ref["source_namespace"])
        and ref["tenant_id"] == str(alert.tenant_id)
        and alert.source_alert_id == subject
        and lake["source_subject_id"] == str(subject)
        and uid == lake["source_event_id"] == alert.external_id
        and alert.source_event_ids == [uid]
        and version == ref["source_version"]
        and canonical_numbers(doc) == canonical_numbers(raw["ocsf_event"])
    )


def identity_issue(alert: RawAlert) -> str | None:
    if not text_id(alert.source) or (alert.connector_type is not None and not text_id(alert.connector_type)):
        return "missing_source_domain"
    if alert.identity_version == "source-v1":
        if not alert.source_alert_id or not alert.source_alert_id.int:
            return "missing_source_identity"
    elif alert.identity_version == "event-v1":
        if (
            not text_id(alert.identity_event_id)
            or not alert.identity_origin
            or (alert.identity_origin != "promotion" and not text_id(alert.rule_id))
            or alert.identity_event_id != canonical_source_event_id(alert.identity_event_id)
            or alert.identity_event_id not in alert.source_event_ids
        ):
            return "unproven_event_identity"
    else:
        # legacy-v1 fingerprints similarities, not a stable delivery identity.
        return "unstable_identity"
    if "lake_ingress" in alert.field_metadata or "source_ocsf_json" in alert.raw_event:
        try:
            lake = lake_input(alert)
            if not lake or alert.identity_version != "source-v1" or not _valid_lake(alert, lake):
                return "unproven_lake_identity"
        except (KeyError, TypeError, ValueError, AttributeError):
            return "unproven_lake_identity"
    return None


def freeze(alert):
    return encoded(model_value(alert))


def thaw(body):
    record = decoded(body)
    # Decimal is needed for lake numbers. Ordinary v1 materials used JSON floats.
    if "lake_ingress" in record["field_metadata"]:
        return RawAlert.model_validate(record)
    return RawAlert.model_validate_json(body)


def content_digest(alert):
    # Fusion regenerates id and created_at. Exclude delivery bookkeeping only
    # at the envelope metadata boundary, never inside a vendor's raw observation.
    if lake := lake_input(alert):
        ref = lake["lake_ref"]
        return digest([lake["lake_database"], ref["source_namespace"], ref["source_version"]])
    content = input_value(alert)
    metadata = content["field_metadata"]
    if "platform_detection" in metadata:
        # A new delivery attempt is not new detection evidence.
        metadata["platform_detection"].pop("delivery_id", None)
    for key in ("retry_count", "delivery_attempt", "received_at", "kafka_offset", "kafka_partition", "kafka_timestamp"):
        metadata.pop(key, None)
    return digest(content)
