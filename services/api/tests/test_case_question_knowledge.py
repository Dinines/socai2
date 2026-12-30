"""Question-bound history on independent PG connections with local vector/model doubles."""

import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
import test_socai2_investigation_alert_refresh_pg as history
import test_socai2_manual_questions_pg as fixtures
from app.socai2 import baseline_enrichment_sources as sources
from app.socai2 import knowledge_fulltext, knowledge_ledger
from app.socai2.baseline_contracts import FULL_EXECUTOR_VERSION, Start
from app.socai2.baseline_store import R, StoreError
from app.socai2.case_contracts import PrepareBaseline
from app.socai2.investigation_context_contracts import MemoryContextRequest
from app.socai2.investigation_memory_contracts import OpenQuestion, WriteAnswer
from app.socai2.knowledge_answer import read_answer_basis
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import case_service
from investigation_http.main import app
from sqlalchemy import select, text

pytestmark = fixtures.pytestmark
manual_case = fixtures.manual_case


class QuestionGateway(activity.Gateway):
    async def complete(self, wire, timeout):
        reply = await super().complete(wire, timeout)
        (question,) = json.loads(wire["messages"][1]["content"])["questions"]
        self.aliases = [item["ref"] for item in question["history"]]
        if self.cite:
            message = reply["choices"][0]["message"]
            body = json.loads(message["content"])
            body["answers"][0]["knowledge_refs"] = self.aliases
            message["content"] = json.dumps(body)
        return reply


async def inline_baseline(flow, initial, monkeypatch):
    """Use an inline Run for explicit questions. Task Runs already own their analysis claim."""
    tenant, case = flow.tenant, flow.cid
    initial_run = await flow.execute(initial)
    policy, _ = knowledge_fulltext.rules()
    async with flow.service.transaction(tenant) as store:
        frozen = await store.read_context(case, initial_run)
        (alert,) = frozen.alerts.values()
        questions = [q.id for q in frozen.questions if q.id != "coverage"][:2]
        for qid in questions:
            await store.db.execute(
                text("""
                INSERT INTO public.aisoc_kb_documents
                  (id,tenant_id,title,content,doc_kind,tags,chunk_index,chunk_total,created_at,updated_at)
                VALUES (:id,:tenant,:title,:content,:kind,:tags,0,1,clock_timestamp(),clock_timestamp())
            """),
                {
                    "id": uuid4(),
                    "tenant": tenant,
                    "title": uuid4().hex,
                    "content": alert.alert["title"],
                    "kind": policy.document_kinds[0],
                    "tags": [
                        policy.guidance_tag,
                        policy.applicability.tag_prefix + "question=" + qid,
                    ],
                },
            )
    async with flow.read.transaction(tenant, readonly=True) as store:
        revision = (await store.case(case, lock=False))["scope_revision"]
        now = await store.now()
        limits = activity.active_policy().case.limits(now, FULL_EXECUTOR_VERSION)
    pending = await flow.service.prepare_baseline(
        tenant,
        case,
        PrepareBaseline(operation_key=uuid4(), expected_scope_revision=revision),
        actor=flow.actor,
    )
    rid = pending.pending_run_id
    monkeypatch.delenv("SOCAI2_KNOWLEDGE_PROFILE", raising=False)
    monkeypatch.setattr(sources, "connected", lambda source: source == "knowledge")
    original = activity._case_answer

    def baseline_answer(prepared, context):
        # The shared gateway double expects task comparison metadata. For an inline
        # baseline its equivalent is frozen in the C6 request by the executor.
        if prepared["case_boundary"].get("stage") == "C6":
            prior = prepared["case_boundary"]["fixed_comparison"]["selection"]
            context = context.model_copy(
                update={
                    "update_context": {
                        "comparison_context": {
                            "state": prior["state"],
                            "comparison_result_id": prior["result_id"],
                        }
                    }
                }
            )
        return original(prepared, context)

    monkeypatch.setattr(activity, "_case_answer", baseline_answer)
    await flow.service.start_full(
        tenant,
        case,
        rid,
        Start(
            window_start=now - timedelta(hours=1),
            window_end=now,
            operation_key=uuid4(),
            expected_scope_revision=revision,
        ),
        actor=flow.actor,
        limits=limits,
        gateway=activity.Gateway(flow, {"subject_type": "case", "subject_id": case}),
        lake=SimpleNamespace(configured=lambda: False),
    )
    async with flow.read.transaction(tenant, readonly=True) as store:
        step = activity.m.RunSteps.__table__
        tool_step = await store.one(
            select(step).where(
                *store.where(step, step.c.run_id == rid, step.c.name == "knowledge")
            )
        )
        assert tool_step["state"] == "completed"
        basis = await knowledge_ledger.read_basis(store, rid, tool_step["id"])
        owners = {q["id"]: q["question_id"] for q in basis["queries"]}
        assert set(questions) <= set(owners.values())
        assert any(q["plan"]["candidates"] for q in basis["queries"])
        sent = {
            i["id"]: owners[i["query_id"]]
            for i in basis["items"]
            if i["snapshot"]["stage"] == "C3"
        }
        assert set(sent.values()) == set(questions)
        for item in sent:
            assert {u["action"] for u in basis["uses"] if u["item_id"] == item} == {
                "selected",
                "sent",
            }
    return rid


