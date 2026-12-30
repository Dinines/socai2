"""One fact per persisted model call with a request and dispatch evidence."""

from math import isfinite

from sqlalchemy import text

from .statistics_core import Fact, Metric, seconds

DIMENSIONS = (
    "scene",
    "stage",
    "model",
    "provider",
    "state",
    "currency",
    "price_version",
)
METRICS = {
    "model_calls": Metric(
        "sum", "按步骤开始、联合研判派发或规划保存时间计已发请求，派发不明记未知"
    ),
    "tasks": Metric("distinct", "有已发模型请求的不同分析任务数"),
    "attempts": Metric("distinct", "有已发模型请求的不同任务尝试数"),
    "failed_calls": Metric("sum", "已发请求中模型步骤失败数，含输出校验失败"),
    "failure_rate": Metric(
        "ratio", "模型步骤失败数 / 已发且步骤明确完成或失败的请求数"
    ),
    "unknown_calls": Metric("sum", "已发请求中步骤结果未知数，含结果未知的超时"),
    "timeout_calls": Metric("sum", "已发请求中明确记录超时的次数"),
    "latency_seconds": Metric(
        "mean", "模型步骤开始至结束的本地平均秒数，排除只记录任务时间的步骤"
    ),
    "input_tokens": Metric("sum", "用量已完整报告的请求输入令牌之和"),
    "output_tokens": Metric("sum", "用量已完整报告的请求输出令牌之和"),
    "total_tokens": Metric("sum", "用量已完整报告的请求总令牌之和"),
    "unknown_token_calls": Metric("sum", "已发请求中缺少完整一致令牌计量的次数"),
    "cost": Metric(
        "sum", "仅按 currency 指定单个非空 group 后合计有价格版本的已定价费用"
    ),
    "unpriced_calls": Metric("sum", "已发请求中未记录有效费用、币种或价格版本的次数"),
}

# The request alone is a pre-I/O intent. A local failure may also persist a
# response artifact, with an explicit false or null dispatch marker.
_SQL = """
SELECT s.id AS step_id,r.id AS run_id,t.id AS attempt_id,t.task_id,
 r.alert_id,r.incident_id,r.case_id,coalesce(t.kind,r.kind) AS scene,
 coalesce(c.source_namespace,i.source_namespace,a.source_namespace) AS source,
 s.started_at,s.ended_at,s.stage_code,s.state,s.usage,
 coalesce(CASE WHEN s.stage_code='object_review' THEN p.content_json->>'error' END,
          s.error->>'code') AS code,
 coalesce(s.provider,q.content_json->>'provider') AS provider,
 coalesce(p.content_json#>>'{payload,raw,model}',p.content_json#>>'{raw,model}',
          q.content_json#>>'{payload,body,model}',q.content_json#>>'{body,model}',
          q.content_json#>>'{wire,model}',q.content_json->>'model') AS model,
 q.id AS request_id,p.id AS response_id,p.content_json->>'execution' AS execution,
 coalesce(s.error->'request_dispatched',p.content_json->'request_dispatched',
          CASE WHEN s.stage_code='object_review' THEN
                 CASE WHEN p.content_json->>'execution'='returned' THEN 'true'::jsonb END
               WHEN p.id IS NOT NULL THEN 'true'::jsonb END) AS dispatched
FROM socai2.run_steps s
JOIN socai2.runs r ON (r.tenant_id,r.id)=(s.tenant_id,s.run_id)
JOIN socai2.artifacts q ON (q.tenant_id,q.run_id,q.step_id,q.id)=(s.tenant_id,s.run_id,s.id,s.input_artifact_id)
 AND q.kind='model_request' AND q.captured_at<=:cutoff
LEFT JOIN socai2.artifacts p ON (p.tenant_id,p.run_id,p.step_id,p.id)=(s.tenant_id,s.run_id,s.id,s.output_artifact_id)
 AND p.kind='model_response' AND p.captured_at<=:cutoff
LEFT JOIN socai2.analysis_attempts t ON (t.tenant_id,t.run_id)=(r.tenant_id,r.id) AND t.started_at<=:cutoff
LEFT JOIN socai2.cases c ON (c.tenant_id,c.id)=(r.tenant_id,r.case_id)
LEFT JOIN socai2.incidents i ON (i.tenant_id,i.id)=(r.tenant_id,r.incident_id)
LEFT JOIN socai2.alerts a ON (a.tenant_id,a.id)=(r.tenant_id,r.alert_id)
WHERE s.tenant_id=:tenant AND s.kind='model' AND s.reused_artifact_id IS NULL
 AND s.state NOT IN ('planned','running','skipped')
 AND (s.ended_at IS NULL OR s.ended_at<=:cutoff)
 AND (s.started_at IS NULL OR s.started_at<=:cutoff)
 AND (p.id IS NOT NULL OR s.ended_at<=:cutoff
      OR CAST(s.error->>'occurred_at' AS timestamptz)<=:cutoff)
 AND (CAST(:source AS text) IS NULL OR coalesce(c.source_namespace,i.source_namespace,a.source_namespace)=:source)
"""


def _cost(usage):
    if not (
        usage.get("cost_state") == "priced"
        and usage.get("currency")
        and usage.get("price_version")
    ):
        return None
    try:
        amount = float(usage.get("cost"))
    except (ValueError, TypeError, OverflowError):
        return None
    return amount if isfinite(amount) and amount >= 0 else None


