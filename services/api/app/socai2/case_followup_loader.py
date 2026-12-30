"""Read only this Run's verified frozen sources for configured followups."""

from sqlalchemy import select

from .baseline_contracts import Limits
from .baseline_enrichment import S
from .baseline_evidence import SCHEMA as EVIDENCE_SCHEMA
from .baseline_evidence_tools import binding_option, binding_unavailable_reason
from .baseline_store import F, StoreError, digest
from .case_followup_input import build


async def load(owner, tenant, case, run_id, *, frozen_only=False):
    async with owner.service.transaction(tenant) as store:
        run = await owner.locked(store, case, run_id)
        context = await store.read_context(case, run_id)
        if not frozen_only:
            base = await store.prepare_model_view(case, run_id, case_boundary=True)
        rows = (await store.db.execute(select(F).where(*store.where(F, F.c.run_id == run_id,
            F.c.content_json.is_not(None), F.c.kind.not_in(["model_request", "model_response"]))))).mappings().all()
        if any(digest(r["content_json"]) != r["sha256"] for r in rows):
            raise StoreError("followup_frozen_artifact_invalid", 422)
        if frozen_only:
            from .case_model_boundary import SCHEMA
            views = [r for r in rows if r["kind"] == "source_snapshot" and r["schema_version"] == SCHEMA]
            if len(views) != 1:
                raise StoreError("model_view_receipt_invalid", 422)
            base = {"artifact_id": str(views[0]["id"]), **views[0]["content_json"]}
        artifacts = {str(r["id"]): dict(r) for r in rows}
        from .knowledge_lifecycle import eligible_ledger, revoked_rows

        base = eligible_ledger(base,await revoked_rows(store,artifacts,context.captured_at))
        steps = (await store.db.execute(select(S).where(*store.where(S, S.c.run_id == run_id)))).mappings().all()
        now = await store.now()
    material = next((r["content_json"] for r in rows if r["content_json"].get("type") == "materials"), None)
    projections = [dict(r) for r in rows if r["content_json"].get("type") == "query_projection"]
    projections.sort(key=lambda r: (r["captured_at"], str(r["id"])))
    if projections and material is None:
        raise StoreError("followup_binding_catalog_missing", 422)
    return run, context, base, artifacts, material, projections, steps, now


def inputs(prepared, base, artifacts, prior_id):
    ids = [base["artifact_id"], *([str(prior_id)] if prior_id else [])]
    ids.extend(r["ref"]["id"] for r in prepared["source_map"].values()
               if r["ref"]["type"] == "artifact" and r["ref"]["id"] in artifacts)
    ids.extend(r["artifact_id"] for r in prepared["followup_boundary"]["query_facts"])
    ids.extend(r["deep_answer_receipt_id"] for r in prepared["followup_boundary"]["records"]
               if "deep_answer_receipt_id" in r)
    prepared["input_artifact_ids"] = list(dict.fromkeys(ids))
    return prepared


def question_projections(run_id, question_id, previous, prior_id, routes, steps, artifacts, projections):
    """Join the question's direct and explicitly reused projections to the tool that produced each one."""
    executions = {}
    for step in steps:
        if step["kind"] == "tool" and step["stage_code"] == "C4.query" and step["output_artifact_id"]:
            executions[str(step["output_artifact_id"])] = step
        if step["stage_code"] == "C4.routing" and step["kind"] == "stage" and step["state"] == "completed":
            dispatch = artifacts.get(str(step["output_artifact_id"]), {}).get("content_json", {})
            if (dispatch.get("type") == "followup_dispatch" and dispatch.get("run_id") == str(run_id)
                    and dispatch.get("initial_analysis_artifact_id") == str(prior_id)):
                routes = [*routes, *dispatch["routes"]]

    plans = ((previous or {}).get("analysis") or {}).get("followups", [])
    bindings = ((previous or {}).get("basis") or {}).get("binding_map", {})
    reused_routes = set()
    for route in routes:
        index = route.get("followup_index")
        if (route.get("reused") is not True or route.get("mode") != "query" or route.get("question_id") != question_id
                or type(index) is not int or not 0 <= index < len(plans)):
            continue
        plan = plans[index]
        if any(plan.get(k) != route.get(k) for k in ("question_id", "mode", "priority", "binding_id")):
            continue
        binding = bindings.get(plan.get("binding_id"), {}).get("binding_id")
        if binding and binding == route.get("resolved_binding_id"):
            reused_routes.add((route.get("projection_id"), route.get("query_artifact_id"), binding, route.get("state")))

    selected, reused_ids = [], set()
    for projection in projections:
        view = projection["content_json"]
        identity, receipt = str(projection["id"]), view.get("receipt_id")
        direct = view.get("question_id") == question_id
        if not direct and (identity, receipt, view.get("binding_id"), view.get("state")) not in reused_routes:
            continue
        raw = artifacts.get(receipt, {})
        step = executions.get(receipt)
        if not matches_query_step(run_id, projection, raw, step):
            if direct:
                raise StoreError("followup_query_source_mismatch", 422)
            continue
        selected.append(projection)
        if not direct:
            reused_ids.add(identity)
    return selected, reused_ids


