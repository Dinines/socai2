"""One fact per alert, with incident measures on its first in-scope member."""

from sqlalchemy import text

from .statistics_core import Fact, Metric, seconds

DIMENSIONS = ("diagnosis", "escalation")
METRICS = {
    "alert_count": Metric("sum", "按告警发生时间取窗，按告警 ID 去重计数"),
    "grouped_alert_count": Metric("sum", "截至观察时点已归入事件的告警数"),
    "ungrouped_alert_count": Metric("sum", "截至观察时点尚未归入事件的告警数"),
    "incident_count": Metric("distinct", "已归并告警所对应的不同事件数"),
    "compression_rate": Metric(
        "compression", "（已归并告警数−不同事件数）/已归并告警数"
    ),
    "diagnosis_seconds": Metric(
        "mean",
        "首次完成诊断生成时间减该次运行开始时间，按有效事件取平均秒数，归入窗内首警",
    ),
    "escalated_incident_count": Metric(
        "sum", "已有整事件关联案件记录的不同事件数，归入窗内首警"
    ),
    "escalation_rate": Metric(
        "ratio", "整事件入案的事件数 / 不同事件数，均归入窗内首警"
    ),
}

# Match membership_history.py. A legacy link may only survive in the review
# that replaced it. Prefer the versioned interval when both describe one link.
_SQL = """
WITH members AS (
 SELECT a.tenant_id,a.id,a.event_time,a.source_namespace,l.incident_id,l.membership_id,l.linked_at
 FROM socai2.alerts a
 LEFT JOIN LATERAL (
   SELECT * FROM (
     SELECT membership_id,incident_id,linked_at,1 AS priority
     FROM socai2.membership_history WHERE tenant_id=a.tenant_id AND alert_id=a.id
       AND linked_at<=:cutoff AND (unlinked_at IS NULL OR unlinked_at>:cutoff)
     UNION ALL
     SELECT id,incident_id,linked_at,0 FROM socai2.incident_alerts
     WHERE tenant_id=a.tenant_id AND alert_id=a.id AND linked_at<=:cutoff
     UNION ALL
     SELECT (previous_link->>'id')::uuid,source_incident_id,(previous_link->>'linked_at')::timestamptz,0
     FROM socai2.membership_reviews WHERE tenant_id=a.tenant_id AND alert_id=a.id
       AND decided_at>:cutoff AND (previous_link->>'linked_at')::timestamptz<=:cutoff
   ) intervals ORDER BY priority DESC,linked_at DESC,membership_id DESC LIMIT 1
 ) l ON true
 WHERE a.tenant_id=:tenant AND a.ingested_at<=:cutoff AND (a.event_time IS NULL OR a.event_time<=:cutoff)
 AND (CAST(:start AS timestamptz) IS NULL OR a.event_time>=:start)
 AND (CAST(:stop AS timestamptz) IS NULL OR a.event_time<:stop)
 AND (CAST(:source AS text) IS NULL OR a.source_namespace=:source)
), incidents AS (
 SELECT DISTINCT tenant_id,incident_id FROM members WHERE incident_id IS NOT NULL
), outcomes AS (
 SELECT i.incident_id,d.id AS diagnosis_id,d.business_verdict,d.generated_at,
        r.id AS run_id,r.started_at,c.id AS case_link_id,c.case_id,c.linked_at AS escalated_at
 FROM incidents i
 LEFT JOIN LATERAL (
   SELECT id,business_verdict,generated_at,source_run_id FROM socai2.incident_diagnoses
   WHERE tenant_id=i.tenant_id AND incident_id=i.incident_id AND state='completed'
     AND generated_at<=:cutoff ORDER BY generated_at,revision,id LIMIT 1
 ) d ON true
 LEFT JOIN socai2.runs r ON (r.tenant_id,r.incident_id,r.id)=(i.tenant_id,i.incident_id,d.source_run_id)
   AND r.kind='incident_diagnosis' AND r.started_at<=:cutoff
 LEFT JOIN LATERAL (
   SELECT id,case_id,linked_at FROM socai2.case_incidents
   WHERE tenant_id=i.tenant_id AND incident_id=i.incident_id AND linked_at<=:cutoff
   ORDER BY linked_at,id LIMIT 1
 ) c ON true
)
SELECT m.*,o.diagnosis_id,o.business_verdict,o.generated_at,o.run_id,o.started_at,
       o.case_link_id,o.case_id,o.escalated_at
FROM members m LEFT JOIN outcomes o ON m.incident_id=o.incident_id
ORDER BY m.event_time NULLS LAST,m.id
"""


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
    facts = []
    seen = set()
    for row in rows:
        # Source groups can split an incident. Select its representative after filtering.
        if (
            query.dimension == "source"
            and query.group is not None
            and (row.source_namespace or "") != query.group
        ):
            continue
        grouped = row.incident_id is not None
        values = {
            "alert_count": 1,
            "grouped_alert_count": int(grouped),
            "ungrouped_alert_count": int(not grouped),
        }
        refs = {"alert_id": row.id}
        times = {"linked_at": row.linked_at}
        escalation = None
        if grouped:
            iid = str(row.incident_id)
            values.update(incident_count=iid, compression_rate=iid)
            escalated = int(row.case_link_id is not None)
            escalation = "escalated" if escalated else "not_escalated"
            refs.update(
                incident_id=iid,
                membership_id=row.membership_id,
                diagnosis_id=row.diagnosis_id,
                run_id=row.run_id,
                case_link_id=row.case_link_id,
                case_id=row.case_id,
            )
            times.update(
                diagnosis_started_at=row.started_at,
                generated_at=row.generated_at,
                escalated_at=row.escalated_at,
            )
            if iid not in seen:
                seen.add(iid)
                values.update(
                    escalated_incident_count=escalated,
                    escalation_rate=escalated,
                    diagnosis_seconds=seconds(row.started_at, row.generated_at),
                )
        facts.append(
            Fact(
                "alert",
                str(row.id),
                row.event_time,
                row.source_namespace,
                values,
                {"diagnosis": row.business_verdict, "escalation": escalation},
                {k: str(v) for k, v in refs.items() if v is not None},
                times,
            )
        )
    return facts
