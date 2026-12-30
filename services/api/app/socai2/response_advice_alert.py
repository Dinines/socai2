"""Project a published triage and its frozen, single-alert input for advice."""

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from .baseline_model_view import blocked
from .baseline_semantics import material_projection
from .baseline_store import StoreError, digest, encoded
from .response_advice import AdviceContext, Candidate, Evidence, Text
from .response_advice_generation import AdviceProjection
from .response_advice_sources import ResolvedSource
from .stage_inputs import VERSION
from .stage_results import AS, F, R

_TEXT = TypeAdapter(Text)
_VERDICTS = {
    "true_positive": "确认威胁",
    "false_positive": "误报",
    "benign": "良性",
    "needs_review": "待复核",
    None: "未给出判定",
}

# Time, behavior, actor and endpoint have distinct roles in scoping a check.
# Never pass command lines, vendor envelopes, raw text or the tool ledger.
_FIELDS = {
    "activity_time": "活动时间",
    "activity_start_time": "活动开始时间",
    "activity_end_time": "活动结束时间",
    "action": "记录动作",
    "outcome": "该动作的结果",
    "device_name": "记录设备",
    "user_name": "账号",
    "process_name": "进程",
    "parent_name": "父进程",
    "file_path": "文件路径",
    "source_ip": "源地址",
    "dest_ip": "目的地址",
    "dst_port": "目的端口",
    "protocol": "协议",
}


def _check(ok):
    if not ok:
        raise StoreError("advice_projection_mismatch", 422)


async def _read(store, source, verdict):
    # The worker resolves the current pointer in the same read-only snapshot.
    # Pin the input through the Run, never through the alert's latest material.
    row = await store.one(
        select(
            AS.c.rationale,
            AS.c.input_material_id,
            R.c.delivery_state,
            F.c.id,
            F.c.content_json,
            F.c.sha256,
            F.c.size_bytes,
        )
        .select_from(
            AS.join(R, R.c.id == AS.c.source_run_id).join(
                F, F.c.id == R.c.input_artifact_id
            )
        )
        .where(
            *store.where(
                AS,
                AS.c.id == source.result_id,
                AS.c.alert_id == source.subject_id,
                AS.c.kind == "triage",
                AS.c.verdict == verdict,
            ),
            *store.where(
                R,
                R.c.id == source.run_id,
                R.c.alert_id == source.subject_id,
                R.c.kind == "alert_basic",
                R.c.state == "completed",
            ),
            *store.where(
                F,
                F.c.run_id == source.run_id,
                F.c.alert_id == source.subject_id,
                F.c.kind == "input_snapshot",
                F.c.schema_version == VERSION,
                F.c.material_state == "complete",
                F.c.blob_ref.is_(None),
            ),
        )
    )
    _check(row is not None)
    snapshot = row["content_json"]
    _check(
        isinstance(snapshot, dict)
        and snapshot.get("version") == VERSION
        and snapshot.get("kind") == "alert_basic"
        and digest(snapshot) == row["sha256"]
        and len(encoded(snapshot)) == row["size_bytes"]
    )
    members = snapshot.get("members")
    _check(
        isinstance(members, list) and len(members) == 1 and isinstance(members[0], dict)
    )
    member = members[0]
    alert, material = member.get("alert"), member.get("material")
    _check(
        isinstance(alert, dict)
        and isinstance(material, dict)
        and alert.get("id") == material.get("alert_id") == str(source.subject_id)
        and alert.get("tenant_id") == material.get("tenant_id") == str(store.tenant_id)
        and alert.get("latest_material_id")
        == material.get("id")
        == str(row["input_material_id"])
        and material.get("revision") == source.material_revision
    )
    return row, member


