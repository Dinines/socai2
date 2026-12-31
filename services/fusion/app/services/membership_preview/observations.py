"""Source-bound projections from one RawAlert, with exact evidence paths."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.models.alert import RawAlert
from app.services.lake_alert_selection import field
from app.services.lake_ingress import ABSENT, BLOCKED, epoch_time
from app.services.raw_data import decode_raw_data
from app.services.receipt_json import lake_input
from app.services.received_fields import nested, parse_received_time

from .identity import domain, text_id
from .policy import (
    ACTIVITY,
    OCSF_FIELDS,
    OUTCOME,
    ROOTS,
    SESSION,
    TRIGGER,
    TRIGGER_PATH,
    MembershipPolicy,
    SourceContract,
)


@dataclass
class Observation:
    alert: RawAlert
    contract: SourceContract | None
    at: datetime | None
    time_issue: str | None
    values: dict
    paths: dict
    gaps: dict
    conflicts: list[str]
    outcome_present: bool

    def clock(self):
        return {
            "event_time": self.at.isoformat() if self.at is not None else None,
            "reported_event_time": self.alert.event_time.isoformat() if self.alert.event_time else None,
            "time_issue": self.time_issue,
            "time_path": "event_time",
            "reported_time_source": self.alert.field_metadata.get("event_time_source"),
        }


def _source_time(value):
    # parse_received_time also normalizes naive timestamps to UTC for the
    # old sink. That normalization cannot prove a zone in a raw observation.
    if isinstance(value, str):
        try:
            if datetime.fromisoformat(value).utcoffset() is None:
                return None
        except ValueError:
            return None
    return parse_received_time(value)


def _clock(alert, doc, trusted):
    if "event_time" not in trusted:
        return None, "time_untrusted"
    at = alert.event_time
    if at is None:
        return None, "time_missing"
    if at.utcoffset() is None:
        return None, "time_zone_missing"
    meta = alert.field_metadata
    source = meta.get("event_time_source", "event_time")
    if (
        source
        not in (
            "event_time",
            "source",
            "alert.event_time",
            "ocsf.time",
            "ocsf_time_ms",
            "raw_data.timestamp",
            "raw_data.event_time",
        )
        or meta.get("event_time_fallback", False) is not False
        or meta.get("event_time_reliable", True) is not True
    ):
        return None, "time_unreliable"
    # A source label cannot upgrade a missing or contradictory original clock.
    lake = lake_input(alert)
    if lake or source == "ocsf_time_ms":
        instant, status = epoch_time(doc.get("time"))
        if status != "ocsf_time_ms" or instant != at:
            return None, "time_source_mismatch"
        if lake and _source_time(lake["lake_ref"].get("event_time")) != at:
            return None, "time_source_mismatch"
    elif source == "ocsf.time" or "time" in doc:
        if _source_time(doc.get("time")) != at:
            return None, "time_source_mismatch"
    if source.startswith("raw_data."):
        raw = decode_raw_data(doc) or {}
        if _source_time(raw.get(source.split(".")[1])) != at:
            return None, "time_source_mismatch"
    return at.astimezone(UTC), None


def _valid(key, value):
    if key in (*ACTIVITY, OUTCOME):
        return type(value) is int and value > 0 and value != 99
    if key in SESSION[1:]:
        return epoch_time(value)[1] == "ocsf_time_ms"
    return text_id(value)


def observe(alert: RawAlert, policy: MembershipPolicy) -> Observation:
    contract = next((s for s in policy.sources if s.domain == domain(alert)), None)
    trusted = contract.trusted_fields if contract else frozenset()
    raw = alert.raw_event
    # thaw() validates the reserved platform envelope and detection sources
    # via RawAlert. Vendor fields and extra OCSF projections cannot opt in.
    platform = "platform_detection" in alert.field_metadata
    if contract and platform != (contract.extractor == "platform_detection"):
        # A matching source name alone must never grant trust to a vendor envelope.
        return Observation(alert, None, None, "source_contract_mismatch", {}, {},
                           {path: "source_contract_mismatch" for path in sorted(trusted)}, [], False)
    if platform:
        at, time_issue = _clock(alert, {}, trusted)
        values, gaps = {}, {}
        if TRIGGER_PATH in trusted:
            values[TRIGGER] = str(UUID(str(raw[TRIGGER])))
        else:
            gaps[TRIGGER_PATH] = "untrusted"
        return Observation(alert, contract, at, time_issue, values, {TRIGGER: TRIGGER_PATH}, gaps, [], False)

    wrapped = "ocsf_event" in raw
    doc = raw["ocsf_event"] if wrapped else raw
    if not isinstance(doc, dict) or (not wrapped and type(doc.get("class_uid")) is not int):
        doc = {}
    root = ROOTS[0] if wrapped else ROOTS[1]
    at, time_issue = _clock(alert, doc, trusted)
    values, gaps, conflicts = {}, {}, []
    paths = {key: root + key for key in sorted(OCSF_FIELDS)}
    paths["rule_id"] = "rule_id"
    for key, path in paths.items():
        if path not in trusted:
            gaps[path] = "untrusted"
            continue
        if key == "rule_id":
            value, conflict = alert.rule_id, False
        else:
            # A partial projection cannot supply a missing root value.
            value, actual, conflict = field(doc, key, partial=True)
            if actual != "$." + key:
                value = ABSENT
        if conflict:
            conflicts.append(path)
        elif value is ABSENT or value is BLOCKED or value is None:
            gaps[path] = "missing"
        elif not _valid(key, value):
            gaps[path] = "invalid"
        else:
            values[key] = value
    if "class_uid" in values and alert.ocsf_class_uid not in (None, values["class_uid"]):
        conflicts.append(paths["class_uid"])
    if SESSION[0] in values and nested(doc, "actor", "session_uid") not in (None, values[SESSION[0]]):
        conflicts.append(paths[SESSION[0]])
    if all(k in values for k in SESSION[1:]):
        start, end = (epoch_time(values[k])[0] for k in SESSION[1:])
        if start >= end or (at is not None and not start <= at < end):
            conflicts.extend(paths[k] for k in SESSION[1:])
    return Observation(alert, contract, at, time_issue, values, paths, gaps, conflicts, OUTCOME in doc)
