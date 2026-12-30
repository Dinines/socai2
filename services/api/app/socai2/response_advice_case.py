"""Bind advice to the adopted Case assessment, including its actual member scope."""

from collections import defaultdict
from datetime import UTC
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import and_, select

from app.models import socai2 as models

from .baseline_model_view import blocked
from .baseline_semantics import material_projection
from .baseline_store import RES, RESM, RM, C, R, StoreError
from .case_attack_chain import instant
from .case_reader import ASSESS, COVER, SOURCES, CaseReader
from .response_advice import AdviceContext, Candidate, Evidence
from .response_advice_generation import AdviceProjection, EvidenceExcerpt
from .response_advice_sources import ResolvedSource

_MATERIAL = models.AlertMaterials.__table__
_TEXT = TypeAdapter(EvidenceExcerpt)
_BEHAVIOR = {"process_name": "进程", "action": "活动", "file_path": "文件路径"}
_PAIR = {"source_ip": "源地址", "dest_ip": "目的地址"}
_TIME = {
    "activity_start_time": "开始时间",
    "activity_time": "活动时间",
    "activity_end_time": "结束时间",
}
_FIELDS = {**_BEHAVIOR, **_PAIR, **_TIME, "device_name": "设备名"}


def _check(valid):
    if not valid:
        raise StoreError("advice_projection_mismatch", 422)


async def _assessment(store, source, verdict):
    # resolve_source has already checked freshness and C6 eligibility. Bind the
    # projection again to the same current pointer and accepted version.
    aid, cid = source.assessment_id, source.subject_id
    a = ASSESS.c
    joined = C.join(ASSESS, C.c.current_assessment_id == a.id)
    where = [
        *store.where(C, C.c.id == cid, C.c.scope_revision == source.scope_revision),
        *store.where(
            ASSESS,
            a.case_id == cid,
            a.id == aid,
            a.revision == source.assessment_revision,
            a.scope_revision == source.scope_revision,
            a.validity == "accepted",
        ),
    ]
    fields = [a.conclusion, a.reason]
    if source.result_id is None:
        # Even if a human decision mentions an earlier result it has no model Run.
        where.extend([a.origin == "human", a.human_verdict == verdict])
    else:
        result = RES.c
        joined = (
            joined.join(SOURCES, SOURCES.c.assessment_id == a.id)
            .join(RES, result.id == SOURCES.c.result_id)
            .join(R, R.c.id == result.source_run_id)
        )
        where.extend(
            [
                a.origin == "model",
                *store.where(
                    SOURCES,
                    SOURCES.c.case_id == cid,
                    SOURCES.c.result_id == source.result_id,
                ),
                *store.where(
                    RES,
                    result.case_id == cid,
                    result.kind == "baseline",
                    result.conclusion_origin == "model",
                    result.validation_state == "accepted",
                    result.conclusion_state != "unavailable",
                    result.business_verdict == verdict,
                    result.conclusion == a.conclusion,
                    result.input_artifact_id == R.c.input_artifact_id,
                ),
                *store.where(
                    R,
                    R.c.id == source.run_id,
                    R.c.case_id == cid,
                    R.c.kind == "baseline",
                    R.c.state == "completed",
                    R.c.scope_kind == "whole_case",
                    R.c.scope_revision == source.scope_revision,
                    R.c.delivery_state == result.delivery_state,
                ),
            ]
        )
        fields.extend(
            [
                result.conclusion_state,
                result.delivery_state,
                result.findings,
                result.questions,
            ]
        )
    row = await store.one(select(*fields).select_from(joined).where(*where))
    _check(row is not None)
    return row


