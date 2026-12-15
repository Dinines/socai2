"""Project a single exported Case's committed memory without opening a database."""

import asyncio
import sys
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5


def _affected(state, ids):
    return [q.model_dump(mode="json") for q in state.questions if q.question_id in ids]


def _followups(artifacts, case):
    """Show saved comparisons only when the original and child records agree."""
    from app.socai2.baseline_store import digest, encoded
    from app.socai2.investigation_answer_contracts import (
        REQUEST_SCHEMA,
        RESPONSE_SCHEMA,
        REVIEW_SCHEMA,
        FollowupChange,
        QuestionReview,
    )
    from app.socai2.investigation_answer_review import PRIOR_DIRECTION
    from app.socai2.investigation_answer_store import (
        KINDS,
        analysis_id_for,
        artifact_id,
        followup_id_for,
    )

    index = {}
    for row in artifacts:
        key = row.get("id")
        if isinstance(key, str):
            index[key] = row if key not in index else None

    def part(identity, schema):
        row = index[str(artifact_id(identity, schema))]
        body = row["content_json"]
        if (
            row["case_id"] != case["id"] or row["tenant_id"] != case["tenant_id"]
            or row["schema_version"] != schema or row["kind"] != KINDS[schema]
            or any(row.get(k) is not None for k in ("run_id", "step_id", "incident_id", "alert_id", "blob_ref"))
            or row["material_state"] != "complete" or body["analysis_id"] != str(identity)
            or row["sha256"] != digest(body) or row["size_bytes"] != len(encoded(body))
        ):
            raise ValueError("Invalid analysis artifact")
        return body

    result = {}
    for row in artifacts:
        claim = row.get("content_json")
        if row.get("schema_version") != REQUEST_SCHEMA or not isinstance(claim, dict) or not claim.get("parent_analysis_id"):
            continue
        try:
            case_id = UUID(case["id"])
            parent = analysis_id_for(case_id, UUID(claim["prepared_artifact_id"]))
            child = followup_id_for(case_id, parent)
            if str(parent) != claim["parent_analysis_id"] or str(child) != row["id"]:
                continue
            original = part(parent, REQUEST_SCHEMA)
            claim = part(child, REQUEST_SCHEMA)
            if any(original[k] != claim[k] for k in ("prepared_artifact_id", "run_id", "sequence", "mapping")):
                continue
            for identity in (parent, child):
                part(identity, RESPONSE_SCHEMA)
            prior, review = part(parent, REVIEW_SCHEMA), part(child, REVIEW_SCHEMA)
            before = {q["question"]: QuestionReview.model_validate(q) for q in prior["questions"]}
            after = {q["question"]: QuestionReview.model_validate(q) for q in review["questions"]}
            groups = {}
            for raw in review["changes"]:
                item = FollowupChange.model_validate(raw)
                key = item.question
                old, new = before[key], after[key]
                field = claim["mapping"][item.ref]
                if (
                    (old.question_id, old.version) != (new.question_id, new.version)
                    or f"{item.issue}:{item.ref}" not in old.issues
                    or field["question"] != key
                    or not isinstance(field["path"], str)
                    or any(c and c.ref != item.ref for c in (item.before, item.after))
                    or (item.status in ("checked", "disputed") and not item.after)
                ):
                    raise ValueError("Invalid follow-up comparison")
                directions = sorted({PRIOR_DIRECTION[u] for u in field["uses"] if u in PRIOR_DIRECTION})
                groups.setdefault(key, []).append({
                    **item.model_dump(mode="json"), "prior": directions, "path": field["path"]
                })
            for key, entries in groups.items():
                question = after[key]
                result.setdefault(str(question.question_id), []).append({
                    "version": question.version,
                    "status": question.status,
                    "freshness": review.get("freshness"),
                    "original": str(artifact_id(parent, REVIEW_SCHEMA)),
                    "review": str(artifact_id(child, REVIEW_SCHEMA)),
                    "changes": entries,
                })
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            # An incomplete supplement must not invalidate the case memory.
            continue
    return result


