"""Knowledge ledger events and verifiable experience recommendations."""

from sqlalchemy import text

from .experience_publication import _version_id
from .experience_recommendations import recommendations
from .knowledge_lifecycle import EXPERIENCE
from .statistics_core import Fact, Metric

DIMENSIONS = ("stage", "subject", "channel", "purpose", "status", "reason")
METRICS = {
    "queries": Metric(
        "sum",
        "按检索台账创建或主动准备查询观察时间逐次计，缺观察时间取首次保存时间，排除计划和复用",
    ),
    "hits": Metric("sum", "检索返回可用候选的次数"),
    "empty": Metric("sum", "明确查空的次数，不含过滤、失败或未知"),
    "failed": Metric("sum", "检索台账明确失败的次数"),
    "hit_rate": Metric(
        "ratio", "命中次数 / 结果明确的已完成检索次数，过滤完计未命中，失败与未知除外"
    ),
    "sent": Metric("sum", "确认送入模型的请求与文档版本组合数，按首次送入时间"),
    "cited": Metric("sum", "明确引用的请求与文档版本组合数，按首次引用时间"),
    "citation_rate": Metric(
        "ratio", "截至观察时间已有引用的送入组合数 / 窗内确认送入的请求与文档版本组合数"
    ),
    "adopted": Metric("sum", "按首次人工采纳时间，按操作和文档版本去重"),
    "recommendations": Metric(
        "sum",
        "当前仍可核的独立候选，按全部依据中最后判断时间，普通至少两次独立支持或重要反转一次，非历史全量",
    ),
    "publications": Metric("sum", "人工发布的经验版本数，按创建时间，含后续撤回"),
    "published_candidates": Metric("distinct", "窗口内已人工发布的不同经验候选数"),
}

_LEDGER = """
WITH q AS (
 SELECT k.id AS query_id,k.run_id,k.step_id,k.subject_id,k.subject_kind,k.channel,k.purpose,
        k.analysis_id,k.created_at AS queried_at,
        CASE WHEN k.updated_at<=:cutoff THEN k.status END AS outcome,
        CASE WHEN k.updated_at<=:cutoff THEN k.plan @? '$.candidates[*] ? (@.alias != null)' END AS selected,
        coalesce(a.source_namespace,i.source_namespace,c.source_namespace) AS source,
        s.stage_code
 FROM socai2.knowledge_queries k
 LEFT JOIN socai2.run_steps s ON (s.tenant_id,s.run_id,s.id)=(k.tenant_id,k.run_id,k.step_id)
 LEFT JOIN socai2.alerts a ON k.subject_kind='alert' AND (a.tenant_id,a.id)=(k.tenant_id,k.subject_id)
 LEFT JOIN socai2.incidents i ON k.subject_kind='incident' AND (i.tenant_id,i.id)=(k.tenant_id,k.subject_id)
 LEFT JOIN socai2.cases c ON k.subject_kind='case' AND (c.tenant_id,c.id)=(k.tenant_id,k.subject_id)
 WHERE k.tenant_id=:tenant AND k.created_at<=:cutoff
)
SELECT q.*,u.id AS use_id,u.action,u.request_id,u.operation_id,u.original_id,u.created_at AS used_at,
       i.id AS item_id,i.document_id,i.revision,i.snapshot->>'stage' AS use_stage
FROM q
LEFT JOIN socai2.context_items i ON i.tenant_id=:tenant AND i.query_id=q.query_id
LEFT JOIN socai2.knowledge_uses u ON u.tenant_id=i.tenant_id AND u.item_id=i.id
 AND u.created_at<=:cutoff AND u.action IN ('sent','cited','adopted','unknown')
WHERE CAST(:source AS text) IS NULL OR q.source=:source
ORDER BY u.created_at,u.id
"""


def _refs(row, *names):
    return {k: str(row[k]) for k in names if row[k] is not None}


def _query_values(row):
    status = row.outcome
    if row.channel in {"none", "reuse"} or status in {
        "planned",
        "skipped",
        "no_need",
        "disabled",
        "deferred",
    }:
        return {}
    if status not in {
        "matched",
        "data",
        "partial",
        "empty",
        "filtered",
        "excluded",
        "failed",
    }:
        return {
            "queries": 1 if status else None,
            "hits": None,
            "empty": None,
            "failed": None,
            "hit_rate": None,
        }
    if status == "failed":
        return {"queries": 1, "failed": 1}
    hit = int(status in {"matched", "data"} or (status == "partial" and row.selected))
    return {
        "queries": 1,
        "hits": hit,
        "empty": int(status == "empty"),
        "failed": 0,
        "hit_rate": hit,
    }


async def _ledger(store, params):
    rows = await store.db.execute(text(_LEDGER), params)
    facts, queries, uses = [], set(), {}
    for row in rows.mappings():
        dims = {
            "subject": row.subject_kind,
            "channel": row.channel,
            "purpose": row.purpose,
            "stage": row.stage_code,
            "status": row.outcome,
        }
        refs = _refs(row, "query_id", "run_id", "step_id", "subject_id", "analysis_id")
        if row.query_id not in queries:
            queries.add(row.query_id)
            if values := _query_values(row):
                facts.append(
                    Fact(
                        "knowledge_query",
                        str(row.query_id),
                        row.queried_at,
                        row.source,
                        values,
                        dims,
                        refs,
                    )
                )
        if not row.use_id:
            continue
        pair = (row.request_id or row.operation_id, row.document_id, row.revision)
        if row.document_id is None or not row.revision:
            pair += (row.item_id,)
        uses.setdefault((row.action, pair), (row, dims.copy(), refs.copy()))
    for (action, pair), (row, dims, refs) in uses.items():
        refs.update(
            _refs(
                row,
                "use_id",
                "item_id",
                "document_id",
                "revision",
                "request_id",
                "operation_id",
                "original_id",
            )
        )
        dims.update(stage=row.use_stage or row.stage_code, status=action)
        valid = row.document_id is not None and bool(row.revision)
        if action == "unknown":
            if ("sent", pair) in uses:
                continue
            values = {"sent": None}
        else:
            values = {action: 1 if valid else None}
        if action == "sent":
            citation = uses.get(("cited", pair))
            values["citation_rate"] = int(bool(citation)) if valid else None
            if citation:
                refs["citation_id"] = str(citation[0].use_id)
        facts.append(
            Fact(
                "knowledge_use",
                str(row.use_id),
                row.used_at,
                row.source,
                values,
                dims,
                refs,
            )
        )
    return facts


