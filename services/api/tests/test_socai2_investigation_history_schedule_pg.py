"""A real PG origin, isolated local Qdrant and two distinct dispatcher question rounds."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import test_socai2_activity_flow_pg as activity
import test_socai2_investigation_alert_refresh_pg as prior
from app.socai2 import investigation_alert_index as index
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import investigation_history_jobs as jobs
from app.socai2 import investigation_history_schedule as schedule
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.knowledge_vectors import Vectors
from test_socai2_activity_snapshot_pg import _point
from test_socai2_investigation_alert_refresh import local_collection


def dispatcher(flow, root, clock):
    repo = SimpleNamespace(
        tenant_id=flow.tenant,
        interrupt_remaining=AsyncMock(),
        pending_tasks=AsyncMock(return_value=[]),
    )
    queues = SimpleNamespace(
        redis=SimpleNamespace(ping=AsyncMock(), llen=AsyncMock(return_value=0)),
        pending="pending",
        reset_hints=AsyncMock(),
    )
    policy = SimpleNamespace(
        receipt_directory=str(root / "dispatch"),
        replenish_limit=1,
        priorities=(),
        max_running_tasks=1,
    )
    return AnalysisDispatcher(
        repo,
        queues,
        policy,
        {"case_investigation": SimpleNamespace(service=flow.read)},
        clock=lambda: clock.now,
    )


@pytest.mark.asyncio
@pytest.mark.skipif(not activity.PG_PROFILE, reason="isolated PostgreSQL only")
async def test_scheduled_history_handoff(monkeypatch, tmp_path):
    async def check(flow):
        tool, path, profile, sha, memory = prior.setup(monkeypatch, tmp_path)
        aid, mid, first = await prior.prior(flow)
        other, material, _ = await prior.prior(flow)
        approved = []
        for a in (aid, other):
            _, card = await refs.latest_card(flow.read, flow.tenant, a, profile)
            approved.append(refs.Source.model_validate_json(json.dumps(card["source"])))
        seed = refs.Manifest(
            tenant_id=flow.tenant,
            profile_sha256=sha,
            collection=profile.vector.collection,
            sources=approved,
        )
        old = tmp_path / "authorized.json"
        old.write_text(seed.model_dump_json())
        monkeypatch.setenv(refs.MANIFEST, str(old))
        async with flow.service.transaction(flow.tenant) as store:
            await _point(store, other, latest_feedback_id=None)
        with local_collection(monkeypatch, profile) as effects:
            result = await index.index_once(
                flow.read,
                path,
                seed,
                reserve=lambda v: tool.save(tmp_path / "initial-intent.json", v),
            )
            assert result["state"] == "partial" and len(result["points"]) == 1
            receipt = tmp_path / "index.json"
            binding = {
                "profile_sha256": sha,
                "manifest_sha256": hashlib.sha256(old.read_bytes()).hexdigest(),
                "memory_sha256": memory,
            }
            tool.save(receipt, {**binding, **result})
            ready = tmp_path / "ready"
            ready.write_text(sha)
            owned = tmp_path / "owner"
            owned.mkdir(mode=0o700)
            origin = json.loads(Path(activity.PG_PROFILE).read_bytes())
            config = tmp_path / "schedule.json"
            tag = hashlib.sha256(b"local-embedding").hexdigest()
            tool.save(
                config,
                dict(
                    **binding,
                    tenant_id=str(flow.tenant),
                    state_directory=str(owned),
                    enabled=False,
                    interval_seconds=3600,
                    timeout_seconds=20,
                    database=origin["database"],
                    database_role=origin["username"],
                    ready_file=str(ready),
                    model_manifest_sha256=tag,
                    previous_receipt_file=str(receipt),
                    previous_receipt_sha256=hashlib.sha256(
                        receipt.read_bytes()
                    ).hexdigest(),
                ),
            )
            monkeypatch.setenv(schedule.ENV, str(config))

            def tags(request):
                assert request.url.path == "/api/tags"
                return httpx.Response(200, json={"models": [{"digest": tag}]})

            monkeypatch.setattr(
                jobs,
                "httpx",
                SimpleNamespace(
                    URL=httpx.URL,
                    AsyncClient=lambda **kw: httpx.AsyncClient(
                        transport=httpx.MockTransport(tags), **kw
                    ),
                ),
            )
            clock = SimpleNamespace(now=flow.clock)
            manager = dispatcher(flow, tmp_path, clock)
            await manager.start()
            assert manager.history_schedule
            with pytest.raises(BlockingIOError):
                await tool.run("refresh", {}, tmp_path)

            def command(action="status"):
                return schedule.control(config, action, now=clock.now)

            async def tick():
                assert (await manager.tick())["history_maintenance"] == "scheduled"
                await manager.history_schedule.worker
                return command()

            try:
                former = await prior.question(
                    flow, flow.ports[0], {first: "needs_review"}
                )
                changed = await prior.assess(flow, aid, mid, verdict="false_positive")
                second = await prior.assess(flow, other, material)
                effects.clear()
                assert command("check")["accepted"]
                checked = await tick()
                assert (
                    checked["state"] == "checked" and checked["counts"]["retire"] == 1
                )
                assert not effects and jobs.selected_manifest(config) == seed
                assert command("enable")["accepted"]
                clock.now += timedelta(hours=1)
                refreshed = await tick()
                assert refreshed["state"] == "completed"
                assert effects == [("embed", 2), ("upsert", 2), ("retire", 1)]
                assert {
                    s.feedback_id for s in jobs.selected_manifest(config).sources
                } == {changed, second}
                latest = await prior.question(
                    flow,
                    flow.ports[1],
                    {changed: "false_positive", second: "needs_review"},
                )
                assert latest[0].context.artifact_id != former[0].context.artifact_id
                assert (
                    await flow.read.read_investigation_context(
                        flow.tenant, flow.cid, former[0].context.artifact_id
                    )
                ) == former[1]
                assert (
                    await flow.read.read_investigation_analysis(
                        flow.tenant, flow.cid, former[0].analysis.analysis_id
                    )
                ) == former[2]
                effects.clear()
                clock.now += timedelta(hours=1)
                assert (await tick())["state"] == "unchanged" and not effects
                assert command("disable")["accepted"]
                async with flow.service.transaction(flow.tenant) as store:
                    for alert in (aid, other):
                        await _point(store, alert, latest_feedback_id=None)
                assert command("run-now")["accepted"]
                assert (await tick())["state"] == "empty" and effects == [("retire", 2)]
                with pytest.raises(
                    SourceUnavailable, match="history_no_eligible_references"
                ):
                    jobs.selected_manifest(config)
                recovered = await prior.assess(flow, aid, mid)
                assert command("run-now")["accepted"]
                assert (await tick())["state"] == "partial"
                assert [
                    s.feedback_id for s in jobs.selected_manifest(config).sources
                ] == [recovered]
                assert not command()["enabled"]
                await prior.assess(flow, aid, mid)
                monkeypatch.setattr(Vectors, "put", AsyncMock(side_effect=TimeoutError))
                assert command("run-now")["accepted"]
                assert (await tick())["state"] == "unknown"
                with pytest.raises(
                    SourceUnavailable, match="history_refresh_unconfirmed"
                ):
                    jobs.selected_manifest(config)
                assert not command("run-now")["accepted"]
                assert old.read_text() == seed.model_dump_json()
            finally:
                await manager.history_schedule.close()

    monkeypatch.setattr(activity.Flow, "check_updates", check)
    await activity.test_activity_flow("exception", monkeypatch)