@pytest.mark.parametrize("decision", ["select", "omit", "withdraw"])
async def test_knowledge_answer_scope_isolation(manual_case, monkeypatch, tmp_path, decision):
    flow, _, initial = manual_case
    tenant, case = flow.tenant, flow.cid
    tool, path, profile, sha, _ = history.setup(monkeypatch, tmp_path)
    aid, _, _ = await history.prior(flow)
    extra, _, _ = await history.prior(flow)
    cards = [await history.refs.latest_card(flow.read, tenant, key, profile) for key in (aid, extra)]
    manifest = history.refs.Manifest(
        tenant_id=tenant,
        profile_sha256=sha,
        collection=profile.vector.collection,
        sources=[history.refs.Source.model_validate_json(json.dumps(card["source"])) for _, card in cards],
    )
    bound = tmp_path / "manifest.json"
    bound.write_text(manifest.model_dump_json())
    monkeypatch.setenv(history.refs.MANIFEST, str(bound))
    rid = await inline_baseline(flow, initial, monkeypatch)
    catalog = await flow.read.read_investigation_catalog(tenant, case, rid)
    for question in catalog.questions[:2]:
        await flow.service.write_investigation_memory(
            tenant,
            case,
            OpenQuestion(
                operation_key=uuid4(),
                run_id=rid,
                context_artifact_id=catalog.context_artifact_id,
                question_key=question.question_id,
                proposition=uuid4().hex,
            ),
            actor=flow.actor,
        )
    first, second = (await fixtures.memory(flow)).questions

    async def analyze(question, cite):
        gateway = QuestionGateway(flow, {"subject_type": "case", "subject_id": case})
        gateway.cite = cite
        runtime = flow.service.task_memory
        result = await flow.service.run_investigation_memory(
            tenant,
            case,
            MemoryContextRequest(
                operation_key=uuid4(),
                run_id=rid,
                context_artifact_id=catalog.context_artifact_id,
                expected_sequence=(await fixtures.memory(flow)).sequence,
                question_ids=[question.question_id],
            ),
            actor=flow.actor,
            profile_path=runtime.profile.model_copy(update={"use_history": True}),
            workflow=runtime.workflow,
            gateway=gateway,
        )
        assert result.analysis is not None
        return result, gateway.aliases

    async def run_and_step_ids():
        async with flow.read.transaction(tenant, readonly=True) as store:
            steps = activity.m.RunSteps.__table__
            query = (
                select(R.c.id, steps.c.id)
                .outerjoin(
                    steps,
                    (steps.c.run_id == R.c.id) & (steps.c.tenant_id == R.c.tenant_id),
                )
                .where(*store.where(R, R.c.case_id == case))
            )
            return set((await store.db.execute(query)).all())

    before = await run_and_step_ids()
    with history.local_collection(monkeypatch, profile):
        indexed = await history.index.index_once(
            flow.read,
            path,
            manifest,
            reserve=lambda v: tool.save(tmp_path / "intent.json", v),
        )
        assert indexed["state"] == "completed"
        old = await analyze(first, True)
        other = await analyze(second, False)
        await flow.service.write_investigation_memory(
            tenant,
            case,
            WriteAnswer(
                operation_key=uuid4(),
                question_id=first.question_id,
                expected_version=first.version,
                verdict="unresolved",
                answer=activity.REVIEW,
                change_reason=activity.REVIEW,
                gaps=[activity.REVIEW],
                next_step=activity.REVIEW,
                support=[],
                counter=[],
            ),
            actor=flow.actor,
        )
        revised = next(
            q
            for q in (await fixtures.memory(flow)).questions
            if q.question_id == first.question_id
        )
        assert revised.version > first.version
        new = await analyze(revised, True)

        async with flow.read.transaction(tenant, readonly=True) as store:
            for q, (result, aliases), cited in [
                (first, old, True),
                (second, other, False),
                (revised, new, True),
            ]:
                analysis = result.analysis.analysis_id
                rows = await read_answer_basis(
                    store, case, analysis, q.question_id, q.version
                )
                assert len(rows) == 2
                for index, row in enumerate(rows):
                    assert str(row["question_id"]) == str(q.question_id)
                    assert row["revision"] == q.version
                    assert row["alias"] == aliases[index]
                    assert row["current"]
                    assert row["location"] == (
                        f"$.answers[0].knowledge_refs[{index}]" if cited else None
                    )
                    assert row["source_run_id"] == rid
                    assert row["request_id"] == analysis
                    assert row["prepared_artifact_id"] == result.context.artifact_id
                    assert set(row["actions"]) == (
                        {"selected", "sent", "cited"} if cited else {"selected", "sent"}
                    )
            with pytest.raises(StoreError, match="knowledge_answer_scope_mismatch"):
                await read_answer_basis(
                    store,
                    case,
                    old[0].analysis.analysis_id,
                    second.question_id,
                    second.version,
                )
            with pytest.raises(StoreError, match="knowledge_answer_scope_mismatch"):
                await read_answer_basis(
                    store,
                    case,
                    old[0].analysis.analysis_id,
                    first.question_id,
                    revised.version,
                )

        user = BusinessContext(tenant, flow.actor.user_id, flow.actor.name)
        monkeypatch.setattr(app.state, "business_context", user, raising=False)
        monkeypatch.setitem(app.dependency_overrides, case_service, lambda: flow.read)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://isolated.local"
        ) as client:
            path = f"/api/v1/socai2/cases/{case}/war-room"
            actions = (await client.get(f"{path}/actions")).raise_for_status().json()
            choices = {q["question_id"]: q["candidates"] for q in actions["questions"]}
            (option,) = choices[str(revised.question_id)]
            (uncited,) = choices[str(second.question_id)]
            assert uncited["knowledge_refs"] == []
            ref, unselected = option["knowledge_refs"]
            selected = next(row for row in rows if str(row["item_id"]) == ref["item_id"])
            removed = selected["snapshot"]["reference"]["source"]
            kept = [s for s in manifest.sources if s.model_dump(mode="json") != removed]
            assert len(kept) == 1
            withdrawn = manifest.model_copy(update={"sources": kept})
            assert ref["alias"] in new[1] and ref["feedback"]
            url = f"{path}/questions/{revised.question_id}/confirm"
            body = {
                "operation_key": str(uuid4()),
                "option_id": option["option_id"],
                "expected_version": revised.version,
                "reason": uuid4().hex,
                "checks": [],
            }
            if decision != "omit":
                body["knowledge_item_ids"] = [ref["item_id"]]
            if decision == "withdraw":
                bound.write_text(withdrawn.model_dump_json())
                assert (await client.post(url, json=body)).status_code == 409
            else:
                receipt = (await client.post(url, json=body)).raise_for_status().json()
                assert receipt["adopted_knowledge_item_ids"] == body.get("knowledge_item_ids", [])
                bound.write_text(withdrawn.model_dump_json())
                assert (await client.post(url, json=body)).json() == receipt
                changed = {**body, "knowledge_item_ids": [unselected["item_id"]]}
                assert (await client.post(url, json=changed)).status_code == 409
            async with flow.read.transaction(tenant, readonly=True) as store:
                rows = await read_answer_basis(
                    store, case, new[0].analysis.analysis_id, revised.question_id, revised.version
                )
                assert len(rows) == 2
                for saved in rows:
                    assert not saved["current"]
                    adopted = decision == "select" and str(saved["item_id"]) == ref["item_id"]
                    assert saved["actions"].count("adopted") == int(adopted)
                    assert [str(key) for key in saved["operation_ids"] or []] == (
                        [body["operation_key"]] if adopted else []
                    )

    assert await run_and_step_ids() == before
