"""上一级 alert-intake-triage-v1.schema.yaml 的字段投影，值域与条件校验以原 Schema 为准。"""
from typing import Literal, TypeAlias, TypedDict

Key: TypeAlias = str
OptionalKey: TypeAlias = Key | None
Keys: TypeAlias = list[Key]
Time: TypeAlias = str
OptionalTime: TypeAlias = Time | None
Seq: TypeAlias = int


class Version(TypedDict):
    alert_id: Key
    material_id: Key


class AcceptAlert(TypedDict):
    kind: Literal['accept_alert.v1']
    scope: Key
    delivery_id: Key
    source: Key
    record_key: OptionalKey
    source_revision: OptionalKey
    replaces_revision: OptionalKey
    raw_ref: Key
    raw_digest: str
    received_at: Time
    occurred_at: OptionalTime


class GetReceipt(TypedDict):
    kind: Literal['get_receipt.v1']
    scope: Key
    source: Key
    delivery_id: Key


class Receipt(TypedDict):
    kind: Literal['receipt.v1']
    scope: Key
    delivery_id: Key
    receipt_id: Key
    outcome: Literal['created', 'duplicate', 'revised', 'held']
    version: Version | None
    first_change_no: Seq | None
    reason: Literal['missing_identity', 'immutable_conflict', 'missing_predecessor', 'revision_conflict', 'invalid_material', 'scope_conflict'] | None


class GetAlert(TypedDict):
    kind: Literal['get_alert.v1']
    scope: Key
    alert_id: Key
    change_no: Seq | None


class Risk(TypedDict):
    state: Literal['pending', 'unconfigured', 'insufficient', 'scored']
    policy_ref: OptionalKey
    score: float | None
    level: Literal['low', 'medium', 'high'] | None
    factors: Keys
    missing: Keys


class Published(TypedDict):
    run_id: Key
    input_material_id: Key
    assessment_ref: Key
    freshness: Literal['current', 'stale', 'unchecked']


class Snapshot(TypedDict):
    kind: Literal['snapshot.v1']
    change: AlertChanged
    occurred_at: OptionalTime
    received_at: Time
    facts_ref: Key
    group_ids: Keys
    risk: Risk
    feedback_ref: OptionalKey
    published: None | Published
    review_refs: Keys


class FindHistory(TypedDict):
    kind: Literal['find_history.v1']
    scope: Key
    version: Version
    query_id: Key
    as_of: Time
    from_time: Time
    until_time: Time
    entity_refs: Keys
    activity_ref: OptionalKey
    limit: Seq


class HistoryHit(TypedDict):
    version: Version
    occurred_at: OptionalTime
    comparison_ref: Key
    disposition_ref: OptionalKey


class HistoryPage(TypedDict):
    kind: Literal['history_page.v1']
    scope: Key
    query_id: Key
    status: Literal['matched', 'empty', 'partial', 'failed', 'unknown', 'not_queried']
    coverage_ref: Key
    hits: list[HistoryHit]


class TriageJob(TypedDict):
    kind: Literal['triage_job.v1']
    scope: Key
    version: Version
    job_id: Key
    basis_ref: Key
    policy_ref: Key


class GetAttempt(TypedDict):
    kind: Literal['get_attempt.v1']
    scope: Key
    job_id: Key
    run_id: Key


class TriageResult(TypedDict):
    kind: Literal['triage_result.v1']
    scope: Key
    version: Version
    job_id: Key
    run_id: Key
    status: Literal['complete', 'partial', 'failed', 'unknown', 'unsent']
    assessment_ref: OptionalKey
    audit_ref: Key


class AlertChanged(TypedDict):
    kind: Literal['alert_changed.v1']
    scope: Key
    change_id: Key
    change_no: Seq
    version: Version
    previous_material_id: OptionalKey
    cause: Literal['created', 'revised', 'assessed', 'feedback', 'invalidated', 'regrouped', 'rescored', 'review_updated']
    changed_at: Time


class Error(TypedDict):
    kind: Literal['error.v1']
    code: Literal['invalid_contract', 'invalid_profile', 'delivery_conflict', 'not_found', 'dependency_unavailable', 'commit_unknown', 'stale_basis']
    correlation_id: Key
