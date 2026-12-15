"""Two distinct native question rounds, a reviewed pointer delta, and an immutable earlier answer."""

import hashlib
import importlib.util
import json
import sys
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.models import socai2 as m
from app.socai2 import investigation_alert_index as index
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import knowledge_config, knowledge_history
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.investigation_answer_review import prepare_questions
from app.socai2.investigation_packet_reuse import verified_exchange
from test_socai2_activity_snapshot_pg import _add, _material, _point
from test_socai2_investigation_alert_refresh import local_collection
from test_socai2_investigation_network_history import observation

OPERATOR = activity.PROFILE / "product/history-reference/operate.py"


def setup(monkeypatch, folder):
    p = json.loads(
        (activity.PROFILE / "investigation-alert-reference.example.json").read_bytes()
    )
    p["history"]["network_activity"] = json.loads(
        (
            activity.PROFILE / "investigation-alert-reference-network.example.json"
        ).read_bytes()
    )
    p["embedding"]["dimension"] = 2
    p["vector"].update(collection="a" + uuid4().hex, api_key_file=None)
    p["purposes"][knowledge_history.PURPOSE]["limit"] = 2
    raw = folder / "history.json"
    raw.write_text(json.dumps(p))
    monkeypatch.setenv(refs.PROFILE, str(raw))
    base = json.loads(
        (activity.PROFILE / "investigation-memory-context.json").read_bytes()
    )
    memory = folder / "memory.json"
    memory.write_text(json.dumps({**base, "use_history": True}))
    monkeypatch.setenv("SOCAI2_INVESTIGATION_MEMORY_PROFILE", str(memory))
    monkeypatch.setitem(sys.modules, "history_probe", SimpleNamespace())
    spec = importlib.util.spec_from_file_location("scoped_operator", OPERATOR)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    profile, fingerprint = knowledge_config.load(profile_path=str(raw))
    return (
        tool,
        str(raw),
        profile,
        fingerprint,
        hashlib.sha256(memory.read_bytes()).hexdigest(),
    )


async def assess(flow, aid, mid, *, verdict="needs_review"):
    async with flow.service.transaction(flow.tenant) as store:
        fid = await _add(
            store,
            m.AlertAssessments,
            alert_id=aid,
            input_material_id=mid,
            kind="human_feedback",
            verdict=verdict,
            rationale=activity.REVIEW,
            producer="human",
            actor={},
            assessed_at=await store.now(),
            operation_key=uuid4().hex,
        )
        await _point(store, aid, latest_feedback_id=fid)
    return fid


async def prior(flow):
    record = observation()
    record["dst_endpoint"]["port"] = flow.ports[0]
    record["status_id"] = 2
    source = "lyc" + uuid4().hex[:9]
    raw = {"source": source, "connector_type": source, **record}
    material = {"detection": {}, "ocsf_json": record, "raw_json": raw}
    async with flow.service.transaction(flow.tenant) as store:
        aid = await _add(
            store,
            m.Alerts,
            source_namespace="fusion.v1",
            source_identity_key=uuid4().hex,
            connector_type=source,
            title="网络连接",
            event_time=await store.now() - timedelta(days=1),
            event_time_source="source",
        )
        mid = await _material(store, aid, material, 1)
    return aid, mid, await assess(flow, aid, mid)


async def question(flow, port, expected):
    await flow.add(port, exception=True)
    due = None
    if len(expected) > 1:
        # Same result. The next periodic check admits this independent update at its deadline.
        await flow.scan()
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            scans = [
                await activity.read_trigger(store, kind, sid, phase="scan")
                for kind, sid in flow.subjects.items()
            ]
        due = max(item.decision.deadline_at for item in scans)
    tasks = await flow.scan(submitted=flow.subjects, at=due)
    await flow.execute(tasks["incident"])
    rid = await flow.execute(tasks["case"])
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, tasks["case"], rid
    )
    assert (
        saved.state == "returned" and saved.candidate_source and len(saved.calls) == 1
    )
    frozen = await flow.read.read_investigation_context(
        flow.tenant, flow.cid, saved.context.artifact_id
    )
    assert len(frozen.history["items"]) == len(expected)
    assert all(
        item["reference"]["source_mode"] == refs.MODE
        for item in frozen.history["items"]
    )
    record = await flow.read.read_investigation_analysis(
        flow.tenant, flow.cid, saved.analysis.analysis_id
    )
    messages, mapping, schema = prepare_questions(frozen)
    assert verified_exchange(record.request, record.response, messages, schema)
    (q,) = json.loads(record.request["wire"]["messages"][1]["content"])["questions"]
    assert len(q["history"]) == len(expected)
    assert all(
        i["role"] == "historical_reference"
        and "feedback" in i
        and i["ref"] not in mapping
        for i in q["history"]
    )
    assert sorted(i["feedback"]["verdict"] for i in q["history"]) == sorted(
        expected.values()
    )
    assert {
        i["reference"]["source"]["feedback_id"]: i["view"]["feedback"]["verdict"]
        for i in frozen.history["items"]
    } == {str(k): v for k, v in expected.items()}
    (binding,) = saved.decision.binding.questions
    candidate = await flow.read.read_investigation_candidate(
        flow.tenant, flow.cid, saved.candidate_source, binding.question_id
    )
    assert {f.ref for f in candidate.fields} == set(mapping)
    return saved, frozen, record


