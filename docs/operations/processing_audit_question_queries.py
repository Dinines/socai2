"""Read C4 query results and their question ownership from a saved Case export."""

EVIDENCE = "socai2.baseline-evidence.v1"
# Show fields from the returned business record. The receipt retains every row and column.
PREVIEW_FIELDS = ("event_time", "observed_at", "device_hostname", "src_hostname", "dst_hostname",
                  "hostname", "source_ip", "dest_ip", "process_name", "user_name", "action", "outcome", "platform")


def step_artifact(snapshot, run_id, step_id, identity, kind):
    if not isinstance(identity, str):
        return {}
    row = snapshot.tables["artifacts"].get(identity, {})
    if row.get("step_id") != step_id or row.get("kind") != kind:
        return {}
    body = snapshot.artifact(identity, run_id)
    return body if body.get("schema_version") == row.get("schema_version") else {}


def read_query(snapshot, run_id, step):
    args = step["actual_args"] if isinstance(step.get("actual_args"), dict) else {}
    params = args["parameters"] if isinstance(args.get("parameters"), dict) else {}
    tool = args.get("tool_name")
    query = {"step_id": step["id"], "owner": step.get("question_id"), "binding_id": step.get("name"),
             "tool": tool if isinstance(tool, str) else None, "step_state": step.get("state"), "reused": False,
             "outcome": "unverified"}
    identity = step.get("output_artifact_id")
    raw = step_artifact(snapshot, run_id, step["id"], identity, "tool_response")
    if (not raw or raw.get("schema_version") != EVIDENCE or raw.get("actual_args") != args
            or not query["tool"] or raw.get("tool_name") != query["tool"]
            or not query["binding_id"] or params.get("binding_id") != query["binding_id"]
            or params.get("tenant_id") != snapshot.tenant):
        query["gap"] = "缺少可与本次查询步骤核对的原始回执"
        return query
    query.update(receipt_id=identity, state=raw.get("state"))
    request_id = step.get("input_artifact_id")
    request = snapshot.tables["artifacts"].get(request_id, {})
    if (request.get("step_id") == step["id"] and request.get("kind") == "tool_request"
            and request.get("schema_version") == EVIDENCE and snapshot.artifact(request_id, run_id) == args):
        query["request_id"] = request_id
    members = params.get("alert_ids")
    if isinstance(members, list) and all(isinstance(member, str) for member in members):
        query["members"] = members
    state, rows, count = raw.get("state"), raw.get("rows"), raw.get("returned_rows")
    truncated = raw.get("truncated")
    if ((state == "skipped" and (raw.get("query_id") is not None or rows is not None))
            or (state != "skipped" and (not raw.get("query_id") or raw["query_id"] != params.get("query_id")))
            or (rows is None and (count is not None or state == "completed"))
            or (rows is not None and (not isinstance(rows, list) or type(count) is not int or count != len(rows)
                                      or not all(isinstance(row, dict) for row in rows)))
            or type(truncated) is not bool):
        query["gap"] = "原始回执的执行标识、行数或截断信息无法核验"
        return query
    error = raw.get("error")
    query.update(count=count, truncated=truncated, reason=error.get("code") if isinstance(error, dict) else None)
    if state == "completed" and count:
        query["outcome"] = "data"
    elif state == "completed" and count == 0 and not truncated:
        query["outcome"] = "empty"
    else:
        query["outcome"] = {"failed": "failed", "timeout": "failed", "skipped": "not_queried"}.get(state, "unknown")
    if rows:
        query["first_row"] = {k: rows[0][k] for k in PREVIEW_FIELDS if rows[0].get(k) not in (None, "")}
    return query


def initial_plan(snapshot, run_id, dispatch):
    identity = dispatch.get("initial_analysis_artifact_id")
    for step in snapshot.steps[run_id]:
        if (step.get("kind"), step.get("stage_code"), step.get("output_artifact_id")) != ("stage", "C3", identity):
            continue
        plan = step_artifact(snapshot, run_id, step["id"], identity, "source_snapshot")
        if (plan.get("run_id"), plan.get("case_id"), plan.get("stage")) == (run_id, snapshot.case, "C3_initial"):
            return plan
    return {}


def planned_query(plan, route):
    index = route.get("followup_index")
    analysis = plan.get("analysis")
    items = analysis.get("followups") if isinstance(analysis, dict) else None
    if not isinstance(items, list) or type(index) is not int or not 0 <= index < len(items):
        return None
    item = items[index]
    if not isinstance(item, dict) or any(route.get(k) != item.get(k) for k in ("question_id", "mode", "priority", "binding_id")):
        return None
    alias = item.get("binding_id")
    if not isinstance(alias, str):
        return None
    basis = plan.get("basis")
    bindings = basis.get("binding_map") if isinstance(basis, dict) else None
    return bindings.get(alias) if isinstance(bindings, dict) else None