def _offline_review(record, result, reviews):
    """A separately saved comparison cannot change the original refresh receipt."""
    from app.socai2.investigation_hindsight_contracts import (
        HistoricalComparison,
        MemoryRefreshReceipt,
    )

    if not result or not isinstance(reviews, dict):
        return None
    entry = reviews.get(str(record.refresh_id))
    if not isinstance(entry, dict) or entry.get("result_sha256") != result["sha256"]:
        return None
    try:
        receipt = MemoryRefreshReceipt.model_validate(entry["receipt"])
        if receipt.model_copy(update={"status": record.receipt.status}) != record.receipt:
            return None
        issues = entry["issues"]
        if not isinstance(issues, list) or not all(isinstance(x, str) for x in issues):
            return None
        prior = entry["historical_comparison"]
        if prior is not None:
            prior = HistoricalComparison.model_validate(prior)
            if prior.answer_sequence >= record.sequence or not prior.directions.keys() <= record.projection.mapping.keys():
                return None
        return {"status": receipt.status, "issues": issues, "prior": prior}
    except (KeyError, TypeError, ValueError):
        return None


def _refreshes(artifacts, case, state, offline_reviews):
    """Decode the saved request/result pair, never infer a response from a request."""
    from app.socai2.baseline_store import StoreError
    from app.socai2.investigation_hindsight_contracts import (
        CLAIM_SCHEMA,
        RESULT_SCHEMA,
        sync_errors,
    )

    claims = [r for r in artifacts if r.get("schema_version") == CLAIM_SCHEMA]
    if not claims:
        return {}
    from app.socai2.investigation_hindsight_store import decode_refresh

    index = {}
    for row in artifacts:
        key = row.get("id")
        if isinstance(key, str):
            index[key] = row if key not in index else None

    tenant_id = UUID(case["tenant_id"])
    versions = {q.question_id: q.version for q in state.questions}
    result = {}
    for row in claims:
        try:
            refresh_id = UUID(row["id"])
            result_id = str(uuid5(refresh_id, RESULT_SCHEMA))
            if index[str(refresh_id)] is not row or (result_id in index and index[result_id] is None):
                continue
            record = decode_refresh(tenant_id, state.case_id, refresh_id, row, index.get(result_id))
            if record.version > versions[record.question_id] or record.sequence > state.sequence:
                continue
            reply = record.reply
            counts = None
            if reply and reply.execution == "returned" and not sync_errors(record.plan, reply):
                current, previous = reply.units.keys(), record.previous_units.keys()
                counts = {
                    "reused": len(current & previous),
                    "added": len(current - previous),
                    "retired": len(reply.retired),
                }
            item = {
                **record.receipt.model_dump(mode="json"),
                "ordinal": record.ordinal,
                "version": record.version,
                "verification": record.review.status if record.review else None,
                "calls": reply.usage.model_calls if reply else None,
                "limit": record.limits.max_model_calls,
                "embeddings": reply.usage.embedding_calls if reply else None,
                "structured": record.projection.response_schema is not None,
                "has_output": bool(reply and reply.structured_output is not None),
                "issues": record.issues,
                "content": reply.content if reply else None,
                "result_id": result_id if reply else None,
                "counts": counts,
            }
            item["offline"] = _offline_review(record, index.get(result_id), offline_reviews)
            prior = item["offline"]["prior"] if item["offline"] else record.historical_comparison
            if prior:
                item["prior"] = prior.model_dump(mode="json")
                output = reply.structured_output if reply else None
                question = output.get("q1") if isinstance(output, dict) else None
                checks = question.get("checks") if isinstance(question, dict) else None
                if isinstance(checks, dict):
                    item["directions"] = {
                        ref: checks[ref]["direction"] for ref in prior.directions
                        if isinstance(checks.get(ref), dict) and isinstance(checks[ref].get("direction"), str)
                    }
            if item["offline"]:
                item["offline"].pop("prior")
            if record.projection.call_plan:
                item["subject"] = record.projection.subject
                item["fields"] = list(record.projection.mapping)
                item["call_plan"] = [step.model_dump(mode="json") for step in record.projection.call_plan]
                item["stages"] = reply.usage.stages if reply else None
            result.setdefault(str(record.question_id), []).append(item)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, StoreError):
            # A damaged or unrelated refresh must never hide the committed memory.
            continue
    for entries in result.values():
        entries.sort(key=lambda entry: entry["ordinal"])
    return result


def _batch_compression(claim, step, raw, fields):
    """Keep only the saved synthesis sizes and the fields of this question."""
    from app.socai2.investigation_memory_contracts import BoundField
    from app.socai2.investigation_summary_contracts import SynthesisCompression

    try:
        saved = SynthesisCompression.model_validate(raw)
        if set(saved.refs) != set(step.field_refs) or set(saved.refs) != set(fields):
            return None
        bindings = {}
        for ref in saved.refs:
            source = claim.plan.mapping[ref]
            if source["question"] != step.question or source["packet_number"] not in step.packet_numbers:
                return None
            field = BoundField.model_validate({key: source[key] for key in BoundField.model_fields})
            bindings[ref] = field.model_dump(mode="json")
    except (KeyError, TypeError, ValueError):
        # A broken optional index must not suppress the recorded checks.
        return None
    return {**saved.model_dump(mode="json"), "bindings": bindings, "prepared_id": str(claim.prepared_artifact_id)}


