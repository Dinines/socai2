"""Alert cohorts use event time. Each join contributes at most one row per alert."""

from datetime import UTC, datetime

from sqlalchemy import text

from .statistics_core import Fact, Metric, seconds

DIMENSIONS = ("risk", "triage", "feedback", "origin", "detector")
METRICS = {
    "false_positive_share": Metric(
        "ratio", "最新人工反馈为误报的告警数 / 最新人工反馈为真阳性、误报或良性的告警数"
    ),
    "risk_known_rate": Metric("ratio", "截至观察时点已有有效风险等级的告警数 / 告警数"),
    "alerts": Metric("sum", "按告警事件时间取窗，按告警 ID 去重计数"),
    "triaged_alerts": Metric("sum", "已有分诊判断的告警数"),
    "triage_rate": Metric("ratio", "已有分诊判断的告警数 / 告警数"),
    "feedback_alerts": Metric("sum", "已有人工反馈的告警数"),
    "feedback_rate": Metric("ratio", "已有人工反馈的告警数 / 告警数"),
    "overturned_alerts": Metric(
        "sum", "最新反馈与反馈前同材料最近模型分诊在真阳性和误报或良性之间反转的告警数"
    ),
    "overturn_rate": Metric(
        "ratio", "改判告警数 / 最新反馈与此前同材料最近模型分诊均有明确方向的告警数"
    ),
    "mttd_seconds": Metric(
        "mean", "平台首份材料的源生成时间减最早核实源活动时间，按有效告警取平均秒数"
    ),
    "mtta_seconds": Metric(
        "mean", "首次明确人工开始办理或反馈时间减源生成时间，按有效告警取平均秒数"
    ),
    "arrival_seconds": Metric(
        "mean", "首次材料接收时间减源生成时间，按有效告警取平均秒数"
    ),
    "triage_seconds": Metric(
        "mean", "首次分诊判断保存时间减该次运行开始时间，按有效告警取平均秒数"
    ),
}

_SQL = """
WITH cohort AS (
 SELECT tenant_id,id,event_time,source_namespace,coalesce(connector_type,source_namespace) AS detector FROM socai2.alerts
 WHERE tenant_id=:tenant AND ingested_at<=:cutoff AND (event_time IS NULL OR event_time<=:cutoff)
 AND (CAST(:start AS timestamptz) IS NULL OR event_time>=:start)
 AND (CAST(:stop AS timestamptz) IS NULL OR event_time<:stop)
 AND (CAST(:source AS text) IS NULL OR source_namespace=:source)
), detection AS (
 SELECT p.alert_id,p.material_id,p.receipt_id,min(p.occurred_at) AS occurred_at
 FROM socai2.platform_detection_sources p JOIN cohort c ON (c.tenant_id,c.id)=(p.tenant_id,p.alert_id)
 JOIN socai2.membership_decisions d ON (d.tenant_id,d.alert_id,d.material_id)=(p.tenant_id,p.alert_id,p.material_id)
 WHERE d.decided_at<=:cutoff
 GROUP BY p.alert_id,p.material_id,p.receipt_id
)
SELECT c.id,c.event_time,c.source_namespace,c.detector,m.id AS material_id,m.received_at,
       d.receipt_id,d.occurred_at,CASE WHEN d.alert_id IS NOT NULL THEN m.raw_json->>'created_at' END generated,
       t.id AS triage_id,t.verdict AS triage,t.first_id,t.first_at,r.started_at,r.id AS run_id,
       h.id AS feedback_id,h.verdict AS feedback,h.assessed_at AS feedback_at,h.input_material_id,
       b.id AS prior_id,b.verdict AS prior,b.assessed_at AS prior_at,
       ack.id AS activity_id,ack.occurred_at AS acknowledged_at,v.level,v.revision
 FROM cohort c
 LEFT JOIN socai2.alert_materials m ON (m.tenant_id,m.alert_id)=(c.tenant_id,c.id)
   AND m.revision=1 AND m.received_at<=:cutoff
 LEFT JOIN detection d ON d.alert_id=c.id AND d.material_id=m.id
 LEFT JOIN LATERAL (
   SELECT id,verdict,first_value(id) OVER w AS first_id,first_value(assessed_at) OVER w AS first_at,
          first_value(source_run_id) OVER w AS first_run
   FROM socai2.alert_assessments WHERE tenant_id=c.tenant_id AND alert_id=c.id
    AND kind='triage' AND assessed_at<=:cutoff
   WINDOW w AS (ORDER BY assessed_at,id)
   ORDER BY assessed_at DESC,id DESC LIMIT 1
 ) t ON true
 LEFT JOIN socai2.runs r ON (r.tenant_id,r.alert_id,r.id)=(c.tenant_id,c.id,t.first_run)
   AND r.kind='alert_basic' AND r.started_at<=:cutoff
 LEFT JOIN LATERAL (
   SELECT id,verdict,assessed_at,input_material_id FROM socai2.alert_assessments
   WHERE tenant_id=c.tenant_id AND alert_id=c.id AND kind='human_feedback' AND assessed_at<=:cutoff
   ORDER BY assessed_at DESC,id DESC LIMIT 1
 ) h ON true
 LEFT JOIN LATERAL (
   SELECT id,verdict,assessed_at FROM socai2.alert_assessments
   WHERE tenant_id=c.tenant_id AND alert_id=c.id AND kind='triage' AND input_material_id=h.input_material_id
     AND assessed_at<h.assessed_at AND source_run_id IS NOT NULL
   ORDER BY assessed_at DESC,id DESC LIMIT 1
 ) b ON true
 LEFT JOIN LATERAL (
   SELECT a.id,a.occurred_at FROM socai2.activity_targets x
   JOIN socai2.activities a ON (a.tenant_id,a.id)=(x.tenant_id,x.activity_id)
   WHERE x.tenant_id=c.tenant_id AND x.alert_id=c.id AND x.result_state='succeeded'
     AND a.occurred_at<=:cutoff AND a.actor->>'type'='user'
     AND (a.action='alert_feedback_recorded' OR (a.action='alerts_management_updated'
       AND x.after_value->>'handling_status'='in_progress'
       AND x.before_value->>'handling_status'<>'in_progress'))
   ORDER BY a.occurred_at,a.id LIMIT 1
 ) ack ON true
 LEFT JOIN LATERAL (
   SELECT level,revision,valid_until,assessed_at FROM socai2.risk_versions
   WHERE tenant_id=c.tenant_id AND kind='alert' AND subject_id=c.id AND assessed_at<=:cutoff
   ORDER BY revision DESC LIMIT 1
 ) v ON v.valid_until>:cutoff AND NOT EXISTS (
   SELECT FROM socai2.risk_work w WHERE w.tenant_id=c.tenant_id AND w.subject_id=c.id
    AND w.kind='alert' AND w.action='grade' AND w.created_at<=:cutoff
    AND (((w.finished_at IS NULL OR w.finished_at>:cutoff) AND w.source NOT LIKE 'expiry:%')
      OR (w.error IS NOT NULL AND w.finished_at BETWEEN v.assessed_at AND :cutoff)))
"""


