"""Manual operations, saved decisions and delegated tasks at their observed revision."""

from sqlalchemy import text

from . import statistics_knowledge
from .statistics_core import Fact, Metric, seconds

DIMENSIONS = ("action", "actor", "subject", "status", "assignee", "verdict", "reason")
METRICS = {
    "operations": Metric("distinct", "按活动发生时间，用户操作按 operation_id 去重"),
    "intervened_objects": Metric("distinct", "成功操作的目标按类型与目标 ID 去重"),
    "feedback": Metric("sum", "逐条告警反馈及已接受的人工案件判断，按反馈或采用时间"),
    "overturns": Metric(
        "sum",
        "与保存的同材料告警前判或同范围案件前判相比，恶意与良性或误报方向相反的反馈数",
    ),
    "overturn_rate": Metric("ratio", "实际改判数 / 有明确可比前后方向的反馈数"),
    "recommendations": statistics_knowledge.METRICS["recommendations"],
    "delegations": Metric("sum", "按首次指定执行人时间，每个曾委托的人工任务计一次"),
    "completed": Metric("sum", "截至观察时间最新修订为完成的委托数"),
    "cancelled": Metric("sum", "截至观察时间最新修订为取消的委托数"),
    "reassignments": Metric("sum", "按修订时间，相邻修订从一名执行人改为另一人的次数"),
    "outstanding": Metric("sum", "未完成且未取消的委托数"),
    "overdue": Metric("sum", "未交且有期限的委托中，截止观察时已到期的数量"),
    "completion_rate": Metric("ratio", "完成委托数 / 未取消的委托数"),
    "completion_seconds": Metric(
        "mean", "已完成委托从首次指定执行人至当前完成确认的有效平均秒数"
    ),
}

_ACTIVITY = """
SELECT a.id,a.operation_id,a.occurred_at,a.action,a.actor->>'user_id' AS actor,
       t.id AS target_id,t.result_state,t.alert_id,t.incident_id,t.case_id,t.task_id,
       t.run_id,t.result_id,t.comment_id,a.subject_case_id,
       coalesce(l.source_namespace,i.source_namespace,c.source_namespace) AS source
FROM socai2.activities a
LEFT JOIN socai2.activity_targets t ON (t.tenant_id,t.activity_id)=(a.tenant_id,a.id)
LEFT JOIN socai2.alerts l ON (l.tenant_id,l.id)=(a.tenant_id,coalesce(t.alert_id,a.subject_alert_id))
LEFT JOIN socai2.incidents i ON (i.tenant_id,i.id)=(a.tenant_id,coalesce(t.incident_id,a.subject_incident_id))
LEFT JOIN socai2.cases c ON (c.tenant_id,c.id)=(a.tenant_id,coalesce(t.case_id,a.subject_case_id))
WHERE a.tenant_id=:tenant AND a.occurred_at<=:cutoff AND a.actor->>'type'='user'
"""

_FEEDBACK = """
SELECT 'alert' AS subject,a.id AS subject_id,a.source_namespace AS source,
       j.id,j.assessed_at AS at,j.verdict,j.actor->>'user_id' AS actor,
       p.id AS prior_id,p.verdict AS prior,j.input_material_id AS material_id
FROM socai2.alert_assessments j
JOIN socai2.alerts a ON (a.tenant_id,a.id)=(j.tenant_id,j.alert_id)
LEFT JOIN LATERAL (
 SELECT coalesce(t.before_value->>'latest_feedback_id',t.before_value->>'latest_triage_id') AS prior
 FROM socai2.activity_targets t
 JOIN socai2.activities x ON (x.tenant_id,x.id)=(t.tenant_id,t.activity_id)
 WHERE t.tenant_id=j.tenant_id AND t.alert_id=j.alert_id AND t.result_state='succeeded'
   AND x.action='alert_feedback_recorded' AND x.occurred_at<=:cutoff
   AND t.after_value->>'latest_feedback_id'=j.id::text
 ORDER BY x.occurred_at,x.id LIMIT 1
) h ON true
LEFT JOIN socai2.alert_assessments p ON p.tenant_id=j.tenant_id AND p.alert_id=j.alert_id
 AND p.id::text=h.prior AND p.input_material_id=j.input_material_id AND p.assessed_at<=j.assessed_at
WHERE j.tenant_id=:tenant AND j.kind='human_feedback' AND j.assessed_at<=:cutoff
UNION ALL
SELECT 'case',j.case_id,c.source_namespace,j.id,j.adopted_at,j.human_verdict,j.actor->>'user_id',
       p.id,CASE WHEN p.origin='human' THEN p.human_verdict WHEN p.origin='model' THEN (
         SELECT CASE WHEN count(*)=1 THEN min(r.business_verdict) END
         FROM socai2.case_assessment_sources s
         LEFT JOIN socai2.results r ON (r.tenant_id,r.case_id,r.id)=(s.tenant_id,s.case_id,s.result_id)
          AND r.kind='baseline' AND r.conclusion_origin='model' AND r.validation_state='accepted'
          AND r.conclusion_state<>'unavailable' AND r.created_at<=p.adopted_at
         WHERE (s.tenant_id,s.case_id,s.assessment_id)=(p.tenant_id,p.case_id,p.id)
       ) END,NULL
FROM socai2.case_assessments j
JOIN socai2.cases c ON (c.tenant_id,c.id)=(j.tenant_id,j.case_id)
LEFT JOIN socai2.case_assessments p ON (p.tenant_id,p.case_id,p.id)=(j.tenant_id,j.case_id,j.previous_assessment_id)
 AND p.validity='accepted' AND p.scope_revision=j.scope_revision AND p.adopted_at<=j.adopted_at
WHERE j.tenant_id=:tenant AND j.origin='human' AND j.validity='accepted' AND j.adopted_at<=:cutoff
"""