@pytest.mark.asyncio
@pytest.mark.skipif(not activity.PG_PROFILE, reason="isolated PostgreSQL only")
async def test_refresh_reaches_later_question(monkeypatch, tmp_path):
    async def check(flow):
        tenant = flow.tenant
        tool, path, profile, sha, memory = setup(monkeypatch, tmp_path)
        aid, mid, first = await prior(flow)
        other, _, second = await prior(flow)
        _, card = await refs.latest_card(flow.read, tenant, aid, profile)
        original = refs.Manifest(
            tenant_id=tenant,
            profile_sha256=sha,
            collection=profile.vector.collection,
            sources=[refs.Source.model_validate_json(json.dumps(card["source"]))],
        )
        old = tmp_path / "first-manifest.json"
        old.write_text(original.model_dump_json())
        monkeypatch.setenv(refs.MANIFEST, str(old))
        binding = {
            "profile_sha256": sha,
            "manifest_sha256": hashlib.sha256(old.read_bytes()).hexdigest(),
            "memory_sha256": memory,
        }
        with local_collection(monkeypatch, profile) as effects:
            result = await index.index_once(
                flow.read,
                path,
                original,
                reserve=lambda v: tool.save(tmp_path / "initial-intent.json", v),
            )
            assert result["state"] == "completed"
            previous = tmp_path / "index.json"
            tool.save(previous, {**binding, **result})
            former = await question(flow, flow.ports[0], {first: "needs_review"})
            changed = await assess(flow, aid, mid, verdict="false_positive")
            with pytest.raises(SourceUnavailable, match="history_superseded"):
                await refs.current_card(flow.read, tenant, original.sources[0], profile)
            config = {
                "refresh": {
                    "previous_receipt_file": str(previous),
                    "previous_receipt_sha256": hashlib.sha256(
                        previous.read_bytes()
                    ).hexdigest(),
                    "additional_alert_ids": [str(other)],
                }
            }
            effects.clear()
            for action in ("refresh-check", "refresh", "refresh-query"):
                output = await tool.update(
                    action,
                    config,
                    tmp_path,
                    flow.read,
                    await flow.repo.now(),
                    path,
                    profile,
                    original,
                    binding,
                )
                tool.save(tmp_path / (action + ".json"), output)
                if action == "refresh-check":
                    assert not effects
                elif action == "refresh":
                    assert effects == [("embed", 2), ("upsert", 2), ("retire", 1)]
                    assert output["retire"] == [result["points"][0]["id"]]
                else:
                    assert output["state"] == "matched"
            current = tmp_path / "next-manifest.json"
            monkeypatch.setenv(refs.MANIFEST, str(current))
            new = refs.load_manifest(expected_sha256=output["next_manifest_sha256"])
            assert {s.feedback_id for s in new.sources} == {changed, second}
            latest = await question(
                flow, flow.ports[1], {changed: "false_positive", second: "needs_review"}
            )
            assert latest[0].context.artifact_id != former[0].context.artifact_id
            assert (
                await flow.read.read_investigation_context(
                    tenant, flow.cid, former[0].context.artifact_id
                )
            ) == former[1]
            assert (
                await flow.read.read_investigation_analysis(
                    tenant, flow.cid, former[0].analysis.analysis_id
                )
            ) == former[2]
            assert old.read_text() == original.model_dump_json()
            # A later operator reuses the last handoff. No per-alert edits or vector write.
            repeat = tmp_path / "repeat"
            repeat.mkdir()
            saved = tmp_path / "refresh.json"
            config["refresh"] = {
                "previous_receipt_file": str(saved),
                "previous_receipt_sha256": hashlib.sha256(
                    saved.read_bytes()
                ).hexdigest(),
                "additional_alert_ids": [],
            }
            binding["manifest_sha256"] = output["next_manifest_sha256"]
            effects.clear()
            for action in ("refresh-check", "refresh"):
                output = await tool.update(
                    action,
                    config,
                    repeat,
                    flow.read,
                    await flow.repo.now(),
                    path,
                    profile,
                    new,
                    binding,
                )
                tool.save(repeat / (action + ".json"), output)
            assert output["state"] == "unchanged" and output["kept"] == 2
            assert not effects and not (repeat / "intent.json").exists()

    monkeypatch.setattr(activity.Flow, "check_updates", check)
    await activity.test_activity_flow("exception", monkeypatch)
