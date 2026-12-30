"""Project one adopted final diagnosis, independently of how its batches were built."""

from collections import defaultdict
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from .baseline_model_view import blocked
from .baseline_semantics import material_projection
from .baseline_store import StoreError, digest, encoded
from .incident_delivery import IncidentDelivery
from .incident_inputs import SELECTION_VERSION
from .response_advice import AdviceContext, Candidate, Evidence, Text
from .response_advice_generation import AdviceProjection
from .response_advice_sources import ResolvedSource
from .stage_inputs import VERSION
from .stage_results import D, F, I, R

_TEXT = TypeAdapter(Text)
_SIGNALS = {"process_name": "进程名", "action": "活动"}
_TIME = {"activity_time": "活动时间", "activity_start_time": "开始时间", "activity_end_time": "结束时间"}
_FIELDS = {**_SIGNALS, **_TIME, "device_name": "设备名"}


def _check(valid):
    if not valid:
        raise StoreError("advice_projection_mismatch", 422)


async def _read(store, source, verdict):
    # Both execution paths publish the same final record. A batch plan, model
    # answer or member triage is never a substitute for this publication.
    row = await store.one(
        select(
            D.c.summary,
            D.c.diagnosis,
            D.c.open_questions,
            D.c.source_fingerprint,
            R.c.delivery_state,
            F.c.content_json,
            F.c.sha256,
            F.c.size_bytes,
        )
        .select_from(
            I.join(D, I.c.latest_diagnosis_id == D.c.id)
            .join(R, D.c.source_run_id == R.c.id)
            .join(F, R.c.input_artifact_id == F.c.id)
        )
        .where(
            *store.where(I, I.c.id == source.subject_id),
            *store.where(
                D,
                D.c.incident_id == source.subject_id,
                D.c.id == source.result_id,
                D.c.revision == source.diagnosis_revision,
                D.c.state == "completed",
                D.c.business_verdict == verdict,
                D.c.input_artifact_id == F.c.id,
            ),
            *store.where(
                R,
                R.c.incident_id == source.subject_id,
                R.c.id == source.run_id,
                R.c.kind == "incident_diagnosis",
                R.c.state == "completed",
            ),
            *store.where(
                F,
                F.c.incident_id == source.subject_id,
                F.c.run_id == source.run_id,
                F.c.kind == "input_snapshot",
                F.c.schema_version == VERSION,
                F.c.material_state == "complete",
                F.c.blob_ref.is_(None),
            ),
        )
    )
    _check(row is not None)
    snapshot, diagnosis = row["content_json"], row["diagnosis"]
    _check(
        isinstance(diagnosis, dict)
        and diagnosis.get("validation_state") == "accepted"
        and isinstance(snapshot, dict)
        and snapshot.get("kind") == "incident_diagnosis"
        and snapshot.get("version") == VERSION
        and digest(snapshot) == row["sha256"] == row["source_fingerprint"]
        and len(encoded(snapshot)) == row["size_bytes"]
    )
    return row


def _coverage(snapshot, delivery, tenant_id, incident_id):
    parent = snapshot["parent"]
    _check(parent["id"] == incident_id and parent["tenant_id"] == tenant_id)
    members = {}
    for member in snapshot["members"]:
        alert, link, material = member["alert"], member["membership"], member["material"]
        aid = alert["id"]
        _check(
            aid == str(UUID(aid))
            and aid not in members
            and alert["tenant_id"] == link["tenant_id"] == tenant_id
            and link["incident_id"] == incident_id
            and link["alert_id"] == aid
        )
        if material is not None:
            _check(
                material["tenant_id"] == tenant_id
                and material["alert_id"] == aid
                and material["id"] == alert["latest_material_id"] == str(UUID(material["id"]))
            )
        members[aid] = material

    coverage = delivery.member_coverage
    _check(members and coverage.expected_ids == list(members))
    # Unresolved is a business question about a reviewed member. It is not
    # equivalent to a missing analysis or a member outside the selected input.
    partition = coverage.analyzed_ids + coverage.not_reviewed_ids + coverage.missing_ids
    pending = delivery.review_items.unresolved_member_ids
    _check(
        len(partition) == len(members)
        and set(partition) == members.keys()
        and len(set(pending)) == len(pending)
        and set(pending) <= set(coverage.analyzed_ids)
    )
    omitted = 0
    if "input_selection" in snapshot or "selection_version" in snapshot:
        selection = snapshot["input_selection"]
        omitted = selection["omitted_count"]
        _check(
            snapshot["selection_version"] == SELECTION_VERSION
            and set(selection["selected_alert_ids"]) == members.keys()
            and len(selection["selected_alert_ids"]) == selection["selected_count"] == len(members)
            and type(omitted) is int
            and omitted >= 0
            and selection["total_member_count"] == omitted + len(members)
        )
    return members, omitted


