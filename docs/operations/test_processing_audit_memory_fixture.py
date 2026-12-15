"""Build a minimal, in-memory Case history for the local audit page."""

from read_processing_audit_20261106 import digest, encoded
from test_processing_audit_memory_data import artifact, uid


def snapshot():
    case = {"id": uid(), "tenant_id": uid()}
    actor, incident, first, second = uid(), uid(), uid(), uid()
    initial = {"alert_id": uid(), "material_id": uid(), "revision": 1}
    incoming = {"alert_id": uid(), "material_id": uid(), "revision": 1}
    new = {**initial, "material_id": uid(), "revision": 2}
    field = {"role": "observation", "path": "/raw_json/field"}
    old, replacement, added = ({**field, **row} for row in (initial, new, incoming))
    scope = {
        "kind": "whole_case", "alert_ids": [initial["alert_id"]], "object_keys": [],
        "window_start": None, "window_end": None, "limitations": [],
    }
    artifacts = []

    def save(affected, kind, *, by=actor, **values):
        payload = {"kind": kind, **values}
        row = artifact(case, len(artifacts) + 1, affected, payload, by)
        if kind in {"material_revision", "incident_inflow"}:
            # The system records dependency tracking explicitly on new changes.
            row["content_json"]["dependency_policy"] = "until_review"
            body = encoded(row["content_json"])
            row.update(size_bytes=len(body), sha256=digest(body))
        artifacts.append(row)
        return len(artifacts)

    save([], "incident_inflow", incident_id=incident, operation_key=uid(),
         scope_revision=1, added=[initial])
    for index, question in enumerate((first, second)):
        save([question], "opened", question_id=question, question_key=f"question_{index}",
             run_id=uid(), context_artifact_id=uid(), source_path="$.questions[0]",
             text=f"text_{index}", scope=scope, evidence_requirements=["field"],
             proposition="proposition", next_step="next_step")

    answer = {"answer": "answer", "change_reason": "change_reason", "verdict": "supported",
              "next_step": None, "gaps": [], "previous_sequence": None, "counter": []}
    previous = save([first], "answered", question_id=first, **answer,
                    support=[old, {**old, "path": "/raw_json/other"}])
    corrected = {"material_id": initial["material_id"], "path": "/raw_json/corrected"}
    save([second], "answered", question_id=second, **answer, support=[{**old, **corrected}])
    save([second], "corrected", field=corrected, reason="correction_reason")
    revision = save([first], "material_revision", by=None, service_name="service_name",
                    service_version="service_version", changes=[{
                        "previous": old, "material_id": new["material_id"],
                        "revision": new["revision"], "reason": "changed",
                    }])
    inflow = save([first, second], "incident_inflow", incident_id=incident,
                  operation_key=uid(), scope_revision=2, added=[incoming])
    versions = {m["alert_id"]: m["material_id"] for m in (new, incoming)}
    review = {
        "run_id": uid(), "context_artifact_id": uid(), "target_question_id": "target",
        "target_question_path": "/questions/0", "scope_revision": 2,
        "scope": {**scope, "alert_ids": list(versions)}, "material_digest": digest(encoded(versions)),
        "checks": [{"inflow_sequence": inflow, "alert_id": incoming["alert_id"],
                    "field": added, "finding": "counter", "reason": "inflow_reason"}],
        "replacements": [{"revision_sequence": revision, "previous": old,
                          "field": replacement, "finding": "support", "reason": "replacement_reason"}],
    }
    save([first], "answered", question_id=first, recheck=review, support=[replacement],
         **{**answer, "previous_sequence": previous, "answer": "recheck_answer", "counter": [added]})
    save([first], "assigned", question_id=first, assignee_id=uid())
    return {"cases": [case], "runs": [], "run_steps": [], "artifacts": artifacts}
