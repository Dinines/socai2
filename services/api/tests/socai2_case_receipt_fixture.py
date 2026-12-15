"""Small synthetic Case inputs for C3, Deep and C6 receipt compatibility tests."""
import hashlib
import json
from pathlib import Path
from typing import NamedTuple
from uuid import NAMESPACE_URL, uuid5

from app.socai2 import baseline_context as c1
from app.socai2 import case_program_output, case_query_snapshot, runtime_policy
from app.socai2.baseline_analysis_contract import DOMAINS
from app.socai2.baseline_contracts import Question, Scope

POLICY = Path(__file__).resolve().parents[3] / "deploy/local-investigation/investigation-policy-case-v1.toml"
AT = "2026-01-01T00:00:00Z"


def identity(name):
    return str(uuid5(NAMESPACE_URL, f"socai2/receipt/{name}"))


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def materials():
    return [
        {"id": identity(f"material/{n}"), "alert_id": identity(f"member/{n}"),
         "material_state": "complete", "revision": 1, "raw_text": None,
         "raw_json": {"source": "lyc", "connector_type": "lyc"},
         "ocsf_json": {"class_uid": 4001, "activity_id": n}, "detection": {}, "enrichment": {},
         "source_scope": {}}
        for n in range(1, 5)
    ]


def context(profile):
    alerts = {}
    for item in materials():
        aid = item["alert_id"]
        alerts[aid] = {
            "alert": {"id": aid, "event_time": AT, "title": "网络连接", "connector_type": "lyc",
                      "event_time_source": "source"},
            "membership": {"alert_id": aid}, "objects": [], "source_refs": [], "limitations": [],
            "material": {k: item[k] for k in ("id", "alert_id", "revision", "material_state")},
            "triage": None, "feedback": None,
        }
    scope = Scope(kind="whole_case", alert_ids=list(alerts), object_keys=[],
                  window_start=None, window_end=None, limitations=[])
    questions = [Question(id=key, text=title, scope=scope, evidence_requirements=[need],
                          state="open", answer=None, evidence_refs=[], limitations=[])
                 for key, title, need in c1.QUESTIONS]
    return c1.Context(
        schema_version=c1.SCHEMA, case_id=identity("case"), captured_at=AT, scope=scope,
        case={"id": identity("case"), "title": "连接核查"}, alerts=alerts, incidents={}, tasks={},
        current_assessment=None, assessment_members=[], assessment_sources=[], prior_results={},
        adopted_task_revisions={}, adopted_artifacts={}, questions=questions, omissions=[],
        citation_roles={"$.case": "source_label", **{
            f"$.alerts.{aid}.{name}": "source_label" for aid in alerts for name in ("alert", "material")
        }}, case_input_profile=profile,
        query_receipts_version=case_query_snapshot.VERSION,
    )


class Reply(NamedTuple):
    text: str
    prepared: dict
    owner: c1.Context
    comparison: dict


def reply():
    owner = context(runtime_policy.load_policy(POLICY).case_io.identity)
    aliases = {aid: f"A{i}" for i, aid in enumerate(owner.alerts, 1)}
    records = [
        {"id": f"S{i}", "alert_ids": [row["alert_id"]], "value": row["ocsf_json"]["activity_id"],
         "ref": c1.reference("alert_material", row["id"], "observation", "$.ocsf_json.activity_id")}
        for i, row in enumerate(materials(), 1)
    ]
    sources = {r["id"]: {"alert_ids": r["alert_ids"], "ref": r["ref"]} for r in records}
    boundary = {"member_aliases": aliases, "object_aliases": {}, "max_followups": 1,
                "program_output": case_program_output.VERSION,
                "observation_literals": case_program_output.observation_literals(records, aliases)}
    prepared = {"source_map": sources, "coverage": {aid: {"included": 1} for aid in aliases},
                "case_boundary": boundary, "binding_map": {}}
    limits = ["需进一步核对关联"]
    analysis = {
        "summary": "按成员核对观察记录",
        "members": [{"alert_id": alias, "state": "analyzed", "summary": "已核对活动标识",
                     "evidence_ids": [ref], "limitations": limits}
                    for alias, ref in zip(aliases.values(), sources, strict=True)],
        "findings": [{"id": "F1", "state": "observed", "alert_ids": list(aliases.values()),
                      "support_ids": list(sources), "counter_ids": [], "alternatives": [], "limitations": []}],
        # Keep two missing explanations to exercise the separate quality review.
        "questions": [{"id": q.id, "state": "unresolved", "answer": "需核实其余背景",
                       "evidence_ids": [], "limitations": [] if i < 2 else limits}
                      for i, q in enumerate(owner.questions)],
        "domains": [{"name": name, "applicability": "undetermined", "reason": "缺少领域背景",
                     "alert_ids": [], "finding_ids": [], "limitations": limits} for name in DOMAINS],
        "conflicts": [], "followups": [],
    }
    output = {
        "analysis": analysis,
        "conclusion": {"text": "尚需核实关联", "state": "uncertain", "alert_ids": list(aliases.values()),
                       "support_ids": list(sources), "limitations": limits},
        "impact": {"summary": "影响范围未明", "alert_ids": list(aliases.values()),
                   "support_ids": list(sources), "supported_changes": [], "cannot_generalize": limits,
                   "next_steps": ["核实活动背景"]},
        "recommendations": [{"action_type": "investigate", "object_keys": [], "reason": "核查关联",
                             "source_ids": list(sources), "limitations": limits}],
        "closing_note": "保留待核事项",
    }
    return Reply(encode(output), prepared, owner, {"state": "initial", "result_id": None})