_GUIDANCE = """
SELECT DISTINCT ON (p.case_id,g->>'id')
 p.case_id,p.scope_version,p.plan_version,p.created_at,c.source_namespace AS source,
 g->>'id' AS query_id,g->>'purpose' AS purpose,g->>'channel' AS channel,
 g->>'status' AS outcome,coalesce(CAST(g->>'observed_at' AS timestamptz),p.created_at) AS queried_at
FROM socai2.case_investigation_plans p
JOIN socai2.cases c ON (c.tenant_id,c.id)=(p.tenant_id,p.case_id)
CROSS JOIN LATERAL (SELECT p.evidence->'guidance_query' AS g) receipt
WHERE p.tenant_id=:tenant AND p.created_at<=:cutoff AND g->>'id' IS NOT NULL
 AND (CAST(:source AS text) IS NULL OR c.source_namespace=:source)
ORDER BY p.case_id,g->>'id',p.created_at,p.plan_version
"""


async def load(store, query, as_of) -> list[Fact]:
    params = {
        "tenant": store.tenant_id,
        "cutoff": as_of,
        "source": query.source_namespace,
    }
    facts = await _ledger(store, params)
    for row in (await store.db.execute(text(_GUIDANCE), params)).mappings():
        if row.queried_at > as_of or not (values := _query_values(row)):
            continue
        facts.append(
            Fact(
                "knowledge_query",
                row.query_id,
                row.queried_at,
                row.source,
                values,
                {
                    "subject": "case",
                    "channel": row.channel,
                    "purpose": row.purpose,
                    "stage": "proactive_preparation",
                    "status": row.outcome,
                },
                _refs(row, "query_id", "case_id", "scope_version", "plan_version"),
                {"saved_at": row.created_at},
            )
        )
    docs = await store.db.execute(
        text("""
        SELECT id,created_at,source_url,tags FROM public.aisoc_kb_documents
        WHERE tenant_id=:tenant AND created_at<=:cutoff AND source_url LIKE :prefix
    """),
        dict(params, prefix=EXPERIENCE + "%"),
    )
    for doc in docs.mappings():
        version = _version_id(doc)
        candidate = doc.source_url.removeprefix(EXPERIENCE).split(":version:")[0]
        facts.append(
            Fact(
                "experience_publication",
                str(doc.id),
                doc.created_at,
                None,
                {"publications": 1, "published_candidates": candidate},
                {},
                {
                    "document_id": str(doc.id),
                    "version_id": str(version),
                    "recommendation_id": candidate,
                },
            )
        )
    facts.extend(await recommendation_facts(store, as_of))
    return facts


async def recommendation_facts(store, as_of) -> list[Fact]:
    """The human review and knowledge reports share the same independent candidates."""
    params = {"tenant": store.tenant_id, "cutoff": as_of}
    facts = []
    candidates = (await recommendations(store)).items
    if not candidates:
        return facts
    sources = [s for item in candidates for s in item.sources + item.counterexamples]
    evidence = await store.db.execute(
        text("""
        SELECT 'alert',j.id,j.assessed_at,a.source_namespace
        FROM socai2.alert_assessments j JOIN socai2.alerts a
          ON (a.tenant_id,a.id)=(j.tenant_id,j.alert_id)
        WHERE j.tenant_id=:tenant AND j.id=ANY(CAST(:alerts AS uuid[])) AND j.assessed_at<=:cutoff
        UNION ALL
        SELECT 'case',j.id,j.formed_at,c.source_namespace
        FROM socai2.case_assessments j JOIN socai2.cases c
          ON (c.tenant_id,c.id)=(j.tenant_id,j.case_id)
        WHERE j.tenant_id=:tenant AND j.id=ANY(CAST(:cases AS uuid[])) AND j.formed_at<=:cutoff
    """),
        dict(
            params,
            alerts=[s.assessment_id for s in sources if s.subject_type == "alert"],
            cases=[s.assessment_id for s in sources if s.subject_type == "case"],
        ),
    )
    by_id = {(kind, key): (at, source) for kind, key, at, source in evidence}
    for item in candidates:
        sources = item.sources + item.counterexamples
        keys = [(s.subject_type, s.assessment_id) for s in sources]
        if not all(key in by_id for key in keys):
            continue
        latest = max(by_id[key][0] for key in keys)
        origins = {by_id[key][1] for key in keys}
        origin = origins.pop() if len(origins) == 1 else None
        refs = {"recommendation_id": str(item.id), "version": item.version}
        refs.update(
            {f"assessment_{i}": str(s.assessment_id) for i, s in enumerate(sources)}
        )
        facts.append(
            Fact(
                "experience_recommendation",
                str(item.id),
                latest,
                origin,
                {"recommendations": 1},
                {"reason": item.reason, "status": item.review_status},
                refs,
            )
        )
    return facts
