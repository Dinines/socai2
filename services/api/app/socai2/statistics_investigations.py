"""Investigation cohorts, keeping case lifecycle, work, execution and delivery separate."""

from sqlalchemy import text

from .case_opening_goal import created_case_id
from .statistics_core import Fact, Metric, seconds

DIMENSIONS = (
    "origin",
    "intent",
    "work_type",
    "stage",
    "delivery",
    "closure",
    "execution",
)
METRICS = {
    "cases": Metric("sum", "按创建时间计案件，包括无告警的主动案"),
    "closed_cases": Metric("sum", "创建队列中截至观察时点已结案的案件数"),
    "backlog_cases": Metric("sum", "创建队列中截至观察时点未结案的案件数"),
    "closure_rate": Metric("ratio", "已结案数 / 已知结案状态的案件数"),
    "closure_seconds": Metric(
        "mean", "截至观察时点仍结案的案件，从创建到本次结案的平均秒数，不代表响应恢复"
    ),
    "works": Metric("sum", "按提交时间计调查任务及独立补查工作，每个工作 ID 一次"),
    "initial_works": Metric("sum", "整案首查任务数"),
    "continuation_works": Metric("sum", "续查任务数，不含原题首查"),
    "question_works": Metric("sum", "原题首查任务数"),
    "recheck_works": Metric("sum", "独立反馈补查工作数，按工作 ID 计"),
    "increment_works": Metric("sum", "经授权扩围后启动的增量调查任务数"),
    "rerun_works": Metric("sum", "显式重做任务数，含带原题的整案重做，排除扩围增量"),
    "attempts": Metric("sum", "按开始时间计调查任务尝试，包括未产生执行轮次的尝试"),
    "runs": Metric("sum", "按执行开始时间计完整基础调查轮次，每轮一次"),
    "completed_runs": Metric("sum", "截至观察时点执行完成的轮次"),
    "completion_rate": Metric("ratio", "执行完成轮次 / 已开始轮次"),
    "delivery_rate": Metric("ratio", "完整交付轮次 / 已结束且交付状态已知的轮次"),
    "initial_seconds": Metric("mean", "整案首查执行轮次从开始至结束的平均秒数"),
    "run_seconds": Metric("mean", "调查轮次从开始至结束的平均秒数"),
    "stage_seconds": Metric(
        "mean", "按阶段开始时间计，每个阶段步骤从开始至结束的平均秒数，不含子调用"
    ),
}

_CASES = """
SELECT c.id,c.created_at,c.source_namespace,coalesce(c.continuation_root_case_id,c.id) AS root,
 c.handling_status,c.resolved_at,l.action,l.occurred_at,l.id AS lifecycle_id,
 (SELECT p.origin FROM socai2.case_preparations p WHERE p.tenant_id=c.tenant_id
  AND p.case_id=c.id AND p.created_at<=:cutoff ORDER BY p.scope_version LIMIT 1) AS origin,
 ARRAY(SELECT i.source_operation_id FROM socai2.case_incidents i WHERE i.tenant_id=c.tenant_id
  AND i.case_id=coalesce(c.continuation_root_case_id,c.id) AND i.linked_at<=:cutoff) AS links
FROM socai2.cases c
LEFT JOIN LATERAL (
 SELECT a.action,a.occurred_at,a.id FROM socai2.activities a
 WHERE a.tenant_id=c.tenant_id AND a.subject_case_id=c.id AND a.occurred_at<=:cutoff
 AND a.action IN ('case_closed','case_reopened')
 ORDER BY a.occurred_at DESC,a.id DESC LIMIT 1
) l ON true
WHERE c.tenant_id=:tenant AND c.created_at<=:cutoff
 AND (CAST(:source AS text) IS NULL OR c.source_namespace=:source)
"""

_WORK = """
SELECT t.subject_id AS case_id,t.id,t.intent,t.submitted_at,
 EXISTS(SELECT FROM socai2.case_plan_starts s
 JOIN socai2.case_preparations p USING (tenant_id,case_id,scope_version)
 WHERE (s.tenant_id,s.case_id,s.task_id)=(t.tenant_id,t.subject_id,t.id)
 AND p.increment_authorized) AS increment,
 EXISTS(SELECT FROM socai2.activities a WHERE a.tenant_id=t.tenant_id
 AND a.subject_case_id=t.subject_id AND a.action='war_room_first_check'
 AND a.operation_id=t.id AND a.occurred_at<=:cutoff) AS first_question
FROM socai2.analysis_tasks t
WHERE t.tenant_id=:tenant AND t.kind='case_investigation' AND t.submitted_at<=:cutoff
UNION ALL
SELECT subject_case_id,operation_id,'recheck',min(occurred_at),false,false
FROM socai2.activities WHERE tenant_id=:tenant AND action='war_room_feedback_recheck'
 AND occurred_at<=:cutoff GROUP BY subject_case_id,operation_id
"""

_ATTEMPTS = """
SELECT subject_id AS case_id,task_id,id,run_id,started_at
FROM socai2.analysis_attempts WHERE tenant_id=:tenant AND kind='case_investigation'
 AND started_at<=:cutoff
"""

