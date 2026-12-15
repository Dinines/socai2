"""Actual Case tasks and frozen request readback on a designated local PG."""

import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.models.tenant import Tenant, User
from app.socai2 import case_c3_passages, case_followup_input, case_model_boundary
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import F, digest, encoded
from app.socai2.investigation_activity_store import capture_activity
from app.socai2.runtime_policy import active_policy
from sqlalchemy import URL, insert, select
from sqlalchemy.ext.asyncio import create_async_engine

PG = os.environ.get("SOCAI2_CASE_ACTIVITY_PROJECTION_PG")


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="isolated local PG required")
async def test_case_activity_c3_c6_frozen_source_readback(monkeypatch):
    path = Path(PG).resolve()
    assert path.is_relative_to(activity.PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, filename in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(activity.PROFILE / filename))
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            await conn.execute(
                insert(User.__table__).values(
                    id=user,
                    tenant_id=tenant,
                    username=actor.name,
                    email=f"{actor.name}@example.org",
                    hashed_password=uuid4().hex,
                    is_active=False,
                )
            )
        flow = activity.Flow(writer, reader, tenant, actor, "deadline")
        flow.clock = await flow.repo.now()
        for offset in range(4):
            await flow.add(flow.ports[0] + offset, exception=offset == 0)
        await flow.baseline()
        await check_saved(flow)
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()


async def check_saved(flow):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case, run = flow.cid, flow.initial_run
        context = await store.read_context(case, run)
        policy = flow.case.incident_policy.activity
        assert context.update_context["activity_policy"] == policy.frozen()
        snapshot = await capture_activity(
            store, "case", case, policy, case_context=context
        )
        frozen = await store.one(
            select(F).where(
                *store.where(
                    F,
                    F.c.case_id == case,
                    F.c.run_id == run,
                    F.c.schema_version == case_model_boundary.SCHEMA,
                )
            )
        )
        assert frozen["sha256"] == digest(frozen["content_json"])
        index = frozen["content_json"]["input_ledger"]["activity_projection"]
        assert index["fingerprint"] == snapshot["fingerprint"]
        assert index["shared_fields"] and not index["unclassified_ids"]
        requests = (
            (
                await store.db.execute(
                    select(F)
                    .where(
                        *store.where(
                            F,
                            F.c.case_id == case,
                            F.c.run_id == run,
                            F.c.kind == "model_request",
                        )
                    )
                    .order_by(F.c.captured_at)
                )
            )
            .mappings()
            .all()
        )
        assert len(requests) == flow.calls["case"] == 2
        inputs = {
            aid: await store.read_material(case, run, mid)
            for aid, mid in ((str(a), m) for a, m in flow.members.items())
        }
        for i, request in enumerate(requests):
            saved = request["content_json"]
            assert digest(saved) == request["sha256"]
            payload = saved["payload"]
            receipt = (
                index if not i else payload["followup_boundary"]["activity_projection"]
            )
            assert (
                receipt["fingerprint"] == index["fingerprint"]
                and receipt["shared_fields"]
            )
            owners = {str(k): str(v) for k, v in flow.members.items()}
            exception = next(iter(owners))
            included = set()
            shared = {sid for group in receipt["shared_fields"] for sid in group}
            for sid, source in payload["source_map"].items():
                ref = source["ref"]
                if ref["type"] != "alert_material":
                    continue
                (owner,) = source["alert_ids"]
                assert (
                    ref["id"] == owners[owner] == index["members"][owner]["material_id"]
                )
                assert sid in payload["body"]["messages"][1]["content"]
                if sid in shared:
                    assert owner != exception
                included.add(owner)
            assert included == owners.keys()
        check_views(context, inputs, run)


def check_views(context, inputs, run):
    """Compare only presentation using identical inputs and check the original limits."""
    cid = uuid4()
    update = dict(context.update_context)
    update.pop("activity_policy")
    legacy = context.model_copy(update={"update_context": update})

    def initial(ctx):
        return case_model_boundary.build(
            ctx, cid, [], [], inputs, execution_time=context.captured_at, run_id=run
        )

    def final(ctx, initial):
        return case_followup_input.build(
            "C6",
            ctx,
            initial,
            {},
            extra={"comparison": {"state": "initial", "result_id": None}},
        )

    base, old = initial(context), initial(legacy)
    close, old_close = final(context, base), final(legacy, old)
    assert "activity_projection" not in old["input_ledger"]
    assert "activity_projection" not in old_close["followup_boundary"]
    for compact, original in [(base, old), (close, old_close)]:
        assert compact["ready"] and original["ready"]
        assert len(encoded(compact["messages"])) < len(encoded(original["messages"]))
        assert compact["coverage"] == original["coverage"]
        assert compact["source_map"] == original["source_map"]
    _, visible = case_c3_passages.select_passages(
        base, base["messages"], {}, ["members"]
    )
    assert visible == base["source_map"]
    with patch.object(
        case_model_boundary, "draft_limit", return_value=base["bytes"] - 1
    ):
        refused = initial(context)
        assert (
            not refused["ready"]
            and refused["reason"] == "case_input_exceeds_prepared_limit"
        )
        assert refused["messages"] == [] and refused["source_map"] == base["source_map"]
    with patch.object(
        case_followup_input, "draft_limit", return_value=close["bytes"] - 1
    ):
        refused = final(context, base)
        assert (
            not refused["ready"]
            and refused["reason"] == "case_followup_input_exceeds_prepared_limit"
        )
        assert (
            refused["messages"] == [] and refused["source_map"] == close["source_map"]
        )
