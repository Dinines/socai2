"""Use the same verified field in C3 and C6 without conflating its retrievals."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2.baseline_context import reference
from app.socai2.baseline_store import StoreError, digest
from app.socai2.case_c3_passages import VERSION, select_passages
from app.socai2.case_group_sources import group_context
from app.socai2.case_group_synthesis import _check_citations
from app.socai2.case_history_references import project_history
from app.socai2.incident_model_boundary import query_record_identity


def selected(stage):
    subject, other, frozen = (str(uuid4()) for _ in range(3))
    context = SimpleNamespace(alerts={}, citation_roles={})
    sources, rows = {}, []
    for i, aid in enumerate((subject, other)):
        item = {"alert_id": subject, "score": 0}
        record = {"id": subject, "triage": item, "revision": 1}
        raw = {"record_id": subject, "record": record, "object_key": str(uuid4())}
        body = {"tool_name": "history", "rows": [raw]}
        query = {"alert_id": aid, "id": str(uuid4()), "content_json": body, "sha256": digest(body)}
        context.alerts[aid] = SimpleNamespace(queries=[query])
        path = f"$.alerts.{aid}.queries.0.content_json.rows.0.record.triage"
        context.citation_roles[path] = "prior_analysis"
        ref = reference("artifact", frozen, "prior_analysis", path)
        at = "$.rows.0.record.triage"
        sid = f"S{i}"
        role = {"ref": ref, "alert_ids": [subject], "record_alert_ids": [subject],
                "query_alert_ids": [aid], "membership_basis": "history_record_identity",
                "query_record_identity": query_record_identity(body, at)}
        sources[sid] = {**role, "visible_value_sha256": digest(item)}
        rows.append({"id": sid, "block": "query", **role, "value": dict(item)})
        if stage == "C3":
            rows[-1].update(original_value=dict(item), original_reference=reference(
                "artifact", query["id"], "prior_analysis", at))
    heading, line = "[历史判断]", "[S0,S1] 已有判断"
    content = heading + "\n" + line
    parts = [{"kind": "heading", "length": len(heading)},
             {"kind": "source", "heading": 0, "ids": list(sources), "length": len(line)}]
    messages = [{"role": "system", "content": "核对原题"}, {"role": "user", "content": content}]
    activity = {"members": {a: {"partition": None, "object_key": None} for a in context.alerts}}
    data = {"messages": messages, "records": rows, "required": [], "activity": activity}
    boundary = {"member_aliases": {subject: "A", other: "B"}}
    call = {"source_map": sources, "case_group_data": data, "case_boundary": boundary, "messages": messages,
            "coverage": {subject: {"included": 2}, other: {"included": 0}}}
    if stage == "C3":
        boundary["c3_passages"] = {"version": VERSION, "parts": parts, "body_sha256": digest(content)}
    else:
        data["passages"] = list(zip(parts, (heading, line), strict=True))
        call["followup_boundary"] = {"records": rows, "presentation": {"groups": [list(sources)]}}
    return call, context


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_original_history_scope_survives_projection_and_only_the_shown_id_can_be_cited(stage):
    call, context = selected(stage)
    original = deepcopy(call)
    ledger = call["case_group_data"]["records"]
    project_history(stage, call, context)
    assert ledger == original["case_group_data"]["records"]
    assert call["messages"][1]["content"] == "[历史判断]\n[S0] 已有判断"
    assert set(call["source_map"]) == {"S0"}
    src = call["source_map"]["S0"]
    assert {k: v for k, v in src.items() if k != "history_positions"} == original["source_map"]["S0"]
    assert call["coverage"][src["alert_ids"][0]]["included"] == 1
    for i, location in enumerate(src["history_positions"]):
        old = original["source_map"][location["id"]]
        assert location["source_path"] == old["ref"]["source_path"]
        assert location["query_alert_ids"] == old["query_alert_ids"] == [list(context.alerts)[i]]
        assert old["record_alert_ids"] == src["alert_ids"]
    assert len(src["history_positions"]) == 2
    assert src["query_alert_ids"] != ledger[1]["query_alert_ids"]
    ctx = group_context(stage, call)
    _check_citations({"source_ids": ["S0"]}, ctx["source_map"])
    with pytest.raises(StoreError) as err:
        _check_citations({"source_ids": ["S1"]}, ctx["source_map"])
    assert err.value.code == "case_group_unseen_source"
    if stage == "C3":
        _, completion = select_passages(call, call["messages"], {}, ["questions"])
        assert completion == call["source_map"]
    else:
        assert call["followup_boundary"]["records"] == ledger
        assert call["followup_boundary"]["presentation"]["groups"] == [["S0"]]


@pytest.mark.parametrize("issue", ["issuer", "role", "visible", "original", "version", "subject", "scope",
                                  "required", "prior", "object", "path", "opposite", "parent", "object_match"])
def test_equal_rendering_alone_never_justifies_suppressing_a_number(issue):
    call, context = selected("C3")
    data = call["case_group_data"]
    part = call["case_boundary"]["c3_passages"]["parts"][1]
    row = data["records"][1]
    source = call["source_map"]["S1"]
    if issue == "issuer":
        source["query_alert_ids"] = row["alert_ids"]
    elif issue == "role":
        row["ref"]["role"] = "observation"
    elif issue == "visible":
        row["value"]["score"] = False
        source["visible_value_sha256"] = digest(row["value"])
    elif issue == "original":
        row["original_value"]["score"] = False
    elif issue == "version":
        q = context.alerts[row["query_alert_ids"][0]].queries[0]
        q["content_json"]["rows"][0]["record"]["revision"] += 1
        q["sha256"] = digest(q["content_json"])
        identity = query_record_identity(q["content_json"], "$.rows.0.record.triage")
        source["query_record_identity"] = row["query_record_identity"] = identity
    elif issue == "subject":
        row["alert_ids"] = source["alert_ids"] = row["query_alert_ids"]
    elif issue == "scope":
        row["original_scope"] = {"alert_ids": list(context.alerts)}
    elif issue == "required":
        data["required"].append(row["ref"])
    elif issue == "prior":
        part["requires"] = [row["id"]]
    elif issue == "object":
        row["ref"]["row_keys"] = ["one"]
    elif issue == "path":
        row["ref"]["source_path"] += ".child"
    elif issue == "opposite":
        data["records"][0]["prior_reference_resolution"] = {"visible": {"counterevidence": [row["id"]]}}
    elif issue == "object_match":
        data["required"].append({**row["original_reference"], "source_path": "$.rows.0.object_key"})
    elif issue == "parent":
        data["required"].append(row["original_reference"])
    original = deepcopy(call)
    project_history("C3", call, context)
    assert call == original


def test_followup_dependency_preserves_the_original_c6_lookup():
    call, context = selected("C6")
    call["followup_boundary"]["dependencies"] = [{"visible_id": "S1", "path": ["support_ids"]}]
    original = deepcopy(call)
    project_history("C6", call, context)
    assert call == original