def _observations(material, member, gaps):
    if not material or material["material_state"] != "complete":
        return {}
    selected = {}
    for field in material_projection(material)["fields"]:
        name = field["name"]
        if name not in _FIELDS or field["transform"] != "identity":
            continue
        if field["conflict"]:
            gaps.append(f"{member} 的{_FIELDS[name]}有冲突，需核对原记录。")
            continue
        value = field["value"]
        if name in _TIME:
            value = f"{_TIME[name]} ({field['unit']}) {value}"
        elif not isinstance(value, str):
            continue
        selected.setdefault(name, (f"alert_material:{material['id']}:{field['source_path']}", value))
    return selected


async def project_incident(store, resolved: ResolvedSource) -> AdviceProjection:
    source = resolved.source
    _check(resolved.state == "current" and source is not None and source.subject_type == "incident")
    row = await _read(store, source, resolved.verdict)
    diagnosis = row["diagnosis"]
    try:
        delivery = IncidentDelivery.model_validate(diagnosis["delivery_assessment"])
        _check(delivery.state == row["delivery_state"] and delivery.state in ("complete", "partial"))
        members, omitted = _coverage(
            row["content_json"], delivery, str(store.tenant_id), str(source.subject_id)
        )
        return _project(resolved, row, delivery, members, omitted)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise StoreError("advice_projection_mismatch", 422) from None


