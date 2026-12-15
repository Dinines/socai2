"""Dedicated approved alert library. A service port alone proves no shared behaviour."""

import copy
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import investigation_network_reference as network
from app.socai2 import knowledge_config, knowledge_history
from app.socai2.baseline_optional_sources import SourceUnavailable
from pydantic import ValidationError
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_alert_reference import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_alert_reference import publish
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414

DEPLOY = Path(__file__).resolve().parents[3] / "deploy/local-investigation"
EXAMPLE = DEPLOY / "investigation-alert-reference-network.example.json"


def observation():
    return {
        "class_uid": 4001,
        "activity_id": 1,
        "connection_info": {"protocol_name": "TCP"},
        "src_endpoint": {"ip": "192.0.2.1"},
        "dst_endpoint": {"ip": "192.0.2.2", "port": 443},
        "status_id": 1,
    }


@pytest.fixture
def network_history(history):
    h = history
    h.profile.history.network_activity = (
        knowledge_config.NetworkActivity.model_validate_json(EXAMPLE.read_bytes())
    )
    h.row["material"]["ocsf_json"] = observation()
    h.card = knowledge_history.card_from(h.row, h.profile)
    for item in h.materials.values():
        item["ocsf_json"] = observation()
    path = Path(h.path)
    path.write_text(h.profile.model_dump_json())
    h.manifest.profile_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    (path.parent / "manifest.json").write_text(h.manifest.model_dump_json())
    return h


def test_network_is_explicit_and_never_overrides_existing_topics(history):
    p = history.profile
    mat = {"ocsf_json": observation()}
    with pytest.raises(SourceUnavailable, match="history_topic_missing"):
        refs.observation(mat, p)
    mat["ocsf_json"]["process"] = {"name": "archive"}
    old = refs.observation(mat, p)
    p.history.network_activity = knowledge_config.NetworkActivity.model_validate_json(
        EXAMPLE.read_bytes()
    )
    assert refs.observation(mat, p) == old
    cfg = p.model_dump()
    cfg["history"]["source"] = "document"
    with pytest.raises(ValidationError):
        knowledge_config.Profile.model_validate(cfg)
    cfg["history"]["source"] = refs.MODE
    cfg["history"]["observation_paths"].remove("$.ocsf_json.dst_endpoint")
    with pytest.raises(ValidationError):
        knowledge_config.Profile.model_validate(cfg)


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("activity_id", None),
        ("activity_id", 0),
        ("activity_id", True),
        ("activity_id", "1"),
        ("class_uid", 1007),
        ("status_id", 99),
        ("status_id", True),
        ("connection_info", {}),
        ("connection_info", {"protocol_name": "unknown"}),
        ("src_endpoint", {"ip": "0.0.0.0"}),
        ("dst_endpoint", {"ip": "192.0.2.2", "port": 0}),
        ("dst_endpoint", {"port": 443}),
    ],
)
async def test_incomplete_network_has_no_embedding(network_history, key, bad):
    h = network_history
    aid = next(iter(h.materials))
    h.materials[aid]["ocsf_json"][key] = bad
    result = await h.recall(aid)
    assert result["status"] == "not_queried"
    assert result["gaps"] == [{"reason": "history_topic_missing", "alert_ids": [aid]}]
    assert not h.inputs and not h.searches


async def test_exact_network_match_projects_only_service_observation(network_history):
    h = network_history
    assert (await publish(h))["state"] == "completed"
    aid = next(iter(h.materials))
    h.materials[aid]["ocsf_json"]["connection_info"]["protocol_name"] = "tcp"
    result = await h.recall(aid)
    assert result["status"] == "matched"
    (hit,) = result["items"]
    assert hit["alert_ids"] == [aid]
    assert hit["view"]["role"] == "historical_reference"
    assert hit["view"]["observations"] == [{"field": network.PORT, "value": 443}]
    assert set(hit["reference"]["matches"][0]["facets"]) == {
        network.CLASS,
        network.ACTION,
        network.PORT,
        network.STATUS,
        network.PROTOCOL,
    }
    assert len(h.inputs) == 2 and len(set(h.inputs)) == 1
    assert json.loads(h.inputs[0]) == {network.PORT_PATH: "443"}
    assert set(h.searches[0]["filter"]["must_not"][0]["match"]["any"]) == set(
        h.context.alerts
    )


@pytest.mark.parametrize(
    ("field", "different"),
    [
        ("activity_id", 2),
        ("status_id", 2),
        ("connection_info", {"protocol_name": "udp"}),
        ("dst_endpoint", {"ip": "192.0.2.2", "port": 80}),
    ],
)
async def test_similar_hit_cannot_override_network_mismatch(
    network_history, field, different
):
    h = network_history
    await publish(h)
    aid = next(iter(h.materials))
    h.materials[aid]["ocsf_json"][field] = different
    result = await h.recall(aid)
    assert result["status"] == "partial" and not result["items"]
    assert result["gaps"][0]["reason"] == "history_applicability_conflict"


def test_never_merge_opposite_results_or_embed_extra_values(network_history):
    h = network_history
    sample = h.row["material"]
    other = copy.deepcopy(sample)
    other["ocsf_json"]["status_id"] = 2
    keys = refs.selectors(
        {"a": sample, "b": sample, "c": other}, datetime.now(UTC), h.profile, []
    )
    assert [s["alert_ids"] for s in keys] == [["a", "b"], ["c"]]
    assert len({k["observation"] for k in keys}) == 1
    for invalid in [
        dict(keys[0], observation=json.dumps(sample["ocsf_json"])),
        dict(keys[0], facets={network.PORT: []}),
        dict(keys[0], facets={**keys[0]["facets"], network.ACTION: ["99"]}),
    ]:
        with pytest.raises(SourceUnavailable, match="history_selector_invalid"):
            refs._query_text(invalid, h.profile)