async def project_alert(store, resolved: ResolvedSource) -> AdviceProjection:
    source = resolved.source
    _check(
        resolved.state == "current"
        and source is not None
        and source.subject_type == "alert"
    )
    row, member = await _read(store, source, resolved.verdict)
    alert, material = member["alert"], member["material"]
    evidence, excerpts, gaps = {}, {}, []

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

    _check(
        cite(
            f"alert_assessment:{source.result_id}:$.rationale",
            "prior_analysis",
            row["rationale"],
        )
    )
    base = f"artifact:{row['id']}:$.members.0"
    cite(f"{base}.alert.title", "source_label", alert.get("title"))
    if alert.get("event_time") is not None:
        cite(
            f"{base}.alert.event_time",
            "source_label",
            f"告警时间 {alert['event_time']}",
        )
    feedback = member.get("feedback")
    if feedback is not None:
        _check(
            isinstance(feedback, dict)
            and feedback.get("kind") == "human_feedback"
            and feedback.get("tenant_id") == alert["tenant_id"]
            and feedback.get("alert_id") == alert["id"]
            and feedback.get("id") == alert.get("latest_feedback_id")
        )
        if feedback.get("input_material_id") == material["id"]:
            if feedback.get("verdict"):
                cite(f"{base}.feedback.verdict", "human_statement", feedback["verdict"])
            if feedback.get("rationale"):
                cite(
                    f"{base}.feedback.rationale",
                    "human_statement",
                    feedback["rationale"],
                )
        else:
            gaps.append("人工反馈未绑定本版材料，不能用作本版事实。")

    observations = {}
    if material.get("material_state") == "complete":
        for field in material_projection(material)["fields"]:
            name = field["name"]
            if (
                name not in _FIELDS
                or field["transform"] != "identity"
                or name in observations
            ):
                continue
            if field["conflict"]:
                gaps.append(f"{_FIELDS[name]}有冲突，需核对原记录。")
                continue
            unit = f" ({field['unit']})" if "unit" in field else ""
            key = cite(
                f"alert_material:{material['id']}:{field['source_path']}",
                "observation",
                f"{_FIELDS[name]}{unit} {field['value']}",
            )
            if key:
                observations[name] = key
    if row["delivery_state"] != "complete":
        gaps.append("原分诊未完整交付，避免扩大判断范围。")
    signal = bool({"action", "process_name", "file_path"} & observations.keys()) or (
        {"source_ip", "dest_ip"} <= observations.keys()
    )
    if not signal:
        gaps.append("本版缺少可单独定位的结构化行为，需回查原始记录。")

    facts = {"question"}
    if not signal:
        facts.add("missing_material")
    investigate = resolved.verdict in ("true_positive", "needs_review")
    if signal and investigate:
        facts.add("signal")
    address_pair = (
        frozenset((observations["source_ip"], observations["dest_ip"]))
        if {"source_ip", "dest_ip"} <= observations.keys()
        else frozenset()
    )
    targets = {
        "T1": Candidate(
            ref=str(source.subject_id),
            target_type="alert",
            facts=facts,
            confirmed=False,
            member_refs=(),
            evidence_ids=frozenset(evidence),
            signal_ids=address_pair
            | frozenset(
                observations[k]
                for k in ("action", "process_name", "file_path")
                if k in observations
            ),
            address_pair=address_pair,
        )
    }
    labels = {"T1": "本条告警涉及的行为"}
    # A recorded device name scopes inspection, not ownership or compromise.
    device = observations.get("device_name")
    if device and investigate and signal:
        targets["T2"] = Candidate(
            ref=evidence[device].ref,
            target_type="endpoint",
            facts={"scope"},
            confirmed=False,
            member_refs=(),
            evidence_ids={device},
        )
        labels["T2"] = excerpts[device]
    return AdviceProjection(
        context=AdviceContext(
            source=source,
            verdict=resolved.verdict,
            members=frozenset(),
            targets=targets,
            evidence=evidence,
            knowledge={},
            playbooks={},
        ),
        assessment=f"本条告警分诊判定为{_VERDICTS[resolved.verdict]}，理由见 E1。",
        targets=labels,
        evidence=excerpts,
        knowledge={},
        playbooks={},
        limitations=tuple(dict.fromkeys(gaps)),
        incomplete_scope=bool(gaps),
    )
