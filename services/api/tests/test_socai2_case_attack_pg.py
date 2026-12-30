from uuid import UUID, uuid4

import pytest
import test_socai2_response_advice_tasks_pg as pg
from sqlalchemy import select
from test_socai2_response_advice_case_pg import prepare

from app.socai2.baseline_store import F, StoreError
from app.socai2.case_attack_chain import DRAFT, VERSION
from app.socai2.case_service import CaseService

database = pg.database
pytestmark = pg.pytestmark


@pytest.mark.parametrize("with_graph", [False, True])
async def test_publish_and_read_immutable_chain(database, with_graph):
    tenant, owner, _writer, reader = database
    case = CaseService(owner)
    read = CaseService(reader)
    cid, rid, _actor, report = await prepare(owner, tenant)
    graph_id = None
    assert (await read.read_attack_chain(tenant, cid)).state == "missing"
    if with_graph:
        graph = await case.build_graph(tenant, cid, rid)
        assert graph == await case.build_graph(tenant, cid, rid)
        graph_id = UUID(graph["graph_artifact_id"])
        report = report.model_copy(update={"graph_artifact_id": graph_id})
    result = await case.publish(tenant, cid, rid, report)
    assert result == await case.publish(tenant, cid, rid, report)
    current = await read.read_attack_chain(tenant, cid)
    assert current.state == "current"
    chain = current.chain
    assert chain.run_id == rid and chain.graph_id == graph_id
    assert chain.result_id == UUID(result["result_id"]) and chain.revision == 1
    assert not chain.process.relations
    (item,) = chain.process.activities
    assert (item.kind != "signal") == with_graph
    assert item.evidence[0].alert_id == report.members[0].alert_id
    if with_graph:
        assert item.evidence[0].revision == 1
        assert item.outcome and item.evidence[0].fields
    else:
        assert "signals_only" in chain.process.gaps and chain.graph_state == "absent"
    history = await read.read_attack_chain(
        tenant, cid, run_id=rid, version_id=chain.version_id
    )
    assert history.chain == chain and history.state == "historical"
    from app.socai2.case_report_editions import editions, original
    async with read.transaction(tenant, readonly=True) as store:
        frozen = await original(store, cid, chain.result_id)
        assert frozen.run_id == rid and frozen.chain_version_id == chain.original_id
        assert len(frozen.sections) == 9
        assert await editions(store, cid, chain.result_id) == [frozen]
    for other, run in ((uuid4(), rid), (cid, uuid4())):
        with pytest.raises(StoreError):
            await read.read_attack_chain(tenant, other, run_id=run)
    async with case.transaction(tenant, readonly=True) as store:
        rows = (
            (
                await store.db.execute(
                    select(F.c.schema_version).where(
                        *store.where(F, F.c.run_id == rid, F.c.kind == "attack_chain")
                    )
                )
            )
            .scalars()
            .all()
        )
        assert sorted(rows) == sorted([DRAFT, VERSION] if with_graph else [VERSION])