def _batch_steps(record, steps, attempts, decisions):
    """Only project the plan, saved checks, and artifact links for this question."""
    from app.socai2.investigation_answer_review import PRIOR_DIRECTION

    entries, fields = [], {}
    for step in steps:
        entry = step.model_dump(mode="json")
        if step.phase != "synthesis":
            for ref in step.field_refs:
                source = record.claim.plan.mapping[ref]
                if (ref in fields or source["question"] != step.question
                        or source["packet_number"] != step.packet_numbers[0]
                        or not isinstance(source["path"], str) or not isinstance(source["uses"], list)):
                    raise ValueError("Inconsistent packet binding")
                fields[ref] = {
                    "packet": source["packet_number"],
                    "path": source["path"],
                    "prior": sorted({PRIOR_DIRECTION[u] for u in source["uses"] if u in PRIOR_DIRECTION}),
                }
        attempt = attempts.get(step.number)
        entry.update(execution="not_recorded", request_id=None, response_id=None, review=None)
        decision = decisions.get(step.number)
        if decision:
            entry["decision"] = decision.reason
        if decision and decision.reuse:
            # Check refs in this review are already bound to the current packet.
            # Keep the original response separate from this round's requests.
            entry["execution"] = "reused"
            entry["reuse"] = decision.reuse.model_dump(mode="json", exclude={"review"})
            entry["review"] = decision.reuse.review.model_dump(mode="json", exclude={"answer"})
        elif attempt:
            entry["request_id"] = str(attempt.request_id)
            entry["response_id"] = str(attempt.response_id) if attempt.response_id else None
            execution = (attempt.response or {}).get("execution")
            entry["execution"] = execution if execution in ("returned", "failed", "not_sent") else "unknown"
            if step.phase == "synthesis" and attempt.request.get("compression") is not None:
                entry["compression"] = _batch_compression(record.claim, step, attempt.request["compression"], fields)
                if entry["compression"]:
                    entry["compression"]["directions"] = {
                        check["ref"]: check["direction"]
                        for previous in entries if previous["phase"] == "packet"
                        and previous["review"] and not previous["review"]["issues"]
                        for check in previous["review"]["checks"]
                        if check["ref"] in previous["field_refs"]
                    }
            if attempt.review:
                review = attempt.review.model_dump(mode="json", exclude={"answer"})
                if step.phase == "whole" and not review["checks"] and attempt.review.answer:
                    review["checks"] = [c.model_dump(mode="json") for c in attempt.review.answer.checks]
                entry["review"] = review
        entries.append(entry)
    return entries, fields


def _batches(artifacts, case, state):
    from app.socai2.baseline_store import StoreError
    from app.socai2.investigation_batch_contracts import CLAIM_SCHEMA, RESULT_SCHEMA

    claims = [row for row in artifacts if row.get("schema_version") == CLAIM_SCHEMA]
    if not claims:
        return {}
    from app.socai2.investigation_batch_store import decode_batches

    tenant = UUID(case["tenant_id"])
    versions = {q.question_id: q.version for q in state.questions}
    result = {}
    for row in claims:
        try:
            record = decode_batches(tenant, state.case_id, row, artifacts)
            claim = record.claim
            if claim.sequence > state.sequence:
                continue
            groups = {}
            for step in sorted(claim.plan.steps, key=lambda s: s.number):
                groups.setdefault(step.question_id, []).append(step)
            attempts = {a.step_number: a for a in record.attempts}
            reviews = {q.question_id: q for q in record.questions}
            continuation = claim.continuation
            decisions = {d.step_number: d for d in continuation.decisions} if continuation else {}
            by_question = {}
            for qid, steps in groups.items():
                if steps[0].version > versions[qid]:
                    continue
                final = reviews.get(qid)
                entries, fields = _batch_steps(record, steps, attempts, decisions)
                by_question[str(qid)] = {
                    "version": steps[0].version,
                    "run_id": str(claim.run_id),
                    "sequence": claim.sequence,
                    "started_at": claim.started_at.isoformat(),
                    "plan_id": str(claim.analysis_id),
                    "prepared_id": str(claim.prepared_artifact_id),
                    "result_id": str(uuid5(claim.analysis_id, RESULT_SCHEMA)) if record.completed_at else None,
                    "freshness": record.receipt.freshness,
                    "delivery": record.receipt.delivery,
                    "issues": record.issues,
                    "steps": entries,
                    "fields": fields,
                    "final": final.model_dump(mode="json") if final else None,
                }
                if continuation and any("decision" in entry for entry in entries):
                    by_question[str(qid)]["continuation"] = continuation.model_dump(
                        mode="json", exclude={"decisions"}
                    )
            for qid, item in by_question.items():
                result.setdefault(qid, []).append(item)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, StoreError):
            # An invalid supplemental analysis must not replace the committed memory.
            continue
    for items in result.values():
        items.sort(key=lambda item: item["started_at"], reverse=True)
    return result