def attach_routes(snapshot, run_id, step, questions, executions, gaps):
    identity = step.get("output_artifact_id")
    dispatch = step_artifact(snapshot, run_id, step["id"], identity, "source_snapshot")
    if ((dispatch.get("type"), dispatch.get("run_id")) != ("followup_dispatch", run_id)
            or not isinstance(dispatch.get("routes"), list)):
        gaps.append("该轮派发工件无法核验，查询复用关系可能缺失")
        return
    plan = initial_plan(snapshot, run_id, dispatch)
    for index, route in enumerate(dispatch.get("routes") or []):
        if not isinstance(route, dict) or route.get("mode") != "query":
            continue
        qid = route.get("question_id")
        q = questions.get(qid) if isinstance(qid, str) else None
        reused = route.get("reused") is True
        skipped = route.get("state") == "skipped" and not reused and not route.get("query_artifact_id")
        if q is None or not (reused or skipped):
            continue
        binding = planned_query(plan, route)
        if not isinstance(binding, dict) or not binding.get("binding_id"):
            q["gaps"].append("直接查询派发记录无法与本题原建议及绑定核对")
            continue
        provenance = {"route_id": identity, "route_path": f"$.routes[{index}]"}
        if skipped:
            q["queries"].append({**provenance, "outcome": "not_queried", "tool": binding.get("tool_name"),
                                 "reused": False, "reason": route.get("reason")})
            continue
        raw_id, projection_id = route.get("query_artifact_id"), route.get("projection_id")
        execution = executions.get(raw_id) if isinstance(raw_id, str) else None
        if execution:
            projection = step_artifact(snapshot, run_id, execution["step_id"], projection_id, "source_snapshot")
            if (execution["binding_id"] == binding["binding_id"] == route.get("resolved_binding_id")
                    and route.get("state") == execution["state"] and execution["outcome"] != "unverified"
                    and (projection.get("type"), projection.get("schema_version"), projection.get("run_id"),
                         projection.get("question_id"), projection.get("receipt_id"), projection.get("binding_id"),
                         projection.get("state")) == ("query_projection", EVIDENCE, run_id, execution["owner"],
                                                      raw_id, execution["binding_id"], execution["state"])):
                if not any(item.get("receipt_id") == raw_id for item in q["queries"]):
                    q["queries"].append({**execution, **provenance, "reused": True})
                continue
        q["gaps"].append("已记录复用，但无法核验同一绑定的查询回执及投影")


def handoff_for_query(snapshot, run_id, parent, record):
    receipt_id = record.get("receipt_id")
    if not receipt_id or record.get("state") not in {"failed", "skipped"} or record.get("gap"):
        return None
    summary_id = parent.get("output_artifact_id")
    summary = step_artifact(snapshot, run_id, parent["id"], summary_id, "source_snapshot")
    iterations = summary.get("iterations")
    activity = summary.get("activity")
    if (summary.get("type") != "deep_summary" or summary.get("run_id") != run_id
            or summary.get("question_id") != record["owner"] or summary.get("answer") is not None
            or not isinstance(summary.get("stop_reason"), str)
            or summary.get("handoff_query_receipt_id") != receipt_id or not isinstance(activity, dict)
            or activity.get("disposition") != "handoff" or not isinstance(iterations, list) or not iterations):
        return None
    last = iterations[-1]
    if (not isinstance(last, dict) or last.get("action") != "query" or last.get("query_receipt_id") != receipt_id
            or not isinstance(last.get("query_activity"), dict)):
        return None
    projection = step_artifact(snapshot, run_id, record["step_id"], last["query_activity"].get("projection_id"),
                               "source_snapshot")
    if (projection.get("type") == "query_projection" and projection.get("schema_version") == EVIDENCE
            and projection.get("run_id") == run_id and projection.get("binding_unavailable") is True
            and projection.get("receipt_id") == receipt_id and projection.get("binding_id") == record["binding_id"]
            and projection.get("question_id") == record["owner"] and projection.get("state") == record["state"]):
        return summary_id, summary["stop_reason"]
    return None


def attach_queries(snapshot, run_id, questions, gaps):
    executions = {}
    steps = sorted(snapshot.steps[run_id], key=lambda s: s.get("seq") or 0)
    deep_steps = {step["id"]: step for step in steps
                  if (step.get("kind"), step.get("stage_code")) == ("stage", "C4.deep")}
    for step in steps:
        if (step.get("kind"), step.get("stage_code")) != ("tool", "C4.query"):
            continue
        question = questions.get(step.get("question_id"))
        if question is None:
            continue
        record = read_query(snapshot, run_id, step)
        if record.get("receipt_id"):
            executions[record["receipt_id"]] = record
        if not step.get("parent_step_id"):
            question["queries"].append(record)
        elif (parent := deep_steps.get(step["parent_step_id"])) and parent.get("question_id") == step["question_id"]:
            handoff = handoff_for_query(snapshot, run_id, parent, record)
            if handoff:
                record["handoff_id"], record["handoff_reason"] = handoff
            question.setdefault("deep_queries", []).append(record)
    for step in steps:
        if (step.get("stage_code"), step.get("kind"), step.get("state")) == ("C4.routing", "stage", "completed"):
            attach_routes(snapshot, run_id, step, questions, executions, gaps)
