"""Attach verifiable versions and authored guidance scope to PostgreSQL title matches."""
import hashlib
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic import Field, ValidationError

from .baseline_optional_sources import SourceUnavailable
from .knowledge_applicability import check, material_facets
from .knowledge_config import (
    Applicability,
    Config,
    business_question_scopes,
    content_hash,
)

METHOD = "postgresql_english_full_text"


class FulltextRules(Config):
    document_kinds: list[str] = Field(min_length=1)
    guidance_tag: str = Field(min_length=1)
    label: str = Field(min_length=1)
    use: str = Field(min_length=1)
    applicability: Applicability


@lru_cache(maxsize=1)
def rules():
    try:
        raw = Path(__file__).with_name("knowledge-fulltext-v1.json").read_bytes()
        return FulltextRules.model_validate_json(raw), hashlib.sha256(raw).hexdigest()
    except (OSError, ValidationError):
        raise SourceUnavailable("knowledge_fulltext_rules_missing_or_invalid") from None


async def qualify(store, tenant, case_id, run_id, context, rows, selectors):
    from . import knowledge_lifecycle as lifecycle

    policy, fingerprint = rules()
    current = await lifecycle.documents(store.db,tenant,[UUID(str(row["record_id"])) for row in rows])
    by_key = {(key["object_key"], key["namespace"]): key for key in selectors}
    questions = business_question_scopes(context.questions)
    matched_keys = {}
    for row in rows:
        key_id = row["object_key"], row["namespace"]
        key = by_key[key_id]  # The SQL returns the exact selector it joined.
        doc = row["record"]
        row.update(content_sha256=content_hash({**doc, "tenant_id": str(tenant)}),
                   query_alert_ids=key["alert_ids"], query_source_paths=key["source_paths"])
        original = current.get(str(row["record_id"]))
        if issue := lifecycle.unavailable(original,tenant,context.captured_at):
            row["input_exclusion"] = issue
            continue
        if (str(original["id"])!=str(doc["id"]) or content_hash(original)!=row["content_sha256"]
                or doc["doc_kind"] not in policy.document_kinds):
            row["input_exclusion"] = "knowledge_document_mismatch"
            continue
        row["binding"] = lifecycle.binding(original,fingerprint,"investigation_guidance",context.captured_at)
        if policy.guidance_tag not in (doc["tags"] or []):
            row["input_exclusion"] = "knowledge_fulltext_guidance_not_declared"
            continue
        if key_id not in matched_keys:
            # A title selector belongs to one frozen C1 alert, even when titles repeat.
            aid, = key["alert_ids"]
            alert = context.alerts[aid]
            material = await store.read_material(case_id, run_id, UUID(alert.material["id"])) if alert.material else {}
            matched_keys[key_id] = {**key, "purpose": "investigation_guidance",
                "facets": material_facets(material, policy),
                "question_scopes": [{"question_id": qid, "alert_ids": [aid]}
                                    for qid, members in questions.items() if aid in members]}
        conditions = check(matched_keys[key_id], doc, policy)
        row.update(purpose="investigation_guidance", purpose_label=policy.label, use=policy.use,
                   applicability=conditions)
        if conditions["state"] == "excluded":
            row["input_exclusion"] = conditions["reason"]