async def _members(store, source):
    cid = source.subject_id
    current = await store.members(cid)
    reader = CaseReader(store)
    coverage = await reader.rows(
        select(COVER.c.alert_id)
        .where(
            *store.where(
                COVER,
                COVER.c.case_id == cid,
                COVER.c.assessment_id == source.assessment_id,
            )
        )
        .order_by(COVER.c.alert_id)
    )
    covered = tuple(row["alert_id"] for row in coverage)
    _check(len(set(covered)) == len(covered) and set(covered) <= current)
    if source.result_id is None:
        return current, covered, []

    # Do not substitute the latest alert or the materials of a different run.
    # Only read original fields for members the adopted conclusion covers.
    m = _MATERIAL.c
    rows = await reader.rows(
        select(
            RM.c.alert_id,
            RM.c.read_state,
            RM.c.analysis_state,
            RESM.c.assessment_state,
            RESM.c.conclusion_covered,
            RESM.c.id.label("member_id"),
            m.id,
            m.material_state,
            m.ocsf_json,
            m.raw_json,
        )
        .select_from(
            RM.join(RESM, RESM.c.alert_id == RM.c.alert_id).outerjoin(
                _MATERIAL,
                and_(
                    *store.where(
                        _MATERIAL, m.id == RM.c.material_id, m.alert_id == RM.c.alert_id
                    ),
                    RESM.c.conclusion_covered,
                    RM.c.read_state == "read",
                ),
            )
        )
        .where(
            *store.where(RM, RM.c.case_id == cid, RM.c.run_id == source.run_id),
            *store.where(
                RESM,
                RESM.c.case_id == cid,
                RESM.c.run_id == source.run_id,
                RESM.c.result_id == source.result_id,
            ),
        )
        .order_by(RM.c.alert_id)
    )
    _check(
        covered
        and len(rows) == len(current)
        and {row["alert_id"] for row in rows} == current
        and tuple(row["alert_id"] for row in rows if row["conclusion_covered"])
        == covered
        and all(row["analysis_state"] == row["assessment_state"] for row in rows)
    )
    return current, covered, [row for row in rows if row["conclusion_covered"]]


def _scope(scope, members):
    ids = tuple(UUID(aid) for aid in scope["alert_ids"])
    _check(len(set(ids)) == len(ids) and set(ids) <= members)
    if scope["kind"] == "whole_case":
        _check(not ids or set(ids) == members)
        return tuple(sorted(members))
    # An explicit object scope cannot safely be replaced by its owning members.
    return tuple(sorted(ids)) if scope["kind"] == "selected_alerts" else ()


def _activity_time(field) -> tuple[str, bool]:
    """Keep the observation verbatim and give the model the same instant as the chain."""
    value, unit = field["value"], field["unit"]
    if unit == "unspecified_numeric_time":
        return f"{value}（单位不明，不能用作绝对时刻）", False
    stamp = instant(value, unit)
    if stamp is not None:
        try:
            utc = stamp.astimezone(UTC).isoformat(sep=" ").removesuffix("+00:00")
            original = f"{value} 毫秒" if unit == "unix_milliseconds" else value
            return f"{original}（对应 {utc} UTC）", True
        except OverflowError:
            pass
    return f"{value}（无法换算，不能用作绝对时刻）", False


def _observations(member, alias, gaps):
    if member["read_state"] != "read" or member["material_state"] != "complete":
        return {}
    fields, unresolved_times = {}, {}
    for field in material_projection(member)["fields"]:
        name = field["name"]
        if name not in _FIELDS or field["transform"] != "identity":
            continue
        if field["conflict"]:
            gaps.append(f"{alias} 的{_FIELDS[name]}有冲突，需回查原件。")
            continue
        target, value = fields, field["value"]
        if name in _TIME:
            value, known = _activity_time(field)
            if not known:
                target = unresolved_times
        target.setdefault(
            name,
            (
                f"alert_material:{member['id']}:{field['source_path']}",
                f"{alias} {_FIELDS[name]} {value}",
            ),
        )
    if not (_TIME.keys() & fields.keys()):
        fields.update(unresolved_times)
    return fields


async def project_case(store, resolved: ResolvedSource) -> AdviceProjection:
    source = resolved.source
    _check(
        resolved.state == "current"
        and source is not None
        and source.subject_type == "case"
    )
    row = await _assessment(store, source, resolved.verdict)
    members, covered, inputs = await _members(store, source)
    try:
        return _project(resolved, row, members, covered, inputs)
    except (KeyError, ValueError, AttributeError, TypeError):
        raise StoreError("advice_projection_mismatch", 422) from None