def _first_receipt(data, case, question_id):
    """Match the same case, operation and case target as the native receipt reader."""
    from app.socai2.investigation_first_check import BOUND

    events = [
        row for row in data.get("activities", [])
        if row.get("action") == BOUND and row.get("operation_id") == str(question_id)
        and row.get("subject_case_id") == case["id"]
    ]
    if not events:
        return None
    event, = events
    target, = [
        row for row in data["activity_targets"]
        if row["activity_id"] == event["id"] and row.get("case_id") == case["id"]
    ]
    if (event["tenant_id"] != case["tenant_id"] or target["tenant_id"] != case["tenant_id"]
            or target["result_state"] != "succeeded"):
        raise ValueError("Invalid first scope receipt")
    receipt = target["after_value"]["operation_receipt"]
    if type(receipt["sequence"]) is not int or receipt["sequence"] < 1:
        raise ValueError("Invalid first scope sequence")
    return receipt


def _first_context(data, case, rid):
    """Follow only the original Run's input manifest. Never use the current Case scope."""
    from app.socai2 import baseline_context as c1
    from app.socai2.baseline_store import digest
    from app.socai2.case_query_snapshot import roles, source
    from app.socai2.investigation_continuations import _catalog_alerts
    from app.socai2.investigation_first_check import read_first_check
    from app.socai2.investigation_recheck import material_digest

    def belongs(row):
        return row["tenant_id"] == case["tenant_id"] and row.get("case_id") == case["id"]

    def content(row):
        value = row["content_json"]
        if (not isinstance(value, dict) or row["material_state"] != "complete"
                or row.get("blob_ref") is not None or digest(value) != row["sha256"]):
            raise ValueError("Invalid frozen input")
        return value

    run, = [r for r in data["runs"] if r["id"] == str(rid) and belongs(r) and r["kind"] == "baseline"]
    rows = [a for a in data["artifacts"] if a.get("run_id") == str(rid) and belongs(a)]
    manifest, = [a for a in rows if a["id"] == run["input_artifact_id"] and a["kind"] == "input_snapshot"]
    inputs = content(manifest)
    if inputs["projection_version"] != c1.PROJECTION:
        raise ValueError("Invalid frozen input manifest")
    sources = {str(UUID(str(s["id"]))) for s in inputs["source_materials"] if s["type"] == "artifact"}
    row, = [a for a in rows if a["id"] in sources and a["kind"] == "source_snapshot"
            and a["schema_version"] == c1.SCHEMA]
    context = c1.Context.model_validate(content(row))
    frozen = context.model_dump(mode="json")
    source(frozen)
    if context.query_receipts_version is not None and any(
        context.citation_roles.get(path) != role for path, role in roles(frozen).items()
    ):
        raise ValueError("Invalid frozen query roles")
    plan = read_first_check(context)
    alerts = _catalog_alerts(context)
    if (str(context.case_id) != case["id"] or not plan or plan.run_id != rid
            or context.case["scope_revision"] != run["scope_revision"]
            or plan.material_digest != material_digest((key, a.material_id) for key, a in alerts.items())):
        raise ValueError("Invalid frozen first check")
    return UUID(row["id"]), context


def _check_first_proof(answer, contexts):
    """The signed task, attempt and material pointers must agree with the restored plan."""
    proof = answer.confirmation.first_check if answer.confirmation else None
    if proof is None or proof.source_run_id is not None:
        return
    from app.socai2.investigation_first_check import read_first_check

    _, context = contexts[proof.run_id]
    plan = read_first_check(context)
    if (proof.task_id != plan.task_id or proof.attempt_id != plan.attempt_id
            or proof.scope_revision != context.case["scope_revision"]
            or proof.material_digest != plan.material_digest):
        raise ValueError("Mismatched first check confirmation")