def _generated(raw, cutoff):
    if raw:
        try:
            value = datetime.fromisoformat(raw)
        except ValueError:
            return None
        if value.tzinfo and value <= cutoff:
            return value.astimezone(UTC)
    return None


def _fact(row, cutoff):
    generated = _generated(row.generated, cutoff)
    triaged = int(row.triage_id is not None)
    feedback = int(row.feedback_id is not None)
    values = {
        "alerts": 1,
        "risk_known_rate": int(row.level is not None),
        "triaged_alerts": triaged,
        "triage_rate": triaged,
        "feedback_alerts": feedback,
        "feedback_rate": feedback,
        "mttd_seconds": seconds(row.occurred_at, generated),
        "mtta_seconds": seconds(generated, row.acknowledged_at),
        "arrival_seconds": seconds(generated, row.received_at),
    }
    if triaged:
        values["triage_seconds"] = seconds(row.started_at, row.first_at)
    directions = {"true_positive": True, "false_positive": False, "benign": False}
    if row.feedback in directions:
        values["false_positive_share"] = int(row.feedback == "false_positive")
    if row.feedback in directions and row.prior in directions:
        reversal = int(directions[row.feedback] != directions[row.prior])
        values.update(overturned_alerts=reversal, overturn_rate=reversal)
    refs = {
        "alert_id": row.id,
        "first_material_id": row.material_id,
        "receipt_id": row.receipt_id,
        "first_triage_id": row.first_id,
        "first_run_id": row.run_id,
        "triage_id": row.triage_id,
        "feedback_id": row.feedback_id,
        "feedback_material_id": row.input_material_id,
        "prior_triage_id": row.prior_id,
        "activity_id": row.activity_id,
        "risk_revision": row.revision,
    }
    return Fact(
        "alert",
        str(row.id),
        row.event_time,
        row.source_namespace,
        values,
        {
            "origin": "platform_detection" if row.receipt_id is not None else "other",
            "detector": row.detector,
            "risk": row.level,
            "triage": row.triage,
            "feedback": row.feedback,
        },
        {k: str(v) for k, v in refs.items() if v is not None},
        {
            "occurred_at": row.occurred_at,
            "generated_at": generated,
            "received_at": row.received_at,
            "acknowledged_at": row.acknowledged_at,
            "triage_started_at": row.started_at,
            "first_triage_at": row.first_at,
            "prior_triage_at": row.prior_at,
            "feedback_at": row.feedback_at,
        },
    )


async def load(store, query, as_of) -> list[Fact]:
    rows = await store.db.execute(
        text(_SQL),
        {
            "tenant": store.tenant_id,
            "cutoff": as_of,
            "start": query.time_from,
            "stop": query.time_to,
            "source": query.source_namespace,
        },
    )
    return [_fact(row, as_of) for row in rows]
