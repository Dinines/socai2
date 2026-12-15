"""A service port proposes candidates. Typed network conditions decide eligibility."""

import ipaddress
import json

from .baseline_optional_sources import SourceUnavailable
from .knowledge_config import at

CLASS = "ocsf.class_uid"
ACTION = "ocsf.activity_id"
PROTOCOL = "ocsf.connection_info.protocol_name"
STATUS = "ocsf.status_id"
PORT = "ocsf.dst_endpoint.port"
PORT_PATH = "$.ocsf_json.dst_endpoint.port"


def _check(policy, kind, action, protocol, status, port):
    if (
        policy is None
        or any(type(n) is not int for n in (kind, action, status, port))
        or kind != policy.class_uid
        or action not in policy.activity_ids
        or status not in policy.status_ids
        or not isinstance(protocol, str)
        or protocol.strip().casefold() not in policy.protocol_names
        or not 1 <= port <= 65535
    ):
        raise ValueError
    return {
        CLASS: [str(kind)],
        ACTION: [str(action)],
        PROTOCOL: [protocol.strip().casefold()],
        STATUS: [str(status)],
        PORT: [str(port)],
    }


def _text(port, profile):
    # The topic, outcome and protocol are local comparison conditions only.
    text = json.dumps({PORT_PATH: str(port)}, separators=(",", ":"))
    if (
        len(str(port)) > profile.topics.max_value_characters
        or len(text) > profile.topics.max_query_characters
    ):
        raise SourceUnavailable("history_observation_too_large")
    return text


def project(material, profile):
    policy = profile.history.network_activity
    if not policy:
        raise SourceUnavailable("history_topic_missing")
    try:
        for side in ("src_endpoint", "dst_endpoint"):
            value = at(material, f"$.ocsf_json.{side}.ip")
            if not isinstance(value, str) or ipaddress.ip_address(value).is_unspecified:
                raise ValueError
        port = at(material, PORT_PATH)
        facets = _check(
            policy,
            at(material, "$.ocsf_json.class_uid"),
            at(material, "$.ocsf_json.activity_id"),
            at(material, "$.ocsf_json.connection_info.protocol_name"),
            at(material, "$.ocsf_json.status_id"),
            port,
        )
    except ValueError:
        raise SourceUnavailable("history_topic_missing") from None
    return _text(port, profile), facets


def query_text(key, profile):
    f = key["facets"]
    port = int(f[PORT][0])
    expected = _check(
        profile.history.network_activity,
        int(f[CLASS][0]),
        int(f[ACTION][0]),
        f[PROTOCOL][0],
        int(f[STATUS][0]),
        port,
    )
    text = _text(port, profile)
    if f != expected or text != key["observation"]:
        raise ValueError
    return text


def comparison_card(card, material, key, current_facets):
    """The policy grants class comparison only for a complete network match.

    Keep the original approved card, content hash and indexed payload immutable.
    """
    if current_facets != key["facets"]:
        raise SourceUnavailable("history_applicability_conflict")
    field = "$.ocsf_json.class_uid"
    classification = {
        "source_path": field,
        "value": at(material, field),
        "role": "source_label",
    }
    return {**card, "observations": [*card["observations"], classification]}