def _project(resolved, row, members, covered, inputs):
    source = resolved.source
    human = source.result_id is None
    base = f"case_assessment:{source.assessment_id}:$"
    # Member descriptions may appear verbatim in the analyst-facing instruction.
    # Only references in structured fields use machine aliases.
    aliases = {
        aid: "该告警" if len(members) == 1 else f"关联告警 {i}"
        for i, aid in enumerate(covered, 1)
    }
    evidence, excerpts, targets, labels = {}, {}, {}, {}
    gaps, limits = [], []

    def cite(ref, role, text):
        try:
            text = _TEXT.validate_python(text)
        except ValidationError:
            text = None
        if text is None or blocked(text):
            gaps.append("部分依据无法按原文安全展示，需回查原件。")
            return None
        key = f"E{len(evidence) + 1}"
        evidence[key] = Evidence(ref=ref, role=role)
        excerpts[key] = text
        return key

    def target(kind, ref, title, owners, facts, refs, signals=(), pair=()):
        key = f"T{len(targets) + 1}"
        targets[key] = Candidate(
            ref=ref,
            target_type=kind,
            member_refs=owners,
            confirmed=False,
            facts=facts,
            evidence_ids=frozenset(refs),
            signal_ids=frozenset(signals),
            address_pair=frozenset(pair),
        )
        labels[key] = title

    conclusion = cite(
        f"{base}.conclusion",
        "human_statement" if human else "prior_analysis",
        row["conclusion"],
    )
    _check(conclusion)
    basis = [conclusion]
    if row["reason"] is not None:
        reason = cite(f"{base}.reason", "human_statement", row["reason"])
        if reason:
            basis.append(reason)
    if len(covered) != len(members):
        gaps.append(
            f"当前判断只适用于全案 {len(members)} 个成员中的 {len(covered)} 个。"
        )

    pending = False
    local = defaultdict(list)
    observations = []
    if human:
        limits.append("人工判断的适用范围不能证明成员行为，需核实原始记录。")
    else:
        result = f"result:{source.result_id}:$"
        if row["delivery_state"] != "complete":
            gaps.append("已采用的调查结果未完整交付。")
        if row["conclusion_state"] != "supported":
            pending = True
            limits.append("已采用结论仍不确定。")
        for section, field in (("findings", "statement"), ("questions", "text")):
            for index, item in enumerate(row[section]):
                if item["state"] in ("withdrawn", "answered"):
                    continue
                owners = _scope(item["scope"], members)
                if not owners or not set(owners) <= aliases.keys():
                    gaps.append("部分发现或问题未能限定在当前判断范围，需核对原件。")
                    continue
                pending |= section == "questions" or item["state"] == "unresolved"
                key = cite(
                    f"{result}.{section}.{index}.{field}", "prior_analysis", item[field]
                )
                if key:
                    (basis if owners == covered else local[owners]).append(key)
        for member in inputs:
            aid = member["alert_id"]
            alias = aliases[aid]
            _check(member["assessment_state"] in ("analyzed", "unresolved"))
            if member["assessment_state"] == "unresolved":
                pending = True
                key = cite(
                    f"result_member:{member['member_id']}:$.assessment_state",
                    "prior_analysis",
                    f"{alias} 仍有待核实事项。",
                )
                local[(aid,)].append(key)
                continue
            fields = _observations(member, alias, gaps)
            signal = next((name for name in _BEHAVIOR if name in fields), None)
            pair = not signal and _PAIR.keys() <= fields.keys()
            if not signal and not pair:
                gaps.append(f"{alias} 缺少能独立定位的行为观察，需核实原始记录。")
                continue
            names = list(_PAIR) if pair else [signal]
            keys = [
                cite(fields[name][0], "observation", fields[name][1]) for name in names
            ]
            if not all(keys):
                continue
            when = next((fields[name] for name in _TIME if name in fields), None)
            if when and (key := cite(when[0], "observation", when[1])):
                local[(aid,)].append(key)
            device = fields.get("device_name")
            device_key = cite(device[0], "observation", device[1]) if device else None
            observations.append((aid, keys, pair, device_key))

    facts = {"question"}
    if human or gaps or pending:
        facts.add("missing_material")
    label = "人工改判" if human else "已采用的调查结论"
    target(
        "case", str(source.subject_id), f"本案{label}的适用范围", covered, facts, basis
    )
    investigate = resolved.verdict in ("malicious", "needs_review")
    for aid, keys, pair, device in observations:
        refs = [*keys, *local.pop((aid,), [])]
        if device:
            refs.append(device)
        signals = keys if investigate else []
        facts = {"question", "signal"} if signals else {"question", "missing_material"}
        target(
            "observation",
            evidence[keys[0]].ref,
            f"{aliases[aid]} 的活动",
            (aid,),
            facts,
            refs,
            signals,
            signals if pair else (),
        )
        if device and investigate:
            target(
                "endpoint",
                evidence[device].ref,
                excerpts[device],
                (aid,),
                {"scope"},
                [device],
            )
    for owners, refs in local.items():
        target(
            "observation",
            evidence[refs[0]].ref,
            "核实 " + "、".join(aliases[a] for a in owners),
            owners,
            {"question", "missing_material"},
            refs,
        )
    return AdviceProjection(
        context=AdviceContext(
            source=source,
            verdict=resolved.verdict,
            members=frozenset(covered),
            targets=targets,
            evidence=evidence,
            knowledge={},
            playbooks={},
        ),
        assessment=f"本案{label}见 {conclusion}。",
        targets=labels,
        evidence=excerpts,
        knowledge={},
        playbooks={},
        limitations=tuple(dict.fromkeys([*gaps, *limits])),
        incomplete_scope=bool(gaps),
    )
