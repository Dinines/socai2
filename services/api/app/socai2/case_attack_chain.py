"""Case-only activity reconstruction. No link is inferred from proximity or graph reachability."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import pairwise
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from .baseline_semantics import at, material_event, parse_object
from .baseline_store import digest

DRAFT = "socai2.case-chain.draft.v1"
VERSION = "socai2.case-chain.v1"
Kind = Literal["signal", "authentication", "network", "process", "activity"]
Status = Literal["pending", "confirmed", "corrected", "excluded", "needs_evidence"]
KINDS = {
    "authentication_activity": "authentication",
    "network_activity": "network",
    "process_activity": "process",
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChainEvidence(Contract):
    artifact_id: UUID
    path: str
    role: Literal["source_label", "observation"]
    fields: list[str]
    alert_id: UUID | None = None
    material_id: UUID | None = None
    revision: int | None = None
    receipt_id: UUID | None = None
    row: int | None = None
    material_paths: list[str] = Field(default_factory=list)


ActivityMark = Literal["possible_entry", "key_activity"]
Decision = Literal["confirm", "correct", "supplement", "exclude", "needs_evidence"]
Stage = Literal["access", "execution", "movement", "collection", "impact", "unknown"]
RelationKind = Literal["same_session", "parent_process", "communication", "propagation"]
ItemId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class AddedActivity(Contract):
    action: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    kind: Literal["authentication", "network", "process", "activity"] = "activity"
    at: AwareDatetime | None = None
    actor: str | None = None
    target: str | None = None
    device: str | None = None
    origin: str | None = None


class AddedRelation(Contract):
    left: ItemId
    right: ItemId
    kind: RelationKind


class EvidenceSelection(Contract):
    item_id: ItemId
    index: StrictInt = Field(ge=0)


class ChainReviewRequest(Contract):
    operation_key: UUID
    assessment_id: UUID
    run_id: UUID
    version_id: UUID
    item_id: ItemId | None = None
    add_activity: AddedActivity | None = None
    add_relation: AddedRelation | None = None
    evidence_from: list[EvidenceSelection] = Field(default_factory=list)
    decision: Decision
    evidence: list[StrictInt] = Field(default_factory=list)
    reason: str = Field(min_length=1, max_length=2000)
    annotation: str | None = Field(None, max_length=1000)
    stage: Stage | None = None
    marks: list[ActivityMark] = Field(default_factory=list, max_length=2)

    @field_validator("reason", "annotation")
    @classmethod
    def nonblank(cls, value):
        if value is not None and (not value.strip() or "\x00" in value):
            raise ValueError("nonblank text required")
        return value

    @model_validator(mode="after")
    def check_selection(self):
        if (
            sum(bool(v) for v in (self.item_id, self.add_activity, self.add_relation))
            != 1
        ):
            raise ValueError("choose a single existing or new item")
        if self.item_id and self.evidence_from:
            raise ValueError("existing items use local evidence indices")
        if not self.item_id and (self.decision != "confirm" or self.evidence):
            raise ValueError(
                "new items require confirmation and optional source references"
            )
        if any(i < 0 for i in self.evidence) or len(set(self.evidence)) != len(
            self.evidence
        ):
            raise ValueError("invalid evidence selection")
        if (self.decision in {"correct", "supplement"}) != bool(self.annotation):
            raise ValueError("provide the amendment only with correction or supplement")
        if len(set(self.marks)) != len(self.marks):
            raise ValueError("duplicate activity mark")
        if (self.stage is not None or self.marks) and self.decision != "correct":
            raise ValueError("stage and marks require correction")
        return self


class ChainReviewReceipt(Contract):
    case_id: UUID
    run_id: UUID
    previous_id: UUID
    version_id: UUID
    revision: int
    operation_key: UUID


class ChainReview(Contract):
    decision: Decision
    reason: str
    reviewer: str
    reviewed_at: datetime
    evidence: list[int]


class Item(Contract):
    id: str
    evidence: list[ChainEvidence]
    manual: bool = False
    carried_from: UUID | None = None
    conflicts: list[str] = Field(default_factory=list)
    review: Status = "pending"
    last_review: ChainReview | None = None
    annotation: str | None = None

    @model_validator(mode="after")
    def require_program_evidence(self):
        if not self.manual and not self.evidence:
            raise ValueError("only a manual addition can omit evidence")
        return self


class ChainAttckMapping(Contract):
    """An upstream label or assessment. Never a new observation or link."""

    origin: Literal["detection", "triage"]
    alert_id: UUID
    material_id: UUID
    revision: int
    source_id: UUID
    source_path: str
    run_id: UUID | None = None
    catalog_version: str
    tactic_id: str | None
    tactic_name: str | None
    technique_id: str | None
    technique_name: str | None


class ChainActivity(Item):
    kind: Kind
    at: datetime | None = None
    until: datetime | None = None
    action: str
    outcome: str | None = None
    actor: str | None = None
    target: str | None = None
    origin: str | None = None
    device: str | None = None
    stage: Stage | None = None
    marks: list[ActivityMark] = Field(default_factory=list, max_length=2)
    mappings: list[ChainAttckMapping] = Field(default_factory=list)


class ChainRelation(Item):
    left: str
    right: str
    kind: RelationKind
    directed: bool
    reason: str
    inferred: bool = False
    counter: str | None = None


class ChainHypothesis(Contract):
    node_id: str
    stage: Stage | None = None
    entry: bool
    key_activity: bool
    reason: str
    counter: str | None = None


class ChainProcess(Contract):
    activities: list[ChainActivity]
    relations: list[ChainRelation]
    gaps: list[str]
    hypotheses: list[ChainHypothesis] = Field(default_factory=list)


class ChainSnapshot(Contract):
    context_id: UUID
    graph_id: UUID | None
    graph_state: Literal["completed", "failed", "absent", "stale"]
    graph_snapshot_id: UUID | None
    evidence_key: str
    process: ChainProcess


class ChainVersion(ChainSnapshot):
    case_id: UUID
    run_id: UUID
    result_id: UUID
    scope_revision: int
    version_id: UUID
    revision: int
    previous_id: UUID | None = None
    original_id: UUID
    changed_item_id: str | None = None


class ChainFocus(Contract):
    version_id: UUID
    relation_id: str
    question: str


class ChainView(Contract):
    case_id: UUID
    state: Literal[
        "current",
        "historical",
        "missing",
        "stale",
        "unavailable",
        "unbound",
        "not_generated",
    ]
    assessment_id: UUID | None = None
    chain: ChainVersion | None = None
    focus: ChainFocus | None = None


def instant(value, unit=None):
    try:
        if type(value) is int and unit == "unix_milliseconds":
            return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(
                milliseconds=value
            )
        if isinstance(value, str):
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return stamp if stamp.tzinfo else None
    except (ValueError, OverflowError):
        pass
    return None


def scalar(value):
    return str(value) if type(value) in (str, int) and str(value).strip() else None


def _identity(raw, path):
    value = at(raw, path)
    if isinstance(value, str) and value.strip() == value and value:
        return value
    return None


def _record(source):
    """Extra lineage keys come only from the exact, complete material used at C4."""
    if not source or source["material_state"] != "complete":
        return None, None
    value, root = material_event(source)
    raw, reason = parse_object(value)
    if reason or not isinstance(raw, dict):
        return None, None
    return raw, root


def _observation(data, ref):
    fields = data.get("fields", [])
    conflicts = {f["name"] for f in fields if f.get("conflict")}
    values = {}
    selected = []
    for i, f in enumerate(fields):
        key = f["name"]
        if key not in {
            "action",
            "outcome",
            "event_kind",
            "activity_time",
            "activity_start_time",
            "activity_end_time",
            "event_time",
            "user_name",
            "user_uid",
            "device_name",
            "src_hostname",
            "dst_hostname",
            "source_ip",
            "dest_ip",
            "process_name",
            "actor_session_uid",
            "actor_session_uid_alt",
            "session_id",
            "session_key",
            "parent_uid",
            "process_uid",
            "event_id",
        }:
            continue
        selected.append(f"{ref.path}.fields.{i}")
        value = f.get("value")
        if key in values and value != values[key].get("value"):
            conflicts.add(key)
        values[key] = f

    def get(key):
        return None if key in conflicts else values.get(key, {}).get("value")

    def when(key):
        return instant(get(key), values.get(key, {}).get("unit"))

    action = scalar(get("action"))
    kind = KINDS.get(get("event_kind"), "activity")
    actor = scalar(get("user_name")) or scalar(get("user_uid"))
    origin = scalar(get("source_ip")) or scalar(get("src_hostname"))
    device = scalar(get("device_name"))
    target = scalar(get("dest_ip")) or scalar(get("dst_hostname"))
    if kind == "process":
        target = scalar(get("process_name")) or target
    if not action or not (actor or target or origin or device):
        return None, {}
    start = when("activity_start_time") or when("activity_time") or when("event_time")
    end = when("activity_end_time")
    if start and end and end < start:
        conflicts.add("activity_end_time")
        end = None
    ref.fields = selected
    if ref.material_id:
        ref.material_paths = list(
            dict.fromkeys(
                f["source_path"]
                for key, f in values.items()
                if key not in conflicts
                and key
                in {
                    "action",
                    "outcome",
                    "activity_time",
                    "activity_start_time",
                    "activity_end_time",
                    "process_name",
                    "source_ip",
                    "dest_ip",
                    "device_name",
                }
                and f.get("source_path")
            )
        )
    node = ChainActivity(
        id=digest([str(ref.artifact_id), ref.path]),
        kind=kind,
        at=start,
        until=end,
        action=action,
        actor=actor,
        origin=origin,
        device=device,
        target=target,
        outcome=scalar(get("outcome")),
        evidence=[ref],
        conflicts=sorted(conflicts),
    )
    return node, {k: get(k) for k in values}


def _bindings(raw, root, ns, node, values):
    # A bare session number (even with an account and close timestamps) is insufficient.
    if not ns or not raw or node.conflicts or not node.at or node.kind == "signal":
        return
    ref = node.evidence[0]
    keys = ["actor.user.domain", "actor.user.uid", "actor.session.uid"]
    domain, account, session = (_identity(raw, k) for k in keys)
    period = ["actor.session.created_time", "actor.session.expiration_time"]
    start, end = (instant(at(raw, k), "unix_milliseconds") for k in period)
    if (
        domain
        and account
        and session
        and start
        and end
        and start <= node.at < end
        and (not node.until or node.until <= end)
        and values.get("user_uid") == account
        and values.get("actor_session_uid") == session
        and values.get("actor_session_uid_alt") in (None, session)
        and values.get("session_id") in (None, session)
    ):
        ref.material_paths.extend(root + "." + k for k in keys + period)
        yield "session", (ns, domain, account, session, start, end)
    if node.kind == "process" and (device := _identity(raw, "device.uid")):
        uid = _identity(raw, "process.uid")
        parent = _identity(raw, "process.parent_process.uid")
        if uid and values.get("process_uid") == uid:
            ref.material_paths.extend([root + ".device.uid", root + ".process.uid"])
            yield "process", (ns, device, uid)
            if parent and uid != parent and values.get("parent_uid") == parent:
                ref.material_paths.append(root + ".process.parent_process.uid")
                yield "parent", (ns, device, parent)


def _connection(raw, root, ns, node, fields):
    """Require both sides of the same directed connection, never just a shared IP."""
    if not raw or not ns or node.kind != "network" or node.conflicts or not node.at:
        return None
    flow = _identity(raw, "connection_info.uid")
    source, target = fields.get("source_ip"), fields.get("dest_ip")
    device = _identity(raw, "device.ip")
    if (
        not flow
        or not source
        or not target
        or source == target
        or device not in (source, target)
    ):
        return None
    paths = ["connection_info.uid", "device.ip", "src_endpoint.ip", "dst_endpoint.ip"]
    if source != at(raw, paths[2]) or target != at(raw, paths[3]):
        return None
    endpoint = tuple(
        at(raw, k)
        for k in (
            "src_endpoint.port",
            "dst_endpoint.port",
            "connection_info.protocol_name",
        )
    )
    if any(v is not None and type(v) not in (str, int) for v in endpoint):
        return None
    paths += [
        k
        for k in (
            "src_endpoint.port",
            "dst_endpoint.port",
            "connection_info.protocol_name",
        )
        if at(raw, k) is not None
    ]
    node.evidence[0].material_paths.extend(root + "." + k for k in paths)
    return (
        ns,
        flow,
        source,
        target,
        endpoint,
    ), "source" if device == source else "target"


def reconstruct(context, context_id, bases, materials):
    """Frozen C1 labels and C4 observations only. The list order conveys no dependency."""
    nodes, links, covered, gaps = {}, [], set(), set()
    groups = {k: defaultdict(list) for k in ("session", "process", "parent")}
    communications = defaultdict(dict)
    seen = {}
    for basis in bases:
        fid, payload = basis["id"], basis["content_json"]
        if payload["type"] == "query_projection":
            if (
                payload.get("source_role", "observation") != "observation"
                or payload["state"] != "completed"
            ):
                continue
            for i, row in enumerate(payload["rows"]):
                ref = ChainEvidence(
                    artifact_id=fid,
                    role="observation",
                    path=f"$.rows.{i}.semantics",
                    fields=[],
                    receipt_id=payload["receipt_id"],
                    row=row["receipt_row"],
                )
                node, fields = _observation(row["semantics"], ref)
                if node:
                    key = (
                        ("event", fields["event_id"], row["semantics"]["source_sha256"])
                        if fields.get("event_id")
                        and row["semantics"].get("source_sha256")
                        else ("row", ref.receipt_id, ref.row)
                    )
                    if key in seen:
                        seen[key].evidence.append(ref)
                    else:
                        seen[key] = nodes[node.id] = node
            continue
        if payload["type"] != "materials":
            continue
        for aid, data in sorted(payload["members"].items()):
            member = context.alerts.get(aid)
            if (
                not member
                or not member.material
                or data.get("material_state") != "complete"
            ):
                continue
            mid = member.material["id"]
            if data.get("material_id") != mid or data.get("alert_id") != aid:
                continue
            ref = ChainEvidence(
                artifact_id=fid,
                role="observation",
                path=f"$.members.{aid}",
                fields=[],
                alert_id=aid,
                material_id=mid,
                revision=member.material["revision"],
            )
            node, fields = _observation(data, ref)
            if not node:
                if any(f.get("conflict") for f in data.get("fields", [])):
                    gaps.add("conflicting_fields")
                continue
            ns = member.alert.get("source_namespace")
            raw, root = _record(materials.get(mid))
            event = _identity(raw, "metadata.uid") if raw else None
            key = (
                (ns, event, data.get("source_sha256"))
                if ns and event and data.get("source_sha256")
                else (fid, aid)
            )
            covered.add(aid)
            if key in seen:
                seen[key].evidence.append(ref)
                continue
            seen[key] = nodes[node.id] = node
            for kind, key in _bindings(raw, root, ns, node, fields):
                groups[kind][key].append(node)
            network = _connection(raw, root, ns, node, fields)
            if network:
                key, role = network
                communications[key].setdefault(role, []).append(node)
    for aid, member in sorted(context.alerts.items()):
        if aid in covered:
            continue
        path = f"$.alerts.{aid}.alert"
        ref = ChainEvidence(
            artifact_id=context_id,
            role="source_label",
            path=path,
            fields=[path + ".title", path + ".event_time"],
            alert_id=aid,
        )
        key = digest([str(context_id), path])
        nodes[key] = ChainActivity(
            id=key,
            kind="signal",
            action=member.alert["title"],
            at=instant(member.alert.get("event_time")),
            evidence=[ref],
        )

    def link(left, right, kind, reason):
        links.append(
            ChainRelation(
                id=digest([kind, left.id, right.id]),
                left=left.id,
                right=right.id,
                kind=kind,
                directed=kind != "same_session",
                reason=reason,
                evidence=[*left.evidence, *right.evidence],
            )
        )

    for group in groups["session"].values():
        group.sort(key=lambda item: (item.at, item.id))
        for left, right in pairwise(group):
            link(
                left,
                right,
                "same_session",
                "同一来源、身份域和账号，会话标识与有效期一致。仅说明会话相同。",
            )
    for key, children in groups["parent"].items():
        parents = groups["process"].get(key, [])
        if len(parents) != 1:
            continue
        parent = parents[0]
        for child in children:
            if parent.at < child.at and (not parent.until or child.at <= parent.until):
                link(
                    parent,
                    child,
                    "parent_process",
                    "同设备原记录给出了父进程唯一标识，时间顺序相符。仅说明父子关系。",
                )
    for ends in communications.values():
        if len(ends.get("source", [])) == len(ends.get("target", [])) == 1:
            left, right = ends["source"][0], ends["target"][0]
            if left.at <= right.at and (not left.until or right.at <= left.until):
                link(
                    left,
                    right,
                    "communication",
                    "两端记录的连接标识、源和目的地址、设备方向及时间相符。仅证明通信。",
                )
    ordered = sorted(nodes.values(), key=lambda a: (a.at is None, a.at, a.id))
    if not links:
        gaps.add("no_link_evidence")
    if any(a.kind == "signal" for a in ordered):
        gaps.add(
            "signals_only"
            if all(a.kind == "signal" for a in ordered)
            else "partial_observations"
        )
    if any(a.at is None for a in ordered):
        gaps.add("unknown_time")
    if any(a.conflicts for a in ordered):
        gaps.add("conflicting_fields")
    return ChainProcess(activities=ordered, relations=links, gaps=sorted(gaps))
