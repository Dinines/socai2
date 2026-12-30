"""One tenant-local document, one question and three independent retrieval paths."""

from uuid import uuid4

import test_case_purpose_knowledge as kb
import test_socai2_knowledge_lifecycle_pg as lifecycle
from app.socai2 import knowledge_channels, knowledge_source
from app.socai2.baseline_store import digest
from sqlalchemy import text

manual_case, pytestmark = lifecycle.manual_case, lifecycle.pytestmark


async def test_one_document_three_channels(manual_case, monkeypatch):
    flow, _, _ = manual_case
    tenant, ident, vectors = flow.tenant, uuid4(), lifecycle.Index([])
    weights = {"vector": 1.0, "keyword": 1.0, "exact_ioc": 1.0}
    profile = kb.profile()
    profile = type(profile).model_validate(
        {**profile.model_dump(), "hybrid": {"weights": weights}}
    )
    fingerprint = digest(profile.model_dump(mode="json"))
    monkeypatch.setattr(knowledge_source, "load", lambda: (profile, fingerprint))
    tag = knowledge_channels.ioc_tag("domain", "dns", f"{ident.hex}.invalid")
    doc = kb.document()
    doc["content"] += " correlation"
    async with flow.service.transaction(tenant) as store:
        await store.db.execute(
            text("""
            INSERT INTO public.aisoc_kb_documents
              (id, tenant_id, title, content, doc_kind, tags, chunk_index, chunk_total, created_at, updated_at)
            VALUES (:id,:tenant,:title,:content,:doc_kind,:tags,0,1,clock_timestamp(),clock_timestamp())
        """),
            {**doc, "tenant": tenant, "id": ident, "tags": [*doc["tags"], tag]},
        )
        await knowledge_source.index(store.db, tenant, [ident], vectors=vectors)

    key = kb.keys(kb.profile())[0]
    key.update(profile_sha256=fingerprint, keyword_terms=["correlation"], ioc_tags=[tag])
    rows, _, metadata = await knowledge_source.query(
        flow.read, tenant, {"parameters": {"selectors": [key]}}, vectors=vectors
    )
    (row,) = rows
    assert row["record_id"] == str(ident)
    assert set(row["retrieval_channels"]) == set(weights)
    channels = metadata["queries"][0]["channels"]
    assert all(channels[name]["state"] == "completed" for name in weights)