def _project(resolved, row, delivery, members, omitted):
    source = resolved.source
    diagnosis = row["diagnosis"]
    base = f"incident_diagnosis:{source.result_id}:$"
    coverage = delivery.member_coverage
    analyzed = set(coverage.analyzed_ids)
    reviewed = tuple(a for a in members if a in analyzed)
    aliases = {aid: f"M{i}" for i, aid in enumerate(members, 1)}
    evidence, excerpts, targets, labels = {}, {}, {}, {}
    gaps = []

    def scope(ids):
        selected = set(ids)
        _check(selected and len(selected) == len(ids) and selected <= members.keys())
        return tuple(aid for aid in members if aid in selected)

    def cite(ref, role, value):
        try:
            text = _TEXT.validate_python(value)
        except ValidationError:
            text = None
        if text is None or blocked(text):
            gaps.append("部分依据无法按原文安全展示，需回查原件。")
            return None
        key = f"E{len(evidence) + 1}"
        evidence[key] = Evidence(ref=ref, role=role)
        excerpts[key] = text
        return key

    def target(kind, ref, title, owners, facts, refs, signals=()):
        key = f"T{len(targets) + 1}"
        targets[key] = Candidate(
            ref=ref,
            target_type=kind,
            facts=facts,
            confirmed=False,
            member_refs=tuple(UUID(aid) for aid in owners),
            evidence_ids=frozenset(refs),
            signal_ids=frozenset(signals),
        )
        labels[key] = title

    summary = _TEXT.validate_python(row["summary"])
    _check(not blocked(summary))
    conclusion = cite(f"{base}.diagnosis.conclusion", "prior_analysis", diagnosis["conclusion"])
    _check(conclusion)
    event_refs = [conclusion]
    if omitted:
        gaps.append(f"原轮未选入 {omitted} 个成员，建议不适用于未选入成员。")
    if delivery.state != "complete":
        gaps.append("原诊断仅部分交付。")
    if len(reviewed) != len(members):
        gaps.append(f"原轮选入 {len(members)} 个成员，实际分析 {len(reviewed)} 个。")

    # Scope each statement to exactly the members recorded by the final synthesis.
    # Normal per-member summaries are not a second set of event findings.
    exceptions = defaultdict(list)
    for path, items, field in (
        ("diagnosis.findings", diagnosis["findings"], "statement"),
        ("open_questions", row["open_questions"], "text"),
    ):
        for index, item in enumerate(items):
            owned = scope(item["scope"]["alert_ids"])
            if item["id"].startswith("member:"):
                _check(list(owned) == [item["id"].removeprefix("member:")])
                if owned[0] not in delivery.review_items.unresolved_member_ids:
                    continue
            if item["state"] in ("withdrawn", "answered"):
                continue
            alias = cite(f"{base}.{path}.{index}.{field}", "prior_analysis", item[field])
            if alias:
                if owned == reviewed:
                    event_refs.append(alias)
                else:
                    exceptions[owned].append(alias)
    for path, ids, status in (
        ("member_coverage.not_reviewed_ids", coverage.not_reviewed_ids, "未完成核查"),
        ("member_coverage.missing_ids", coverage.missing_ids, "缺少分析结果"),
        (
            "review_items.unresolved_member_ids",
            delivery.review_items.unresolved_member_ids,
            "已分析但仍有疑点",
        ),
    ):
        if ids:
            ref = cite(f"{base}.diagnosis.delivery_assessment.{path}", "prior_analysis", status)
            exceptions[scope(ids)].append(ref)

    observations = {aid: _observations(members[aid], aliases[aid], gaps) for aid in reviewed}
    if any(not _SIGNALS.keys() & obs.keys() for obs in observations.values()):
        gaps.append("部分已分析成员缺少可独立定位的结构化行为，需回查原记录。")
    signals = []
    investigate = resolved.verdict in ("malicious", "needs_review")
    if reviewed and investigate:
        for name, label in _SIGNALS.items():
            # A common signal must be present with the same value for every
            # member it names. No case folding, substring or time-window joins.
            fields = [obs[name] for obs in observations.values() if name in obs]
            if len(fields) != len(reviewed) or len({value for _, value in fields}) != 1:
                continue
            for aid, (ref, value) in zip(reviewed, fields, strict=True):
                key = cite(ref, "observation", f"{aliases[aid]} {label} {value}")
                if key:
                    signals.append(key)
            if len(signals) != len(reviewed):
                signals.clear()
            break
    for aid, obs in observations.items():
        when = next((obs[name] for name in _TIME if name in obs), None)
        if when:
            key = cite(when[0], "observation", f"{aliases[aid]} {when[1]}")
            if key:
                event_refs.append(key)
    facts = {"question"}
    if signals:
        facts.add("signal")
    if gaps or delivery.review_items.state != "none_listed":
        facts.add("missing_material")
    target(
        "incident",
        str(source.subject_id),
        f"本事件已分析的 {len(reviewed)} 个成员" if reviewed else "本事件待核实的成员范围",
        reviewed or tuple(members),
        facts,
        [*event_refs, *signals],
        signals,
    )

    devices = defaultdict(list)
    if investigate:
        for aid, obs in observations.items():
            if "device_name" in obs and _SIGNALS.keys() & obs.keys():
                ref, device = obs["device_name"]
                devices[device].append((aid, ref))
    for device, rows in devices.items():
        if len(rows) < 2:
            continue
        refs = [cite(ref, "observation", f"{aliases[aid]} 设备名 {device}") for aid, ref in rows]
        if all(refs):
            target(
                "endpoint",
                rows[0][1],
                f"核查同名设备 {device} 的身份及相关活动",
                [aid for aid, _ in rows],
                {"scope"},
                refs,
            )
    for owners, refs in exceptions.items():
        target(
            "observation",
            evidence[refs[0]].ref,
            "单独核对 " + "、".join(aliases[a] for a in owners),
            owners,
            {"question", "missing_material"},
            refs,
        )
    return AdviceProjection(
        context=AdviceContext(
            source=source,
            verdict=resolved.verdict,
            members=frozenset(map(UUID, members)),
            targets=targets,
            evidence=evidence,
            knowledge={},
            playbooks={},
        ),
        assessment=summary,
        targets=labels,
        evidence=excerpts,
        knowledge={},
        playbooks={},
        limitations=tuple(dict.fromkeys(gaps)),
        incomplete_scope=bool(gaps),
    )
