"""Additive management requests; existing alert/incident read DTOs are reused."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from .baseline_contracts import Contract
from .baseline_store import StoreError
from .enums import Disposition, Severity
from .page_contracts import AlertFacts, IncidentFacts
from .risk_management_contracts import PriorityManagementFields

Reason = Annotated[str, Field(min_length=1, max_length=20000)]
Tag = Annotated[str, Field(min_length=1, max_length=128)]


class Operation(Contract):
    operation_key: UUID = Field(description="本次明确操作的幂等键；同内容重试沿用，不同意图换键。")


class VersionedOperation(Operation):
    expected_row_version: int = Field(ge=1, description="当前详情facts.row_version；过期409。")


class AlertOperation(Operation):
    expected_row_version: int = Field(ge=1,
        description="兼容保留的页面行版本；告警锁定最新行后仅应用明确修改字段，旧版本不拒绝，以最后成功保存为准。")


class SelectedSubject(Contract):
    id: UUID = Field(description="用户明确选中的告警或事件ID。")
    expected_row_version: int = Field(ge=1, description="该对象当前facts.row_version。")


class Selection(Operation):
    items: list[SelectedSubject] = Field(min_length=1, description="明确选择及各自版本；不允许重复ID，数量上限由服务配置。整批成功或拒绝。")

    @field_validator("items")
    @classmethod
    def distinct_ids(cls, value):
        if len({item.id for item in value}) != len(value):
            raise ValueError("duplicate subject ids")
        return value


class SelectedAlert(SelectedSubject):
    expected_row_version: int = Field(ge=1,
        description="兼容保留的告警行版本；旧版本不拒绝，按最新行应用本次明确修改。")


class AlertSelection(Selection):
    items: list[SelectedAlert] = Field(min_length=1,
        description="仅明确勾选的告警ID；不允许重复，整批保存或拒绝。旧版本不拒绝，未提交字段保持最新值。")


class FeedbackFields(Contract):
    disposition: Disposition = Field(description="人工判定；false_positive/benign关闭，已关闭改true_positive/needs_review恢复处理中。")
    reason: Reason = Field(description="人工判断的理由；原文保存，不替换模型分诊。")

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value):
        if not value.strip():
            raise ValueError("reason must not be blank")
        return value


class AlertFeedback(FeedbackFields, AlertOperation):
    pass


class AlertFeedbackBatch(AlertSelection):
    feedback: FeedbackFields = Field(description="应用于全部明确选中告警的人工判定及理由。")


class SelectedFeedbackReview(SelectedAlert):
    expected_material_id: UUID | None = Field(description="所见 facts.latest_material_id，无材料时显式传 null。")
    expected_feedback_id: UUID | None = Field(description="所见 facts.latest_feedback_id，无人工反馈时显式传 null。")


class AlertFeedbackReviewBatch(AlertFeedbackBatch):
    items: list[SelectedFeedbackReview] = Field(
        min_length=1, description="逐警核对所见材料与人工反馈。单条传一项，禁止重复，任一冲突整批拒绝。")


class AlertFeedbackDifference(Contract):
    id: UUID
    material_changed: bool
    feedback_changed: bool


class AlertFeedbackReviewError(Contract):
    detail: Literal["alert_material_version_conflict", "alert_feedback_version_conflict", "operation_key_conflict"]
    conflicts: list[AlertFeedbackDifference] = Field(
        default_factory=list, description="发生指针变化的告警及差异。操作键冲突不返回此项。")


class FeedbackReviewConflict(StoreError):
    def __init__(self, conflicts: list[AlertFeedbackDifference]):
        super().__init__("alert_material_version_conflict" if any(item.material_changed for item in conflicts)
                         else "alert_feedback_version_conflict")
        self.conflicts = conflicts


class ManagementFields(Contract):
    owner_id: UUID | None = Field(default=None, description="同租户已有人员ID；省略保持，null取消分配。")
    tags: list[Tag] | SkipJsonSchema[None] = Field(default=None, max_length=50,
        description="完整标签集合；省略保持，[]清空，不接受null或重复／空白标签。",
        json_schema_extra=lambda s: s.pop('default', None))
    reason: Reason | None = Field(default=None, description="人工状态变更理由；关闭告警必填，保存在活动中。")

    @field_validator("tags", mode="before")
    @classmethod
    def tags_not_null(cls, value):
        if value is None:
            raise ValueError("omit tags to keep them; use [] to clear")
        return value

    @field_validator("reason", check_fields=False)
    @classmethod
    def reason_not_blank(cls, value):
        if value is not None and not value.strip():
            raise ValueError("reason must not be blank")
        return value

    @model_validator(mode="after")
    def actual_change_fields(self):
        fields = self.model_fields_set - {"operation_key", "expected_row_version", "reason",
                                        "resolution_note", "severity_override_reason", "priority_reason"}
        if not getattr(self, "clear_priority_override", False):
            fields.discard("clear_priority_override")
        if not fields:
            raise ValueError("at least one management field required")
        if self.tags is not None and (any(not t.strip() for t in self.tags) or len(set(self.tags)) != len(self.tags)):
            raise ValueError("tags must be nonblank and unique")
        return self

    @field_validator("handling_status", mode="before", check_fields=False)
    @classmethod
    def state_not_null(cls, value):
        if value is None:
            raise ValueError("handling_status cannot be null")
        return value


class AlertManagementFields(ManagementFields):
    handling_status: Literal["new", "in_progress", "completed"] | SkipJsonSchema[None] = Field(default=None,
        description="人工处理状态；completed须reason；仅分配不改状态，重开不改原判定。",
        json_schema_extra=lambda s: s.pop('default', None))


class AlertBatchManagementFields(AlertManagementFields):
    tags: SkipJsonSchema[None] = Field(default=None, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def reject_batch_tags(cls, value):
        if isinstance(value, dict) and "tags" in value:
            raise ValueError("batch alert tags are not supported; edit one alert")
        return value


class IncidentManagementFields(ManagementFields, PriorityManagementFields):
    handling_status: Literal["new", "in_progress", "resolved"] | SkipJsonSchema[None] = Field(default=None,
        description="人工处理状态；解决须resolution_note；分配默认推进未解决事件，已解决仅换负责人不重开。",
        json_schema_extra=lambda s: s.pop('default', None))
    severity_override: Severity | None = Field(default=None, description="显式人工等级；省略保持，null恢复当前成员规则等级；两种操作均须理由，后续新轮可自动上调。")
    severity_override_reason: Reason | None = Field(default=None, description="设置等级或null恢复成员规则均必填非空理由；须与severity_override一起提交。")
    resolution_note: Reason | None = Field(default=None, description="将事件改为resolved必填；须与handling_status=resolved一起提交。")

    @field_validator("severity_override_reason", "resolution_note")
    @classmethod
    def notes_not_blank(cls, value):
        if value is not None and not value.strip():
            raise ValueError("note must not be blank")
        return value

    @model_validator(mode="after")
    def associated_notes(self):
        if "severity_override_reason" in self.model_fields_set and "severity_override" not in self.model_fields_set:
            raise ValueError("severity_override_reason requires severity_override")
        if "severity_override" in self.model_fields_set and not self.severity_override_reason:
            raise ValueError("severity override requires a reason")
        if self.resolution_note is not None and self.handling_status != "resolved":
            raise ValueError("resolution_note requires resolved status")
        if self.handling_status == "resolved" and not self.resolution_note:
            raise ValueError("resolved requires resolution_note")
        return self


class AlertManagementUpdate(AlertManagementFields, AlertOperation):
    pass


class IncidentManagementUpdate(IncidentManagementFields, VersionedOperation):
    pass


class AlertManagementBatch(AlertSelection):
    changes: AlertBatchManagementFields = Field(description="应用于所选告警的局部修改；不接受tags，标签仅支持单条修改。")


class IncidentManagementBatch(Selection):
    changes: IncidentManagementFields = Field(description="应用于所选事件的局部修改。")


class SubjectMutationReceipt(Contract):
    kind: Literal["alerts", "incidents"] = Field(description="操作的主体种类。")
    facts: AlertFacts | IncidentFacts = Field(description="提交时保存的主体事实快照；沿用原详情facts字段。重放返回原快照，最新值另GET。")
    changed: bool = Field(description="本次是否产生主体变化；新增人工反馈为true。")
    feedback_id: UUID | None = Field(description="本次新建人工反馈ID；管理操作为null。")
    activity_id: UUID = Field(description="本次活动ID；在该主体records/activities中读取。")


class SubjectBatchReceipt(Operation):
    items: list[SubjectMutationReceipt] = Field(description="按主体UUID排序的逐项保存结果。")
    changed_count: int = Field(ge=0, description="本批changed=true的对象数；不是任务或模型执行数。")


class AlertFeedbackReviewResult(SubjectMutationReceipt):
    kind: Literal["alerts"]
    facts: AlertFacts = Field(description="保存后的告警快照，重放时保持初次提交结果。")
    feedback_id: UUID = Field(description="本次新建的人工反馈 ID。")
    expected_row_version: int = Field(ge=1, description="提交时所见行版，允许与锁定时的实际行版不同。")
    input_material_id: UUID | None = Field(description="本次反馈实际绑定的所见材料 ID，无材料时为 null。")
    previous_feedback_id: UUID | None = Field(description="所见并经核对的原人工反馈 ID，可为空。")
    previous_triage_id: UUID | None = Field(description="锁定时的分诊指针，可为空，不代表已采用该分诊。")


class AlertFeedbackReviewReceipt(SubjectBatchReceipt):
    items: list[AlertFeedbackReviewResult] = Field(description="按告警 UUID 排序的逐项保存结果及判断引用。")