def scenario(raw, name):
    """Derive the expected spans from serialization order, independently of the receiver."""
    body = json.loads(raw)
    units = []

    def value(path, item, start):
        literal = encode(item)
        stop = start + len(literal)
        assert raw[start:stop] == literal
        units.append({"path": path, "value": item, "value_span": [start, stop],
                      "value_sha256": hashlib.sha256(literal.encode()).hexdigest()})
        return stop

    def fields(data, path, start):
        cursor = start + 1
        for key, item in data.items():
            pos = cursor + len(encode(key)) + 1
            locator = f"{path}.{key}"
            if key == "analysis":
                stop = fields(item, locator, pos)
            elif isinstance(item, list) and item:
                stop = pos
                for i, child in enumerate(item):
                    stop = value(f"{locator}[{i}]", child, stop + 1)
                stop += 1
            else:
                stop = value(locator, item, pos)
            cursor = stop + 1
        return cursor

    assert fields(body, "$", 0) == len(raw)
    cut = {"core-tail-cut": raw.index('"impact":') + len('"impact":{'),
           "analysis-only": raw.index('"conclusion":') + len('"conclusion":{'),
           "empty": 0}.get(name, len(raw))
    complete = cut == len(raw)
    core = complete or name == "core-tail-cut"
    return raw[:cut], {
        "finish_reason": "stop" if name == "complete-stop" else "length",
        "lexically_complete_original_units": [u for u in units if u["value_span"][1] <= cut],
        "delivery_state": "complete" if complete else "partial" if cut else "none",
        "validation_state": "accepted" if core else "rejected" if cut else "system_only",
        "terminal_state": "completed" if core else "failed", "core": body["conclusion"] if core else None,
    }


def snapshot(mother):
    """Persist native input, original, validated receipt and summary for each stage."""
    from app.socai2 import case_c3_delivery as c3
    from app.socai2 import case_c6_delivery as c6
    from app.socai2 import case_deep_delivery as deep
    from app.socai2.baseline_store import digest, encoded
    from app.socai2.stage_delivery import VERSION, validate_sources

    raw, prepared, owner, comparison = mother
    run = {"id": identity("run"), "tenant_id": identity("tenant"), "case_id": str(owner.case_id)}
    records = []

    def store(key, body):
        artifact_id = identity(key)
        body = json.loads(encoded(body))
        records.append({
            "id": artifact_id, "tenant_id": run["tenant_id"], "case_id": run["case_id"], "run_id": run["id"],
            "kind": "source_snapshot", "schema_version": body.get("schema_version", "test.native-admission.v1"),
            "material_state": "complete", "blob_ref": None, "content_json": body,
            "sha256": digest(body), "size_bytes": len(encoded(body)),
        })
        return artifact_id

    def admit(stage, payload, text, receive, reason="stop"):
        input_id = store(stage + "/input", {"payload": payload})
        original = {"raw": {"choices": [{"message": {"content": text}}]}}
        original_id = store(stage + "/response", original)
        received = receive(text, payload, original_id, finish_reason=reason)
        receipt = {
            "schema_version": VERSION, "type": "stage_delivery", "run_id": run["id"],
            "step_id": identity(stage), "stage": stage, "input_artifact_id": input_id,
            "originals": [{"artifact_id": original_id, "kind": "response", "sha256": digest(original)}],
            "execution": {"kind": "model", "call_state": "completed", "local_state": "ended",
                          "local_ended_at": AT, "request_dispatched": True, "finish_reason": reason,
                          "error": None, "retry_allowed": False, "retry_reason": "completed"},
            **{k: received[k] for k in ("parse", "delivery", "retained_units", "missing_units",
                                        "invalid_units", "quality", "use")},
        }
        valid = validate_sources(receipt, {original_id: original}).model_dump(mode="json")
        return received, {"artifact_id": store(stage + "/receipt", valid)}

    store("context", owner.model_dump(mode="json"))
    initial, receipt = admit(
        "C3.initial", prepared, encode(json.loads(raw)["analysis"]),
        lambda text, payload, rid, **kwargs: c3.receive(text, payload, owner, {}, rid, **kwargs),
    )
    store("initial", {"stage": "C3_initial", "analysis": initial["analysis"],
                      "basis": {"stage_delivery": receipt, "citation_review": initial["quality"]}})
    qid = next(q.id for q in owner.questions if q.id != "coverage")
    query = {**prepared, "case_boundary": {**prepared["case_boundary"], "question_id": qid}}
    decision = {"action": "answer", "binding_id": None, "reason": "信息不足",
                "answer": {"state": "unresolved", "text": "待核实", "support_ids": [],
                           "counter_ids": [], "alternatives": [], "limitations": ["待补充材料"]}}
    review, receipt = admit("C4.deep", query, encode(decision), deep.receive)
    assert review["decision"] is not None
    store("deep", {"type": "deep_summary", "question_id": qid, "answer": decision["answer"],
                   "iterations": [{"stage_delivery": receipt}]})
    final, receipt = admit(
        "C6", prepared, scenario(raw, "analysis-only")[0],
        lambda text, payload, rid, **kwargs: c6.receive(text, payload, owner, comparison, rid, **kwargs),
        reason="length",
    )
    assert final["delivery"]["state"] == "partial"
    store("final", {"type": "delivery_report", "retained_output": final["retained_output"],
                    "stage_delivery": receipt, "citation_review": final["quality"]})
    return {"runs": [run], "run_members": [{"alert_id": aid} for aid in owner.alerts],
            "alert_materials": materials(), "artifacts": records}
