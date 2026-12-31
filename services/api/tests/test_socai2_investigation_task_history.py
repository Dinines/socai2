"""Trace the dispatcher question from a scoped alert reference to its saved wire."""

import json
import os
from pathlib import Path

import pytest
import test_socai2_investigation_alert_reference as references
import test_socai2_investigation_task_execution as dispatcher
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import knowledge_history
from app.socai2.investigation_answer_review import prepare_questions
from app.socai2.investigation_packet_reuse import verified_exchange

profile, frozen, run = dispatcher.profile, dispatcher.frozen, dispatcher.run
goal, setup, selected_policy = (
    dispatcher.goal,
    dispatcher.setup,
    dispatcher.selected_policy,
)
base_loaded, base_linked = dispatcher.loaded, dispatcher.linked
application, worker = dispatcher.application, dispatcher.worker
history = references.history


@pytest.fixture
def loaded(base_loaded, tmp_path):
    path = Path(os.environ["SOCAI2_INVESTIGATION_MEMORY_PROFILE"])
    assert path.parent == tmp_path
    path.write_text(json.dumps({**json.loads(path.read_bytes()), "use_history": True}))


@pytest.fixture
def linked(base_linked, history):
    # Build the synthetic Case before claim, using the history fixture's topic.
    original = base_linked.original
    for row in original.rows:
        aid = str(row["alert_id"])
        row["ocsf_json"]["process"].update(
            history.materials[aid]["ocsf_json"]["process"]
        )
        original.context.alerts[aid].alert.update(
            event_time=history.context.scope.window_end.isoformat(),
            event_time_source="source",
        )
    return base_linked


async def test_opening_history_reaches_wire_but_never_evidence(
    application, worker, history, monkeypatch, tmp_path
):
    store, service = application.store, application.service
    # The preview now verifies the reference in a second, read-only transaction.
    monkeypatch.setattr(service, "transaction", worker.service.transaction)
    tenant, case = store.tenant_id, store.case_id
    manifest = history.manifest.model_copy(update={"tenant_id": tenant})
    path = Path(os.environ[refs.MANIFEST])
    assert path.parent == tmp_path
    path.write_text(manifest.model_dump_json())
    history.row["alert"]["tenant_id"] = str(tenant)
    point = refs.point(tenant, history.card, history.profile, manifest.profile_sha256)
    history.points.append(point)

    async def source_row(db, owner, aid):
        assert db is store.db and owner == tenant and store.in_transaction
        assert (
            aid == history.row["alert"]["id"]
            and aid not in store.current.context.alerts
        )
        return history.row

    monkeypatch.setattr(knowledge_history, "source_row", source_row)
    execute = store.db.execute
    ledger = {"knowledge_queries": [], "context_items": [], "knowledge_uses": []}

    async def record(statement, params=None):
        if params is None:
            return await execute(statement)
        assert store.in_transaction and params["tenant"] == tenant
        for table, rows in ledger.items():
            if str(statement).strip().startswith(f"INSERT INTO socai2.{table}"):
                rows.append(params)
                return
        pytest.fail("Unexpected parameterized statement")

    monkeypatch.setattr(store.db, "execute", record)
    result = await dispatcher.execute(application, worker)
    assert result.state == "returned" and result.context.history_status == "matched"
    assert len(result.calls) == 1 and result.decision.final_reservation
    (search,) = history.searches
    assert set(search["filter"]["must_not"][0]["match"]["any"]) == set(
        store.current.context.alerts
    )
    snapshot = await service.read_investigation_context(
        tenant, case, result.context.artifact_id
    )
    (item,) = snapshot.history["items"]
    assert item["reference"]["document_id"] == point["id"]
    assert item["reference"]["source"] == history.card["source"]
    assert not snapshot.history["deferred"]
    (query,) = ledger["knowledge_queries"]
    (selected,) = ledger["context_items"]
    assert query["case"] == case and query["prepared"] == snapshot.artifact_id
    assert selected["query"] == query["query"]
    assert json.loads(selected["snapshot"]) == item
    uses = ledger["knowledge_uses"]
    assert [use["action"] for use in uses] == ["selected", "sent"]
    assert all(
        use["item"] == selected["item"] and use["request"] == query["analysis"]
        for use in uses
    )
    record = await service.read_investigation_analysis(
        tenant, case, result.analysis.analysis_id
    )
    messages, mapping, schema = prepare_questions(snapshot)
    assert record.request["wire"] == application.gateway.complete.await_args.args[0]
    assert verified_exchange(record.request, record.response, messages, schema)
    (question,) = json.loads(messages[1]["content"])["questions"]
    (reference,) = question["history"]
    assert reference["role"] == "historical_reference" and reference["observations"]
    assert set(reference) <= {
        "ref",
        "role",
        "alerts",
        "event_time",
        "observations",
        "triage",
        "feedback",
    }
    assert "triage" in reference or "feedback" in reference
    assert snapshot.sources[reference["ref"]]["question"] == question["ref"]
    assert snapshot.sources[reference["ref"]]["history_index"] == 0
    assert reference["alerts"] and set(reference["alerts"]) <= {
        m["alert"] for m in question["materials"]
    }
    assert reference == {
        k: v
        for k, v in snapshot.packets[0].view["history"][0].items()
        if k != "question"
    }
    assert record.mapping == mapping and reference["ref"] not in mapping
    (binding,) = result.decision.binding.questions
    preview = await service.read_investigation_candidate(
        tenant, case, result.candidate_source, binding.question_id
    )
    assert preview.prepared_artifact_id == snapshot.artifact_id
    assert preview.version == binding.version
    assert {f.ref for f in preview.fields} == set(mapping)
    assert {c.ref for c in preview.answer.checks} == set(mapping)
    assert (await service.read_investigation_memory(tenant, case)).questions[
        0
    ].current_answer is None
    assert await application.handler.read(*store.locator) == result
    assert len(history.searches) == application.gateway.complete.await_count == 1
    history.execute.assert_not_called()
