"""Isolated PostgreSQL, actual recommendations and query, vector transport replaced."""

from datetime import timedelta
from uuid import uuid4

import pytest
import test_case_purpose_knowledge as kb
import test_socai2_experience_recommendations_pg as reviews
from app.socai2 import experience_publication as pub
from app.socai2 import knowledge_config, knowledge_lifecycle, knowledge_source
from app.socai2.baseline_store import StoreError, digest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import (
    BusinessContext,
    configure_trusted_access,
)
from investigation_http.dependencies import case_service
from investigation_http.external_routes.experiences import router
from test_socai2_knowledge_lifecycle_pg import Index

flow, pytestmark = reviews.flow, reviews.pytestmark


async def test_reviewed_guidance_publication(flow, monkeypatch):
    f = flow
    profile = kb.profile()
    fingerprint = digest(profile.model_dump(mode="json"))
    for module in (knowledge_config, knowledge_source):
        monkeypatch.setattr(module, "load", lambda: (profile, fingerprint))
    other = uuid4()
    await f.add(uuid4(), other, "low")
    for aid in (f.moving, other):
        await reviews.material(f, aid)
    async with reviews.client(f) as api:
        await reviews.feedback(api, f.moving)
        await reviews.feedback(api, other)
    (item,) = await reviews.read(f)

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    configure_trusted_access(app)
    app.state.business_context = BusinessContext(
        f.tenant, f.actor.user_id, f.actor.name
    )
    app.dependency_overrides[case_service] = lambda: f.cases

    async def check_choices(available, expected):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as http:
            response = await http.get("/api/v1/socai2/experiences/recommendations")
        assert response.status_code == 200
        (row,) = response.json()["items"]
        assert row.pop("selectable_conditions_available") is available
        assert row.pop("selectable_conditions") == expected
        assert row == item.model_dump(
            mode="json",
            exclude={"selectable_conditions", "selectable_conditions_available"},
        )

    choices = pub.selectable_conditions(item)
    assert choices
    await check_choices(True, choices)
    with monkeypatch.context() as patch:

        def unavailable():
            raise pub.SourceUnavailable("knowledge_profile_missing_or_invalid")

        patch.setattr(knowledge_config, "load", unavailable)
        await check_choices(False, [])
        empty = profile.model_copy(deep=True)
        for name, facet in empty.applicability.facets.items():
            empty.applicability.facets[name] = facet.model_copy(update={"topic": False})
        patch.setattr(knowledge_config, "load", lambda: (empty, fingerprint))
        await check_choices(True, [])

    vectors = Index([])
    async with f.cases.transaction(f.tenant) as store:
        now = await store.now()
    body = pub.PublishExperience(
        operation_key=uuid4(),
        document_id=uuid4(),
        version_id=uuid4(),
        recommendation_id=item.id,
        source_version=item.version,
        applicability=pub.selectable_conditions(item),
        limitations=[uuid4().hex],
        title=uuid4().hex,
        text=uuid4().hex,
        expires_at=now + timedelta(days=1),
    )
    key = next(k for k in kb.keys(profile) if k["purpose"] == "investigation_guidance")
    key.update(
        profile_sha256=fingerprint,
        facets={
            name: [value]
            for name, value in (v.split("=", 1) for v in body.applicability)
        },
    )
    args = {"parameters": {"selectors": [key]}}

    async def search():
        return (await knowledge_source.query(f.cases, f.tenant, args, vectors=vectors))[
            0
        ]

    async def publish(command):
        async with f.cases.transaction(f.tenant) as store:
            return await pub.publish(store, command, f.actor, vectors=vectors)

    with pytest.raises(StoreError, match="experience_source_changed"):
        await publish(body.model_copy(update={"source_version": uuid4().hex}))
    with pytest.raises(StoreError, match="experience_conditions_invalid"):
        await publish(body.model_copy(update={"applicability": [uuid4().hex]}))
    vectors.fail = True
    with pytest.raises(StoreError, match="experience_index_unavailable"):
        await publish(body)
    vectors.fail = False
    async with f.cases.transaction(f.tenant) as store:
        assert not (await pub.publications(store)).items
    assert await reviews.read(f) == [item]
    assert not await search()
    result = await publish(body)
    assert (
        result.available
        and await publish(body.model_copy(update={"operation_key": uuid4()})) == result
    )
    (row,) = await search()
    assert row["record_id"] == str(body.document_id)
    assert body.limitations[0] in row["record"]["content"]
    assert str(item.id) in row["record"]["source_url"]
    assert not row["applicability"]["generic"]
    async with f.cases.transaction(f.tenant) as store:
        assert result in (await pub.publications(store)).items
        doc = (
            await knowledge_lifecycle.documents(store.db, f.tenant, [body.document_id])
        )[str(body.document_id)]
        assert (
            knowledge_lifecycle.unavailable(doc, f.tenant, body.expires_at)
            == "knowledge_document_expired"
        )
        command = pub.WithdrawExperience(
            operation_key=uuid4(),
            document_id=body.document_id,
            version_id=body.version_id,
        )
        withdrawn = await pub.withdraw(store, command, f.actor)
    assert not withdrawn.available and not await search()
    assert await publish(body) == withdrawn
    async with f.cases.transaction(f.tenant) as store:
        assert await pub.withdraw(store, command, f.actor) == withdrawn
        assert withdrawn in (await pub.publications(store)).items
        checked = await knowledge_lifecycle.recheck(
            store, {"tool_name": "knowledge", "rows": [row]}, row["binding"]["as_of"]
        )
        assert checked["rows"][0]["input_exclusion"] == "knowledge_document_withdrawn"
    assert await reviews.read(f) == [item]
    counter = uuid4()
    await f.add(uuid4(), counter, "low")
    await reviews.material(f, counter)
    async with reviews.client(f) as api:
        await reviews.feedback(api, counter, disposition="true_positive")
    conflict = next(r for r in await reviews.read(f) if r.id == item.id)
    with pytest.raises(StoreError, match="experience_conflicting"):
        await publish(
            body.model_copy(
                update={
                    "document_id": uuid4(),
                    "version_id": uuid4(),
                    "operation_key": uuid4(),
                    "source_version": conflict.version,
                }
            )
        )