async def test_case_chain_http(database, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from investigation_http.adapters.identity import BusinessContext
    from investigation_http.dependencies import case_service
    from investigation_http.main import app

    tenant, owner, _writer, reader = database
    cid, rid, actor, report = await prepare(owner, tenant)
    await CaseService(owner).publish(tenant, cid, rid, report)
    path = f"/api/v1/socai2/cases/{cid}/attack-chain"
    user = BusinessContext(tenant_id=tenant, user_id=actor.user_id, email="reviewer")
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(
        app.dependency_overrides, case_service, lambda: CaseService(reader)
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        actual = await client.get(path)
        assert actual.status_code == 200
        assert actual.json() == (
            await CaseService(reader).read_attack_chain(tenant, cid)
        ).model_dump(mode="json")
        params = {"version_id": actual.json()["chain"]["version_id"]}
        assert (await client.get(path, params=params)).status_code == 422
        assert (await client.get(path, params={**params, "run_id": rid})).json()[
            "state"
        ] == "historical"
        assert (
            await client.get(path + "?run_id=" + str(rid) + "&run_id=" + str(rid))
        ).status_code == 422
        assert (await client.get(path, params={"run_id": uuid4()})).status_code == 404


@pytest.mark.parametrize("with_graph", [False, True])
async def test_review_is_scoped_append_only_and_idempotent(
    database, monkeypatch, with_graph
):
    from httpx import ASGITransport, AsyncClient

    from investigation_http.adapters.identity import BusinessContext
    from investigation_http.dependencies import case_service
    from investigation_http.main import app

    tenant, owner, writer, _reader = database
    cid, rid, actor, report = await prepare(owner, tenant)
    case = CaseService(owner)
    if with_graph:
        graph = await case.build_graph(tenant, cid, rid)
        report = report.model_copy(
            update={"graph_artifact_id": UUID(graph["graph_artifact_id"])}
        )
    await case.publish(tenant, cid, rid, report)
    path = f"/api/v1/socai2/cases/{cid}/attack-chain"
    user = BusinessContext(tenant_id=tenant, user_id=actor.user_id, email="reviewer")
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(
        app.dependency_overrides, case_service, lambda: CaseService(writer)
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        original = (await client.get(path)).json()
        chain = original["chain"]
        (item,) = chain["process"]["activities"]
        post = path + "/reviews"
        data = {
            "assessment_id": original["assessment_id"],
            "run_id": str(rid),
            "version_id": chain["version_id"],
            "item_id": item["id"],
            "evidence": [0],
            "decision": "confirm",
            "operation_key": str(uuid4()),
            "reason": "已核对原记录",
        }
        for change, status in [
            ({"evidence": [1]}, 422),
            ({"evidence": [False]}, 422),
            ({"marks": ["possible_entry"]}, 422),
            (
                {
                    "decision": "correct",
                    "annotation": "核查",
                    "marks": ["key_activity", "key_activity"],
                },
                422,
            ),
            ({"reason": " "}, 422),
            ({"actor": "someone"}, 422),
            ({"item_id": "a" * 64}, 422),
            ({"assessment_id": str(uuid4())}, 409),
            ({"run_id": str(uuid4())}, 409),
        ]:
            assert (await client.post(post, json=data | change)).status_code == status
        if not with_graph:
            marked = data | {
                "decision": "correct",
                "annotation": "核查",
                "marks": ["possible_entry"],
            }
            assert (await client.post(post, json=marked)).status_code == 422
        saved = await client.post(post, json=data)
        assert saved.status_code == 200, saved.text
        assert (await client.post(post, json=data)).json() == saved.json()
        assert (
            await client.post(post, json=data | {"decision": "exclude"})
        ).status_code == 409
        assert (
            await client.post(post, json=data | {"operation_key": str(uuid4())})
        ).status_code == 409
        for i, (decision, status) in enumerate(
            [
                ("correct", "corrected"),
                ("supplement", "needs_evidence"),
                ("exclude", "excluded"),
            ]
        ):
            current = (await client.get(path)).json()["chain"]
            assert (
                current["revision"] == i + 2
                and current["original_id"] == chain["version_id"]
            )
            assert (
                current["process"]["activities"][0]["last_review"]["reviewer"]
                == user.email
            )
            next_request = dict(
                data,
                operation_key=str(uuid4()),
                version_id=current["version_id"],
                decision=decision,
            )
            if decision != "exclude":
                next_request["annotation"] = "补充核对维护授权"
            if decision == "correct" and with_graph:
                next_request.update(
                    marks=["possible_entry", "key_activity"], stage="access"
                )
            assert (await client.post(post, json=next_request)).status_code == 200
            revised = (await client.get(path)).json()["chain"]
            node = revised["process"]["activities"][0]
            assert node["review"] == status
            assert node["annotation"] == next_request.get("annotation")
            if decision == "correct" and with_graph:
                assert (
                    node["marks"] == ["possible_entry", "key_activity"]
                    and node["stage"] == "access"
                )
                marked_version = revised["version_id"]
            else:
                assert node["marks"] == [] and node["stage"] is None
        if with_graph:
            pinned = (
                await client.get(
                    path, params={"run_id": rid, "version_id": marked_version}
                )
            ).json()
            assert (
                pinned["chain"]["process"]["activities"][0]["annotation"]
                == "补充核对维护授权"
            )
            assert pinned["chain"]["process"]["activities"][0]["marks"] == [
                "possible_entry",
                "key_activity",
            ]
        old = await client.get(
            path, params={"run_id": str(rid), "version_id": chain["version_id"]}
        )
        assert old.json()["chain"] == chain
        assert (await client.post(post, json=data)).json() == saved.json()
        assert (await client.get(path)).json()["chain"]["revision"] == 5
        assert (await client.get(path)).json()["assessment_id"] == original[
            "assessment_id"
        ]


async def test_only_cited_material_is_reassessed(database, tmp_path):
    import json

    from test_socai2_response_advice import choice
    from test_socai2_response_advice_case_pg import runtime

    from app.socai2.case_attack_chain import ChainReviewRequest
    from app.socai2.response_advice_sources import resolve_source
    from app.socai2.response_advice_tasks import ResponseAdviceService

    class Gateway(pg.Gateway):
        async def complete(self, wire, timeout):
            reply = await super().complete(wire, timeout)
            reply["choices"][0]["message"]["content"] = json.dumps(
                {"items": self.items}
            )
            return reply

    gateway = Gateway()
    tenant, owner, writer, reader = database
    case, worker = runtime(writer, tmp_path, gateway)
    cid, rid, actor, report = await prepare(owner, tenant)
    graph = await CaseService(owner).build_graph(tenant, cid, rid)
    await case.publish(
        tenant,
        cid,
        rid,
        report.model_copy(
            update={"graph_artifact_id": UUID(graph["graph_artifact_id"])}
        ),
    )
    async with worker.transaction(tenant, readonly=True) as store:
        resolved = await resolve_source(store, "case", cid)
        p = await worker.projectors["case"](store, resolved)
        gateway.items = [
            choice(
                target_id=target_id,
                evidence_ids=[min(target.evidence_ids)],
                knowledge_ids=[],
                playbook_ids=[],
            )
            for target_id, target in p.context.targets.items()
            if target.target_type in ("case", "observation")
        ]
    assert len(gateway.items) == 2
    await worker.run_one(tenant)
    read = ResponseAdviceService(reader)
    before = await read.read(tenant, "case", cid)
    assert before.state == "completed" and not before.chain_reviews
    initial = await case.read_attack_chain(tenant, cid)
    item = initial.chain.process.activities[0]
    req = ChainReviewRequest(
        operation_key=uuid4(),
        assessment_id=initial.assessment_id,
        run_id=rid,
        version_id=initial.chain.version_id,
        item_id=item.id,
        decision="exclude",
        evidence=[0],
        reason="该活动不属于本次调查",
    )
    receipt = await case.review_attack_chain(tenant, cid, req, actor=actor)
    after = await read.read(tenant, "case", cid)
    assert before.advice == after.advice
    (affected,) = after.chain_reviews
    assert (
        affected.advice_id == before.advice.items[1].id and affected.item_id == item.id
    )
    assert affected.version_id == receipt.version_id and affected.run_id == rid
    historical = await read.read(
        tenant, "case", cid, assessment_id=initial.assessment_id
    )
    assert historical.advice == before.advice and not historical.chain_reviews


@pytest.mark.parametrize(
    ("with_graph", "replace_triage"), [(True, False), (False, False), (True, True)]
)
async def test_frozen_attack_labels_and_prior_analysis_are_separate(
    database, monkeypatch, with_graph, replace_triage
):
    from httpx import ASGITransport, AsyncClient
    from test_socai2_response_advice_alert_pg import new_alert, publication

    from app.socai2.alert_attck import AlertAttckMapping
    from app.socai2.baseline_context import reference
    from app.socai2.stage_results import A, StageResultService
    from investigation_http.adapters.identity import BusinessContext
    from investigation_http.dependencies import case_service
    from investigation_http.main import app

    tenant, owner, writer, reader = database
    aid = await new_alert(
        owner,
        tenant,
        detection={
            "tactics": ["TA0001", "TA0001", "Discovery", "T1078", "TA9999"],
            "techniques": ["T1078", None, "TA0001", {}, "T9999"],
        },
    )
    stage = StageResultService(writer)
    async with stage.transaction(tenant, readonly=True) as store:
        mid = await store.db.scalar(select(A.c.latest_material_id).where(A.c.id == aid))
    run, out = await publication(stage, tenant, aid)
    mapping = AlertAttckMapping(
        tactic_id="TA0001",
        tactic_name="Initial Access",
        technique_id="T1078",
        technique_name="Valid Accounts",
        source_refs=[
            reference(
                "alert_material", mid, "observation", "$.ocsf_json.activity.action"
            )
        ],
    )
    payload = out.model_copy(update={"attck_mappings": [mapping]})
    assert (await stage.finish(tenant, run, payload, alert_delivery_state="complete"))[
        "adopted"
    ]
    case = CaseService(owner)
    cid, rid, actor, report = await prepare(owner, tenant, alert_id=aid)
    if replace_triage:
        # A second accepted triage replaces the live explanation after C1, before C5.
        other, empty = await publication(stage, tenant, aid)
        assert (
            await stage.finish(tenant, other, empty, alert_delivery_state="complete")
        )["adopted"]
    if with_graph:
        graph = await case.build_graph(tenant, cid, rid)
        report = report.model_copy(
            update={"graph_artifact_id": UUID(graph["graph_artifact_id"])}
        )
    await case.publish(tenant, cid, rid, report)
    current = await CaseService(reader).read_attack_chain(tenant, cid)
    view = await CaseService(reader).read_attack_chain(tenant, cid, run_id=rid)
    if replace_triage:
        assert not current.chain and current.state == "missing"
    else:
        assert current.state == "current" and current.chain == view.chain
    assert len(view.chain.process.activities) == 1 and not view.chain.process.relations
    item = view.chain.process.activities[0]
    assert item.review == "pending" and item.stage is None
    assert (item.kind == "signal") == (not with_graph)
    catalog = [(m.origin, m.tactic_id, m.technique_id) for m in item.mappings]
    expected = [("detection", "TA0001", None), ("detection", None, "T1078")]
    if with_graph:
        expected.append(("triage", "TA0001", "T1078"))
        assert item.mappings[-1].run_id == UUID(str(run))
    assert catalog == expected
    assert all(
        m.material_id == mid and m.revision == 1 and m.alert_id == aid
        for m in item.mappings
    )
    assert [m.source_path for m in item.mappings[:2]] == [
        "$.detection.tactics.0",
        "$.detection.techniques.0",
    ]
    user = BusinessContext(tenant_id=tenant, user_id=actor.user_id, email="reviewer")
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(
        app.dependency_overrides, case_service, lambda: CaseService(reader)
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        path = f"/api/v1/socai2/cases/{cid}/attack-chain"
        result = await client.get(
            path, params={"run_id": rid, "version_id": view.chain.version_id}
        )
        assert result.status_code == 200
        assert result.json()["chain"] == view.chain.model_dump(mode="json")


async def test_manual_additions_and_exact_review_across_runs(database, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from app.socai2.baseline_contracts import FULL_EXECUTOR_VERSION, Start
    from app.socai2.case_contracts import PrepareBaseline
    from app.socai2.runtime_policy import active_policy
    from investigation_http.adapters.identity import BusinessContext
    from investigation_http.dependencies import case_service
    from investigation_http.main import app

    tenant, owner, writer, _ = database
    cid, rid, actor, report = await prepare(owner, tenant)
    case = CaseService(owner)

    async def publish_graph(run):
        graph = await case.build_graph(tenant, cid, run)
        await case.publish(
            tenant,
            cid,
            run,
            report.model_copy(
                update={
                    "operation_key": uuid4(),
                    "graph_artifact_id": UUID(graph["graph_artifact_id"]),
                }
            ),
        )

    await publish_graph(rid)
    path = f"/api/v1/socai2/cases/{cid}/attack-chain"
    user = BusinessContext(tenant_id=tenant, user_id=actor.user_id, email="reviewer")
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(
        app.dependency_overrides, case_service, lambda: CaseService(writer)
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        original = (await client.get(path)).json()
        (observed,) = original["chain"]["process"]["activities"]

        async def save(**fields):
            view = (await client.get(path)).json()
            payload = {
                "assessment_id": view["assessment_id"],
                "run_id": str(rid),
                "version_id": view["chain"]["version_id"],
                "operation_key": str(uuid4()),
                "decision": "confirm",
                "reason": "人工复核",
                **fields,
            }
            response = await client.post(path + "/reviews", json=payload)
            assert response.status_code == 200
            current = (await client.get(path)).json()["chain"]
            assert current["version_id"] == response.json()["version_id"]
            return current

        await save(item_id=observed["id"])
        first = await save(add_activity={"action": "人工补记"})
        node = first["process"]["activities"][-1]
        assert node["id"] == first["changed_item_id"]
        assert node["manual"] and node["review"] == "confirmed" and not node["evidence"]
        assert node["last_review"]["reason"] and node["last_review"]["reviewer"]
        second = await save(
            add_relation={
                "kind": "propagation",
                "left": observed["id"],
                "right": node["id"],
            }
        )
        (edge,) = second["process"]["relations"]
        assert edge["manual"] and edge["directed"] and edge["review"] == "confirmed"
        assert not edge["evidence"] and edge["id"] == second["changed_item_id"]
        third = await save(
            add_activity={"action": "附原件"},
            evidence_from=[{"item_id": observed["id"], "index": 0}],
        )
        assert third["process"]["activities"][-1]["evidence"] == observed["evidence"]
        last = await save(item_id=edge["id"], decision="exclude")
        assert last["process"]["relations"][0]["review"] == "excluded"

    pending = await case.prepare_baseline(
        tenant,
        cid,
        PrepareBaseline(operation_key=uuid4(), expected_scope_revision=1),
        actor=actor,
    )
    async with case.transaction(tenant) as store:
        limits = active_policy().case.limits(await store.now(), FULL_EXECUTOR_VERSION)

    async def idle(claim):
        assert claim.newly_claimed

    run = pending.pending_run_id
    await case.start(
        tenant,
        cid,
        run,
        Start(operation_key=uuid4(), expected_scope_revision=1),
        actor=actor,
        executor=idle,
        executor_version=FULL_EXECUTOR_VERSION,
        limits=limits,
    )
    await publish_graph(run)
    current = (await case.read_attack_chain(tenant, cid, run_id=run)).chain
    (carried,) = current.process.activities
    assert carried.review == "confirmed" and carried.carried_from == UUID(
        last["version_id"]
    )
    assert carried.id != observed["id"] and carried.evidence[0].artifact_id != UUID(
        observed["evidence"][0]["artifact_id"]
    )
    assert not current.process.relations
    historical = await case.read_attack_chain(
        tenant, cid, run_id=rid, version_id=UUID(second["version_id"])
    )
    assert historical.chain.process.relations[0].review == "confirmed"