_TASKS = """
WITH history AS (
 SELECT v.id,v.task_id,v.case_id,v.changed_at,v.assignee_id,v.completed_at,v.due_at,v.state,
        c.source_namespace AS source,lag(v.assignee_id) OVER w AS previous,
        lag(v.id) OVER w AS previous_revision,
        min(v.changed_at) FILTER (WHERE v.assignee_id IS NOT NULL) OVER w AS assigned_at,
        lead(v.id) OVER w AS next_revision
 FROM socai2.task_revisions v JOIN socai2.cases c ON (c.tenant_id,c.id)=(v.tenant_id,v.case_id)
 WHERE v.tenant_id=:tenant AND v.changed_at<=:cutoff
 WINDOW w AS (PARTITION BY v.case_id,v.task_id ORDER BY v.revision)
)
SELECT * FROM history WHERE assigned_at IS NOT NULL AND (next_revision IS NULL OR previous<>assignee_id)
"""


def _activity(r):
    refs = {"activity_id": str(r.id), "operation_id": str(r.operation_id)}
    values = {"operations": str(r.operation_id)}
    subject = None
    if r.subject_case_id:
        refs["subject_case_id"] = str(r.subject_case_id)
    if r.target_id:
        refs["target_id"] = str(r.target_id)
        for name in ("alert", "incident", "case", "task", "run", "result", "comment"):
            key = name + "_id"
            if getattr(r, key):
                subject = name
                refs[key] = str(getattr(r, key))
                if r.result_state == "succeeded":
                    values["intervened_objects"] = name + ":" + refs[key]
                break
    return Fact(
        "activity",
        str(r.target_id or r.id),
        r.occurred_at,
        r.source,
        values,
        {
            "subject": subject,
            "action": r.action,
            "actor": r.actor,
            "status": r.result_state,
        },
        refs,
    )


def _feedback(r):
    refs = {"assessment_id": str(r.id), r.subject + "_id": str(r.subject_id)}
    if r.material_id:
        refs["material_id"] = str(r.material_id)
    if r.prior_id:
        refs["previous_assessment_id"] = str(r.prior_id)
    values = {"feedback": 1}
    directions = {
        "malicious": True,
        "true_positive": True,
        "benign": False,
        "false_positive": False,
    }
    if r.prior in directions and r.verdict in directions:
        reversal = int(directions[r.prior] != directions[r.verdict])
        values.update(overturns=reversal, overturn_rate=reversal)
    return Fact(
        "feedback",
        str(r.id),
        r.at,
        r.source,
        values,
        {"subject": r.subject, "actor": r.actor, "verdict": r.verdict},
        refs,
    )


def _tasks(r, as_of):
    refs = {
        "task_id": str(r.task_id),
        "case_id": str(r.case_id),
        "revision_id": str(r.id),
    }
    dims = {
        "subject": "task",
        "status": r.state,
        "assignee": str(r.assignee_id) if r.assignee_id else None,
    }
    if r.previous and r.assignee_id and r.previous != r.assignee_id:
        yield Fact(
            "reassignment",
            str(r.id),
            r.changed_at,
            r.source,
            {"reassignments": 1},
            dims,
            dict(
                refs,
                previous_revision_id=str(r.previous_revision),
                previous_assignee_id=str(r.previous),
            ),
        )
    if r.next_revision:
        return
    done, cancelled = r.state == "completed", r.state == "cancelled"
    pending = not (done or cancelled)
    values = {
        "delegations": 1,
        "completed": int(done),
        "cancelled": int(cancelled),
        "outstanding": int(pending),
    }
    if not cancelled:
        values["completion_rate"] = int(done)
    if pending and r.due_at:
        values["overdue"] = int(r.due_at <= as_of)
    completed = (
        r.completed_at if done and r.completed_at and r.completed_at <= as_of else None
    )
    if done:
        values["completion_seconds"] = seconds(r.assigned_at, completed)
    yield Fact(
        "delegation",
        str(r.task_id),
        r.assigned_at,
        r.source,
        values,
        dims,
        refs,
        {
            "assigned_at": r.assigned_at,
            "changed_at": r.changed_at,
            "due_at": r.due_at,
            "completed_at": completed,
        },
    )


async def load(store, query, as_of) -> list[Fact]:
    params = {"tenant": store.tenant_id, "cutoff": as_of}
    facts = [_activity(r) for r in await store.db.execute(text(_ACTIVITY), params)]
    facts.extend(_feedback(r) for r in await store.db.execute(text(_FEEDBACK), params))
    for row in await store.db.execute(text(_TASKS), params):
        facts.extend(_tasks(row, as_of))
    if query.metric in (None, "recommendations"):
        facts.extend(await statistics_knowledge.recommendation_facts(store, as_of))
    return facts
