"""Fresh retrieval, row-level revocation, and historical C2 reuse with isolated PG."""

from uuid import UUID, uuid4

import pytest
import test_case_purpose_knowledge as kb
import test_socai2_manual_questions_pg as fixtures
from app.socai2 import (
    case_followup_input,
    case_model_boundary,
    knowledge_config,
    knowledge_source,
)
from app.socai2 import knowledge_lifecycle as life
from app.socai2.baseline_enrichment import citation_roles
from app.socai2.baseline_store import StoreError, digest
from sqlalchemy import text

manual_case, pytestmark = fixtures.manual_case, fixtures.pytestmark


class Index(kb.FakeVectors):
    async def put(self, points):
        self.rows = [{"id": p["id"], "score": 0.9, "payload": p["payload"]} for p in points]


async def test_only_current_blocks_reach_analysis(manual_case, monkeypatch):
    flow, _, initial = manual_case
    tenant = flow.tenant
    profile = kb.profile()
    fingerprint = digest(profile.model_dump(mode="json"))
    vectors = Index([])
    ids = [uuid4(), uuid4()]
    words = [uuid4().hex, uuid4().hex]
    async with flow.service.transaction(tenant) as store:
        before = await store.now()
        for ident, word in zip(ids, words, strict=True):
            await store.db.execute(
                text("""
            INSERT INTO public.aisoc_kb_documents(id,tenant_id,title,content,doc_kind,tags,chunk_index,chunk_total,
             created_at,updated_at) VALUES (:id,:tenant,:title,:content,:doc_kind,:tags,0,1,clock_timestamp(),clock_timestamp())
            """),
                {**kb.document(), "tenant": tenant, "id": ident, "content": word},
            )
    rid = await flow.execute(initial)
    monkeypatch.setattr(knowledge_source, "load", lambda: (profile, fingerprint))
    monkeypatch.setattr(knowledge_config, "load", lambda: (profile, fingerprint))
    async with flow.read.transaction(tenant, readonly=True) as store:
        origin, context = await store.read_context_record(flow.cid, rid)
        materials = {
            aid: await store.read_material(flow.cid, rid, mid)
            for aid, mid in flow.members.items()
        }
        materials = {str(k): v for k, v in materials.items()}
        await knowledge_source.index(store.db, tenant, ids, vectors=vectors)
        original = (await life.documents(store.db, tenant, ids))[str(ids[0])]
    selectors = kb.keys(profile)
    for key in selectors:
        key["alert_ids"] = list(context.alerts)
        key["profile_sha256"] = fingerprint
        key["source_paths"] = [
            {"alert_id": aid, "source_path": "$.alert.title"} for aid in context.alerts
        ]

    def args(at):
        return {
            "scope": context.scope.model_dump(mode="json"),
            "parameters": {"selectors": selectors, "as_of": at.isoformat()},
        }

    async def search(at):
        return await knowledge_source.query(
            flow.read, tenant, args(at), vectors=vectors
        )

    early, _, metadata = await search(before)
    assert not early and all(q["outcome"] == "filtered" for q in metadata["queries"])
    assert life.instant(metadata["as_of"]) == before
    defaults = args(before)
    del defaults["parameters"]["as_of"]
    async with flow.read.transaction(tenant, readonly=True) as store:
        floor = await store.now()
    fresh, read_at, metadata = await knowledge_source.query(
        flow.read, tenant, defaults, vectors=vectors
    )
    assert {row["record_id"] for row in fresh} == set(map(str, ids))
    assert floor <= life.instant(metadata["as_of"]) <= read_at
    rows, _, _ = await search(context.captured_at)
    assert {row["record_id"] for row in rows} == set(map(str, ids))
    aid = str(uuid4())
    body = {
        "tool_name": "knowledge",
        "state": "completed",
        "actual_args": args(context.captured_at),
        "returned_rows": len(rows),
        "rows": rows,
    }
    artifacts = {
        aid: {"content_json": body, "kind": "tool_response", "sha256": digest(body)}
    }

    def build(payload):
        return case_model_boundary.build(
            context,
            origin,
            [(aid, payload, citation_roles(payload))],
            [],
            materials,
            execution_time=context.captured_at,
            run_id=rid,
        )

    async with flow.read.transaction(tenant, readonly=True) as store:
        prior = build(await life.recheck(store, body, context.captured_at))
        assert all(word in str(prior["messages"]) for word in words)
        assert fingerprint not in str(prior["messages"])
    async with flow.service.transaction(tenant) as store:
        await store.save_input_artifact(
            flow.cid,
            rid,
            UUID(aid),
            body,
            kind="tool_response",
            schema="r2b.document.input",
            captured_at=await store.now(),
            refs=[],
            actor_id=flow.actor.user_id,
        )
        selected = next(i for i, r in enumerate(rows) if r["record_id"] == str(ids[0]))
        healthy = next(i for i, r in enumerate(rows) if r["record_id"] == str(ids[1]))
        from app.socai2.baseline_context import reference

        mapping = {
            str(i): {"ref": reference("artifact", aid, "source_label", f"$.rows.{i}")}
            for i in (selected, healthy)
        }
        analysis = {
            "findings": [{"evidence_ids": [str(i)]} for i in (selected, healthy)]
        }
        summary = {"analysis": analysis, "source_map": mapping}
        await store.save_input_artifact(
            flow.cid,
            rid,
            uuid4(),
            summary,
            kind="source_snapshot",
            schema="r2b.document.usage",
            captured_at=await store.now(),
            refs=[],
            actor_id=flow.actor.user_id,
        )
        assert not await life.run_dependencies(store, rid)
    operation = uuid4()
    async with flow.service.transaction(tenant) as store:
        for _ in range(2):
            assert (
                await life.set_availability(
                    store,
                    ids[0],
                    available=False,
                    operation_key=operation,
                    expected_version=life.version(original),
                )
                == 1
            )
        with pytest.raises(StoreError, match="operation_key_conflict"):
            await life.set_availability(
                store,
                ids[1],
                available=False,
                operation_key=operation,
                expected_version=life.version(original),
            )
    current, _, metadata = await search(context.captured_at)
    assert {row["record_id"] for row in current} == {str(ids[1])}
    assert metadata["stale_candidate_count"] > 0
    async with flow.read.transaction(tenant, readonly=True) as store:
        view = build(await life.recheck(store, body, context.captured_at))
        assert words[0] not in str(view["messages"]) and words[1] in str(
            view["messages"]
        )
        issues = await life.revoked_rows(store, artifacts, context.captured_at)
        impacts = await life.run_dependencies(store, rid)
        assert [v["ref"] for v in impacts] == [mapping[str(selected)]["ref"]]
        assert (
            "knowledge_document_withdrawn"
            in (await store.input_freshness(rid))["reasons"]
        )
        assert life.prior_units(summary, None, issues, [])["analysis"]["findings"] == [
            analysis["findings"][1]
        ]
        base = life.eligible_ledger(prior, issues)
        for stage in ("Deep", "C6"):
            question = next(q.id for q in context.questions if q.id != "coverage")
            result = case_followup_input.build(
                stage,
                context,
                base,
                artifacts,
                question_id=question if stage == "Deep" else None,
            )
            assert words[0] not in str(result["messages"])
            assert all(
                life.row_key(row["ref"]) not in issues
                for row in result["source_map"].values()
            )
        assert artifacts[aid]["sha256"] == digest(body) and words[0] in str(body)
    async with flow.service.transaction(tenant) as store:
        withdrawn = (await life.documents(store.db, tenant, ids))[str(ids[0])]
        assert (
            await life.set_availability(
                store,
                ids[0],
                available=True,
                operation_key=uuid4(),
                expected_version=life.version(withdrawn),
            )
            == 2
        )
        now = await store.now()
    still, _, _ = await search(now)
    assert {r["record_id"] for r in still} == {str(ids[1])}
    async with flow.read.transaction(tenant, readonly=True) as store:
        await knowledge_source.index(store.db, tenant, ids, vectors=vectors)
        assert await life.revoked_rows(store, artifacts, context.captured_at) == {
            key: "knowledge_after_cutoff" for key in issues
        }
    restored, _, _ = await search(now)
    assert {r["record_id"] for r in restored} == set(map(str, ids))