def _values(row, state, query):
    if row.dispatched is not True:
        return {"model_calls": None}
    usage = row.usage or {}
    cost = _cost(usage)
    tokens = {
        key: usage.get(key) for key in ("input_tokens", "output_tokens", "total_tokens")
    }
    reported = (
        usage.get("usage_state") == "reported"
        and all(type(v) is int and v >= 0 for v in tokens.values())
        and tokens["input_tokens"] + tokens["output_tokens"] == tokens["total_tokens"]
    )
    return {
        "model_calls": 1,
        "tasks": str(row.task_id) if row.task_id else None,
        "attempts": str(row.attempt_id) if row.attempt_id else None,
        "failed_calls": int(state == "failed"),
        "failure_rate": int(state == "failed")
        if state in {"completed", "failed"}
        else None,
        "unknown_calls": int(state not in {"completed", "failed"}),
        "timeout_calls": int(state == "timeout" or row.code == "call_timeout"),
        "latency_seconds": None
        if row.stage_code == "object_review"
        else seconds(row.started_at, row.ended_at),
        **(tokens if reported else dict.fromkeys(tokens)),
        "unknown_token_calls": int(not reported),
        "cost": cost
        if query.dimension == "currency" and query.group == usage.get("currency")
        else None,
        "unpriced_calls": int(cost is None),
    }


# Joint assessments and plan generation do not create run_steps. A joint
# dispatch marker is written before I/O. Only expose a receipt once finalized.
_STANDALONE = """
WITH calls AS (
 SELECT 'joint_review' AS scene, j.run_id::text AS step_id,
 j.anchor_id AS incident_id,j.run_id AS joint_run_id,j.request_id,
 NULL::uuid AS case_id,NULL::integer AS plan_version,NULL::integer AS scope_version,
 i.source_namespace AS source,j.dispatched_at AS at,j.request,
 CASE WHEN j.finished_at<=:cutoff THEN j.receipt END AS receipt,
 CASE WHEN j.finished_at<=:cutoff THEN j.status END AS result
 FROM socai2.joint_runs j
 JOIN socai2.incidents i ON (i.tenant_id,i.id)=(j.tenant_id,j.anchor_id)
 WHERE j.tenant_id=:tenant AND j.dispatched_at<=:cutoff AND j.request_id IS NOT NULL
 UNION ALL
 SELECT 'investigation_plan',p.case_id::text || '/' || p.plan_version,
 NULL,NULL,NULL,p.case_id,p.plan_version,p.scope_version,c.source_namespace,p.created_at,
 p.receipt->'request',p.receipt,p.plan->>'model_status'
 FROM socai2.case_investigation_plans p
 JOIN socai2.cases c ON (c.tenant_id,c.id)=(p.tenant_id,p.case_id)
 WHERE p.tenant_id=:tenant AND p.created_at<=:cutoff
)
SELECT scene,scene AS stage_code,step_id,incident_id,joint_run_id,request_id,
 case_id,plan_version,scope_version,source,at,
 NULL::uuid AS task_id,NULL::uuid AS attempt_id,
 NULL::timestamptz AS started_at,NULL::timestamptz AS ended_at,
 request#>>'{wire,model}' AS model,request->>'provider' AS provider,
 receipt->>'execution' AS execution,receipt->>'error' AS code,
 CASE WHEN jsonb_typeof(receipt->'usage')='object' THEN receipt->'usage' END AS usage,
 CASE WHEN receipt->'request_dispatched'='false'::jsonb THEN false
      WHEN receipt->>'execution'='returned' OR receipt->'request_dispatched'='true'::jsonb THEN true END AS dispatched,
 CASE WHEN receipt->>'execution'='failed' THEN 'failed'
      WHEN receipt->>'execution'='returned' THEN
        CASE WHEN receipt->>'error' IS NOT NULL OR result IN ('failed','fallback') THEN 'failed'
             WHEN result IN ('generated','succeeded') THEN 'completed' ELSE 'unknown' END
      ELSE 'unknown' END AS state
FROM calls
WHERE jsonb_typeof(request->'wire')='object'
 AND result IS DISTINCT FROM 'not_sent'
 AND (CAST(:source AS text) IS NULL OR source=:source)
"""


async def load(store, query, as_of) -> list[Fact]:
    params = {
        "tenant": store.tenant_id,
        "cutoff": as_of,
        "source": query.source_namespace,
    }
    facts = []
    for sql in (_SQL, _STANDALONE):
        rows = await store.db.execute(text(sql), params)
        facts.extend(_facts(rows, query, standalone=sql == _STANDALONE))
    return facts


def _facts(rows, query, *, standalone):
    for row in rows:
        if row.dispatched is False or row.execution == "not_sent":
            continue
        state = "unknown" if row.execution == "unknown" else row.state
        dims = {
            "scene": row.scene,
            "stage": row.stage_code,
            "model": row.model,
            "provider": row.provider,
            "state": state if row.dispatched else "dispatch_unknown",
            "currency": (row.usage or {}).get("currency"),
            "price_version": (row.usage or {}).get("price_version"),
        }
        refs = {
            k: str(v)
            for k, v in row._mapping.items()
            if k.endswith(("_id", "_version")) and v is not None
        }
        if standalone:
            refs.pop("step_id")
        yield Fact(
            "model",
            f"{row.scene}/{row.step_id}" if standalone else str(row.step_id),
            row.at if standalone else row.started_at,
            row.source,
            _values(row, state, query),
            dims,
            refs,
            {("dispatched_at" if row.joint_run_id else "saved_at"): row.at}
            if standalone
            else {"started_at": row.started_at, "ended_at": row.ended_at},
        )
