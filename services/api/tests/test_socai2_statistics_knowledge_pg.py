"""Exercise the reader against ledger fixtures and a reviewed publication."""

from datetime import timedelta
from uuid import uuid4

import test_case_purpose_knowledge as kb
import test_socai2_experience_recommendations_pg as reviews
from app.socai2 import experience_publication as pub
from app.socai2 import knowledge_config, knowledge_source
from app.socai2 import statistics_knowledge as knowledge
from app.socai2.baseline_store import digest
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_core import aggregate
from sqlalchemy import text
from test_socai2_knowledge_lifecycle_pg import Index

flow, pytestmark = reviews.flow, reviews.pytestmark


async def _read(f, **kwargs):
    async with f.cases.transaction(f.tenant, readonly=True) as store:
        await store.db.execute(text("SET LOCAL ROLE socai2_reader"))
        query = StatisticsQuery(**kwargs)
        at = query.as_of or await store.now()
        facts = await knowledge.load(store, query, at)
        return aggregate("knowledge", knowledge, facts, query, at)


async def _ledger(f, document, version):
    case = await f.create(alert_ids=[f.moving])
    p = {
        "t": f.tenant,
        "c": case,
        "a": uuid4(),
        "i": uuid4(),
        "d": document,
        "v": str(version),
        "r": uuid4(),
        "o": uuid4(),
    }
    async with f.cases.transaction(f.tenant) as store:
        await store.db.execute(
            text("""
        INSERT INTO socai2.artifacts(tenant_id,id,case_id,kind,schema_version,content_json,mime_type,
          captured_at,material_state,source_refs,retention)
        VALUES (:t,:a,:c,'input_snapshot','1','{}','application/json',clock_timestamp(),'complete','[]','{}')
        """),
            p,
        )
        for status in ("empty", "failed", "matched"):
            p.update(q=uuid4(), status=status)
            await store.db.execute(
                text("""
            INSERT INTO socai2.knowledge_queries(tenant_id,id,subject_kind,subject_id,material_version,
            prepared_artifact_id,analysis_id,question_id,revision,request_id,need_key,purpose,channel,
            attempt,as_of,input_digest,status,plan)
            VALUES (:t,:q,'case',:c,'1',:a,:r,:status,1,:r,'history','historical_case_reference',
            'vector',1,clock_timestamp(),'digest',:status,'{}')
            """),
                p,
            )
        await store.db.execute(
            text("""
        INSERT INTO socai2.context_items(tenant_id,id,query_id,scope_digest,alias,document_id,revision,
        purpose,snapshot_digest,snapshot)
        VALUES (:t,:i,:q,'scope','ref',:d,:v,'historical_case_reference','digest','{}')
        """),
            p,
        )
        await store.db.execute(
            text("""
        INSERT INTO socai2.knowledge_uses(tenant_id,id,item_id,action,request_id,original_id,location,operation_id)
        VALUES (:t,gen_random_uuid(),:i,'sent',:r,:o,NULL,NULL),
        (:t,gen_random_uuid(),:i,'cited',:r,:o,'a',NULL),(:t,gen_random_uuid(),:i,'cited',:r,:o,'b',NULL),
        (:t,gen_random_uuid(),:i,'adopted',NULL,NULL,NULL,gen_random_uuid())
        """),
            p,
        )


async def test_knowledge_ledger(flow):
    await _ledger(flow, uuid4(), uuid4())
    page = await _read(flow, dimension="status")
    queries = [i for i in page.items if i.kind == "knowledge_query"]
    assert {i.dimensions["status"] for i in queries} == {"failed", "matched", "empty"}
    assert all("use_id" not in i.refs for i in queries)
    m = page.summary
    assert m["queries"].value == 3
    assert m["hits"].value == m["empty"].value == m["failed"].value == 1
    assert m["hit_rate"].value == 0.5
    assert (
        m["sent"].value
        == m["cited"].value
        == m["citation_rate"].value
        == m["adopted"].value
        == 1
    )
    assert (await _read(flow, source_namespace="lyc-unused")).summary[
        "hit_rate"
    ].value is None


async def test_publication_history(flow, monkeypatch):
    f = flow
    before = await _read(f)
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
    body = pub.PublishExperience(
        operation_key=uuid4(),
        document_id=uuid4(),
        version_id=uuid4(),
        recommendation_id=item.id,
        source_version=item.version,
        applicability=pub.selectable_conditions(item),
        limitations=["review"],
        title="review",
        text="review",
        expires_at=before.as_of + timedelta(days=1),
    )
    async with f.cases.transaction(f.tenant) as store:
        await pub.publish(store, body, f.actor, vectors=Index([]))
    await _ledger(f, body.document_id, body.version_id)
    async with f.cases.transaction(f.tenant) as store:
        await pub.withdraw(
            store,
            pub.WithdrawExperience(
                operation_key=uuid4(),
                document_id=body.document_id,
                version_id=body.version_id,
            ),
            f.actor,
        )
    assert not (await _read(f, as_of=before.as_of)).items
    m = (await _read(f)).summary
    assert (
        m["recommendations"].value
        == m["publications"].value
        == m["published_candidates"].value
        == 1
    )
    assert m["sent"].value == m["cited"].value == 1