def memory_view(data: dict, *, offline_reviews=None) -> dict | None:
    """Return the last state and a before/after pair for each saved change."""
    # Old exports must still render without the V2 application or its dependencies.
    artifacts = data.get("artifacts", []) if isinstance(data, dict) else None
    if not isinstance(artifacts, list) or not all(
        isinstance(r, dict) for r in artifacts
    ):
        raise ValueError("Invalid exported artifact list")
    rows = [
        r
        for r in artifacts
        if r.get("schema_version") == "socai2.investigation-memory.v1"
    ]
    if not rows:
        return None

    api = str(Path(__file__).resolve().parents[2] / "services/api")
    if api not in sys.path:
        sys.path.insert(0, api)
    from app.socai2.baseline_store import StoreError
    from app.socai2.investigation_memory import apply_change
    from app.socai2.investigation_memory_contracts import (
        AnswerVersion,
        CaseMemory,
        QuestionOpened,
    )
    from app.socai2.investigation_memory_store import _decode
    from app.socai2.investigation_war_room import WarRoomProjection

    try:
        cases = data["cases"]
        if not isinstance(cases, list) or len(cases) != 1:
            raise ValueError("Expected one exported Case")
        case = cases[0]
        tenant_id = UUID(case["tenant_id"])
        state = CaseMemory(case_id=UUID(case["id"]))
        changes = {}
        for row in rows:
            artifact_id = UUID(row["id"])
            if (
                artifact_id in changes
                or UUID(row["tenant_id"]) != tenant_id
                or UUID(row["case_id"]) != state.case_id
                or row["kind"] != "source_snapshot"
                or row.get("run_id") is not None
                or row.get("step_id") is not None
                or row.get("alert_id") is not None
                or row.get("incident_id") is not None
            ):
                raise ValueError("Invalid memory artifact scope")
            # JSON exports encode the two typed columns compared by _decode as strings.
            actor = row["created_by"]
            changes[artifact_id] = _decode(
                {
                    **row,
                    "created_by": UUID(actor) if actor is not None else None,
                    "captured_at": datetime.fromisoformat(row["captured_at"]),
                }
            )

        history = []
        room = WarRoomProjection()
        scopes, contexts = {}, {}
        for identity, change in sorted(
            changes.items(), key=lambda pair: pair[1].payload.sequence
        ):
            affected = set(change.affected_question_ids)
            before = _affected(state, affected)
            apply_change(state, change)
            # Match read_memory: registration can precede the first C1 by several
            # changes. Earlier snapshots must retain the unbound question.
            event = change.payload
            if isinstance(event, AnswerVersion):
                _check_first_proof(event, contexts)
            if isinstance(event, QuestionOpened) and event.source_kind != "catalog":
                receipt = _first_receipt(data, case, event.question_id)
                if receipt is not None:
                    if receipt["sequence"] < state.sequence:
                        raise ValueError("Scope predates registration")
                    scopes.setdefault(receipt["sequence"], []).append((event.question_id, receipt))
            for qid, receipt in scopes.pop(state.sequence, ()):
                from app.socai2.investigation_first_check import restore_manual_scope

                rid = UUID(receipt["run_id"])
                if rid not in contexts:
                    contexts[rid] = _first_context(data, case, rid)
                # The validated cache is complete. There is no live store fallback.
                asyncio.run(restore_manual_scope(None, state, qid, receipt, contexts))
            room.observe(state, change)
            payload = change.payload.model_dump(mode="json")
            history.append(
                {
                    "sequence": payload["sequence"],
                    "kind": payload["kind"],
                    "recorded_at": payload["recorded_at"],
                    "artifact_id": str(identity),
                    "affected_question_ids": [
                        str(q) for q in change.affected_question_ids
                    ],
                    "before": before,
                    "after": _affected(state, affected),
                    "payload": payload,
                }
            )
        view = {**state.model_dump(mode="json"), "changes": history,
                "war_room": room.finish(state).model_dump(mode="json")}
        if any(isinstance(r.get("content_json"), dict) and r["content_json"].get("parent_analysis_id") for r in artifacts):
            followups = _followups(artifacts, case)
            if followups:
                view["followups"] = followups
        refreshes = _refreshes(artifacts, case, state, offline_reviews)
        if refreshes:
            view["refreshes"] = refreshes
        batches = _batches(artifacts, case, state)
        if batches:
            view["batches"] = batches
        return view
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, StoreError):
        raise ValueError("Invalid investigation memory history") from None