def matches_query_step(run_id, projection, raw, step):
    view = projection["content_json"]
    result = raw.get("content_json", {})
    args = result.get("actual_args") or {}
    params = args.get("parameters") or {}
    return (step is not None and raw.get("kind") == "tool_response" and projection.get("kind") == "source_snapshot"
            and projection.get("schema_version") == EVIDENCE_SCHEMA and raw.get("schema_version") == EVIDENCE_SCHEMA
            and raw.get("step_id") == step["id"] == projection.get("step_id")
            and view.get("run_id") == str(run_id) and view.get("question_id") == step["question_id"]
            and args == step.get("actual_args") and view.get("binding_id") == step["name"] == params.get("binding_id")
            and view.get("alert_ids") == params.get("alert_ids")
            and view.get("state") == step["state"] == result.get("state"))


async def deep(owner, tenant, case, run_id, question_id, previous, prior_id, lake, *,
               query_routes=(), returned_projection_id=None):
    run, context, base, artifacts, material, projections, steps, now = await load(owner, tenant, case, run_id)
    if material is None:
        raise StoreError("followup_binding_catalog_missing", 422)
    limits = Limits.model_validate(run["limits"])
    used = sum(s["kind"] == "tool" and s["state"] not in {"planned", "skipped"} for s in steps)
    available = (limits.max_tool_calls is not None and used < limits.max_tool_calls
        and limits.max_rows_per_query is not None and limits.max_rows_per_query > 0
        and limits.deadline_at is not None and (limits.deadline_at - now).total_seconds() >= 1)
    attempted = {s["name"] for s in steps if s["stage_code"] == "C4.query"}
    options, mapping = [], {}
    for bid, binding in sorted(material["catalog"]["bindings"].items()):
        if not available or bid in attempted or binding_unavailable_reason(binding, lake):
            continue
        alias = "B" + str(len(options) + 1)
        mapping[alias] = bid
        options.append(binding_option(alias, binding))
    projections, reused = question_projections(run_id, question_id, previous, prior_id, query_routes, steps,
                                             artifacts, projections)
    prepared = build("Deep", context, base, artifacts, previous=previous, prior_id=prior_id,
        question_id=question_id, material=material, projections=projections, reused_projections=reused,
        options=options, binding_map=mapping, returned_projection_id=returned_projection_id)
    return inputs(prepared, base, artifacts, prior_id)


def graph_candidates(bases, artifacts):
    from .baseline_graph_projection import selected_snapshot
    state, snapshot = selected_snapshot(bases)
    graphs = []
    if state == "available":
        from .baseline_context import reference
        graph_id = snapshot["graph_artifact_id"]
        graph = artifacts[graph_id]["content_json"]
        nodes = {n["id"]: n for n in graph["nodes"]}
        records = {eid: item for item in snapshot["records"] for eid in item["edge_ids"]}
        for i, edge in enumerate(graph["edges"]):
            record = records[edge["id"]]
            owners = record.get("related_alert_ids", [record["alert_id"]] if record.get("alert_id") else [])
            graphs.append({"original": [edge, nodes[edge["from"]], nodes[edge["to"]]],
                "entry": {"value": {"relation": edge["relation"], "strength": edge["strength"],
                    "from": nodes[edge["from"]]["label"], "to": nodes[edge["to"]]["label"],
                    "limitations": edge["limitations"] + graph["limitations"]}},
                "source": {"ref": reference("artifact", graph_id, "prior_analysis", f"$.edges.{i}"), "alert_ids": owners,
                           "membership_basis": record.get("membership_basis", "source_label")}})
    return state, graphs


async def final(owner, tenant, case, run_id, previous, prior_id, bases, extra, lead, *, frozen_only=False):
    _, context, base, artifacts, material, projections, _, _ = await load(
        owner, tenant, case, run_id, frozen_only=frozen_only)
    state, graphs = graph_candidates(bases, artifacts)
    prepared = build("C6", context, base, artifacts, previous=previous, prior_id=prior_id,
        material=material, projections=projections, extra={**extra, "graph_state": state}, lead=lead, graphs=graphs)
    return inputs(prepared, base, artifacts, prior_id)