_RUNS = """
SELECT r.case_id,r.id,r.started_at,r.ended_at,r.state,r.delivery_state,
 b.id AS result_id,b.report_artifact_id,s.id AS step_id,s.stage_code,
 s.started_at AS stage_start,s.ended_at AS stage_end
FROM socai2.runs r
LEFT JOIN socai2.results b ON (b.tenant_id,b.case_id,b.source_run_id)=(r.tenant_id,r.case_id,r.id)
 AND b.supersedes_result_id IS NULL AND b.saved_at<=:cutoff AND r.ended_at<=:cutoff
LEFT JOIN socai2.run_steps s ON (s.tenant_id,s.run_id)=(r.tenant_id,r.id)
 AND s.kind='stage' AND s.started_at<=:cutoff
WHERE r.tenant_id=:tenant AND r.kind='baseline' AND r.started_at<=:cutoff
"""


def _case(row, tenant, cutoff):
    origin = row.origin
    if not origin:
        incident = any(k and created_case_id(tenant, k) == row.root for k in row.links)
        origin = "incident" if incident else "alert"
    closed_at = None
    if row.action == "case_closed":
        closed_at = row.occurred_at
    if (
        row.resolved_at
        and row.resolved_at <= cutoff
        and (
            not row.occurred_at
            or row.action == "case_closed"
            or row.resolved_at > row.occurred_at
        )
    ):
        closed_at = row.resolved_at
    closed = int(closed_at is not None)
    if not row.action and row.handling_status == "resolved" and not row.resolved_at:
        closed = None
    refs = {"case_id": str(row.id)}
    if row.lifecycle_id:
        refs["activity_id"] = str(row.lifecycle_id)
    values = {
        "cases": 1,
        "closed_cases": closed,
        "closure_rate": closed,
        "backlog_cases": None if closed is None else 1 - closed,
    }
    if closed:
        values["closure_seconds"] = seconds(row.created_at, closed_at)
    return Fact(
        "case",
        str(row.id),
        row.created_at,
        row.source_namespace,
        values,
        {"origin": origin, "closure": {1: "closed", 0: "open", None: None}[closed]},
        refs,
        {"created_at": row.created_at, "closed_at": closed_at},
    )


async def load(store, query, as_of) -> list[Fact]:
    args = {
        "tenant": store.tenant_id,
        "cutoff": as_of,
        "source": query.source_namespace,
    }

    async def read(sql):
        return await store.db.execute(text(sql), args)

    cases = {r.id: _case(r, store.tenant_id, as_of) for r in await read(_CASES)}
    facts = list(cases.values())
    if not cases:
        return facts
    work = {}
    for r in await read(_WORK):
        if r.case_id not in cases:
            continue
        case = cases[r.case_id]
        category = (
            "increment"
            if r.increment
            else "question"
            if r.first_question
            else "continuation"
            if r.intent == "check"
            else r.intent
        )
        values = {"works": 1}
        if category in {
            "initial",
            "continuation",
            "question",
            "recheck",
            "rerun",
            "increment",
        }:
            values[category + "_works"] = 1
        refs = {**case.refs, "work_id": str(r.id)}
        if r.intent != "recheck":
            refs["task_id"] = str(r.id)
        item = Fact(
            "work",
            str(r.id),
            r.submitted_at,
            case.source,
            values,
            {**case.dimensions, "intent": r.intent, "work_type": category},
            refs,
        )
        work[r.case_id, r.id] = item
        facts.append(item)
    attempts = {}
    for r in await read(_ATTEMPTS):
        task = work.get((r.case_id, r.task_id))
        if not task:
            continue
        item = Fact(
            "attempt",
            str(r.id),
            r.started_at,
            task.source,
            {"attempts": 1},
            task.dimensions,
            {**task.refs, "attempt_id": str(r.id)},
        )
        if r.run_id:
            attempts[r.case_id, r.run_id] = item
        facts.append(item)
    seen = set()
    for r in await read(_RUNS):
        if r.case_id not in cases:
            continue
        parent = attempts.get((r.case_id, r.id), cases[r.case_id])
        end = r.ended_at if r.ended_at and r.ended_at <= as_of else None
        dims = {
            **parent.dimensions,
            "delivery": r.delivery_state if end else None,
            "execution": r.state if end else "running",
        }
        refs = {**parent.refs, "run_id": str(r.id)}
        if r.result_id:
            refs["result_id"] = str(r.result_id)
        if r.report_artifact_id:
            refs["report_artifact_id"] = str(r.report_artifact_id)
        if r.id not in seen:
            seen.add(r.id)
            completed = int(dims["execution"] == "completed")
            values = {
                "runs": 1,
                "completed_runs": completed,
                "completion_rate": completed,
                "run_seconds": seconds(r.started_at, end),
            }
            if end:
                values["delivery_rate"] = (
                    None
                    if r.delivery_state in {None, "unknown"}
                    else int(r.delivery_state == "complete")
                )
            if dims.get("intent") == "initial":
                values["initial_seconds"] = values["run_seconds"]
            facts.append(
                Fact(
                    "run",
                    str(r.id),
                    r.started_at,
                    parent.source,
                    values,
                    dims,
                    refs,
                    {"started_at": r.started_at, "ended_at": end},
                )
            )
        if r.step_id:
            stop = r.stage_end if r.stage_end and r.stage_end <= as_of else None
            facts.append(
                Fact(
                    "stage",
                    str(r.step_id),
                    r.stage_start,
                    parent.source,
                    {"stage_seconds": seconds(r.stage_start, stop)},
                    {**dims, "stage": r.stage_code},
                    {**refs, "step_id": str(r.step_id)},
                    {"started_at": r.stage_start, "ended_at": stop},
                )
            )
    return facts
