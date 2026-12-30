"""Check the immutable nine-section projection with synthetic structures."""

from uuid import uuid4

import pytest
from app.socai2.case_attack_chain import ChainVersion
from app.socai2.case_report_sections import build_sections


@pytest.fixture
def result():
    return {
        "id": uuid4(),
        "case_id": uuid4(),
        "source_run_id": uuid4(),
        "report_artifact_id": uuid4(),
    }


@pytest.fixture
def chain(result):
    version = uuid4()
    evidence = [
        {
            "artifact_id": uuid4(),
            "path": "$.event",
            "role": "observation",
            "fields": ["action"],
            "material_id": uuid4(),
            "revision": 4,
            "material_paths": ["$.action"],
        }
    ]
    mapping = {
        "origin": "detection",
        "alert_id": uuid4(),
        "material_id": evidence[0]["material_id"],
        "revision": 4,
        "source_id": uuid4(),
        "source_path": "$.technique",
        "catalog_version": "v1",
        "tactic_id": None,
        "tactic_name": None,
        "technique_id": "T0000",
        "technique_name": None,
    }
    nodes = [
        {
            "id": str(i),
            "action": f"action{i}",
            "kind": "activity",
            "at": stamp,
            "evidence": evidence,
            "target": f"target{i}",
            "mappings": [mapping] if i == 0 else [],
        }
        for i, stamp in enumerate(
            [
                "2020-01-01T12:00:00Z",
                "2020-01-01T13:00:00Z",
                "2020-01-01T14:00:00Z",
                None,
            ]
        )
    ]
    edges = [
        {
            "id": "edge" + str(i),
            "left": str(i),
            "right": str(i + 1),
            "directed": True,
            "kind": "propagation",
            "reason": "reason",
            "counter": "alternative",
            "inferred": True,
            "evidence": evidence,
            "review": review,
        }
        for i, review in enumerate(["confirmed", "pending"])
    ]
    return ChainVersion(
        case_id=result["case_id"],
        run_id=result["source_run_id"],
        result_id=result["id"],
        scope_revision=1,
        version_id=version,
        original_id=version,
        revision=1,
        context_id=uuid4(),
        graph_id=None,
        graph_state="absent",
        graph_snapshot_id=None,
        evidence_key="key",
        process={
            "activities": nodes[::-1],
            "relations": edges,
            "gaps": [],
            "hypotheses": [
                {
                    "node_id": "0",
                    "stage": "access",
                    "entry": True,
                    "key_activity": False,
                    "reason": "candidate",
                    "counter": "contradiction",
                }
            ],
        },
    )


def render(result, chain=None, report=None, risk=None):
    sections = build_sections(result, chain, report=report or {}, risk=risk or {})
    assert len(sections) == 9
    assert all(
        s["items"] and all(isinstance(v, str) for v in s["items"] + s["refs"])
        for s in sections
    )
    return {s["key"]: s for s in sections}


def test_full_timeline_refs_and_uncertainty(result, chain):
    before = chain.model_dump()
    sections = render(result, chain)
    assert before == chain.model_dump()
    assert sections["timeline"]["refs"] == ["0", "1", "2", "3"]
    assert "时间待核" in sections["timeline"]["items"][-1]
    assert any("T0000" in item for item in sections["attack"]["items"])
    assert any("@4#$.action" in ref for ref in sections["evidence"]["refs"])
    paths = sections["paths"]["items"]
    assert sum(s.startswith("已确认传播") for s in paths) == 1
    assert sum(s.startswith("推测传播") for s in paths) == 1
    assert any("可能入口" in s and "contradiction" in s for s in paths)
    assert any("反证 alternative" in s for s in paths)


@pytest.mark.parametrize("mode", ["node", "relation", "direction"])
def test_broken_path(result, chain, mode):
    edge = chain.process.relations[0]
    if mode == "node":
        chain.process.activities[-1].review = "excluded"
    elif mode == "relation":
        edge.review = "excluded"
    else:
        edge.directed = False
    sections = render(result, chain)
    paths = sections["paths"]["items"]
    assert not any(s.startswith("已确认传播") for s in paths)
    assert any("缺少方向" in s or "断链" in s for s in paths)
    if mode == "node":
        assert "0" not in sections["timeline"]["refs"]
        assert all("contradiction" not in s for s in paths)


def test_proactive_observations_and_risk(result):
    report = {
        "run_id": str(result["source_run_id"]),
        "refs": ["L1"],
        "impact": "scope",
        "observations": {
            "L1": {"device.ip": "192.0.2.1", "event_time": "2020-01-01T12:00:00Z"},
            "L2": {"process.name": "example"},
        },
    }
    sections = render(
        result,
        report=report,
        risk={
            "level": "low",
            "opinion_level": "high",
            "confirmed": ["a"],
            "potential": ["b"],
        },
    )
    assert len(sections["timeline"]["items"]) == 2
    assert "192.0.2.1" in str(sections["entities"]["items"])
    assert sections["evidence"]["refs"] == [
        f"{result['report_artifact_id']}#$.observations.L1"
    ]
    assert "本轮风险意见 high" in str(sections["overview"])
    assert {"本轮影响分析 · scope", "已确认影响 · a", "潜在影响 · b"} <= set(
        sections["impact"]["items"]
    )
    assert "缺少" in sections["paths"]["items"][0]


def test_no_cross_run(result, chain):
    with pytest.raises(ValueError, match="report_result_mismatch"):
        render(result, report={"run_id": str(uuid4())})
    with pytest.raises(ValueError, match="report_chain_mismatch"):
        render(dict(result, id=uuid4()), chain)


def test_original_chain_binding_survives_review(result, chain):
    report = {"attack_chain": {"version_id": str(chain.original_id)}}
    chain.version_id = uuid4()
    chain.revision = 2
    assert str(chain.version_id) in render(result, chain, report)["evidence"]["refs"]
    report["attack_chain"]["version_id"] = str(uuid4())
    with pytest.raises(ValueError, match="report_chain_mismatch"):
        render(result, chain, report)


def test_original_finding_and_recommendation(result):
    src = {
        "id": str(uuid4()),
        "source_path": "$.field",
        "type": "artifact",
        "role": "observation",
    }
    result["findings"] = [
        {
            "id": "F",
            "state": "inferred",
            "statement": "candidate",
            "counterevidence": [src],
        }
    ]
    result["recommendations"] = [
        {
            "action_type": "investigate",
            "reason": "check",
            "targets": [],
            "source_refs": [src],
        }
    ]
    sections = render(result)
    assert "反证" in sections["evidence"]["items"][0]
    assert "inferred" in sections["anomalies"]["items"][0]
    assert sections["recommendations"]["refs"] == [src["id"] + "#$.field"]
