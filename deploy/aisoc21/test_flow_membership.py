import json
from pathlib import Path
from uuid import uuid4

from flow_membership import bind

HERE = Path(__file__).resolve().parent


def test_bind_selected_lake_and_detection_domains():
    tenant = str(uuid4())
    route = {
        "tenant_id": tenant,
        "source": "lyc-detection",
        "connector_type": "lyc-platform",
        "connector_id": str(uuid4()),
    }
    lake = {"tenant_id": tenant, "source_namespace": "lyc-feed"}
    receive = {"source": "lyc-lake", "connector_type": "lyc-ocsf", "connector_id": None}
    rules = json.loads((HERE / "flow-membership.json").read_bytes())
    current = json.loads((HERE.parent / "local-investigation/membership.example.json").read_bytes())
    updated = bind(current, rules, route, lake, receive)
    assert bind(updated, rules, route, lake, receive) == updated
    assert current["sources"] == []
    platform, ocsf = updated["sources"]
    assert platform["extractor"] == "platform_detection" and ocsf["extractor"] == "ocsf"
    assert platform["connector_id"] == route["connector_id"]
    assert set(platform["trusted_fields"]) == {"event_time", "raw_event.trigger_event_id"}
    assert ocsf["lake_namespace"] == lake["source_namespace"]
    assert "raw_event.ocsf_event.metadata.correlation_uid" in ocsf["trusted_fields"]
    assert "raw_event.trigger_event_id" not in ocsf["trusted_fields"]
