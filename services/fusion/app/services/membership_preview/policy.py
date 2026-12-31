"""Explicit source contracts. A producer cannot grant trust by setting a flag."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Name = Annotated[str, StringConstraints(pattern=r"^\S(.*\S)?$")]
Positive = Annotated[StrictInt, Field(gt=0)]

# Keys are scoped to one received observation. In particular, process !=
# actor.process, and a user name, PID or endpoint address is never an instance.
TRIGGER = "trigger_event_id"
TRIGGER_PATH = "raw_event." + TRIGGER
GROUP = "metadata.correlation_uid"
DEVICE = "device.uid"
PROCESS = "process.uid"
ACCOUNT = ("actor.user.domain", "actor.user.uid")
SESSION = ("actor.session.uid", "actor.session.created_time", "actor.session.expiration_time")
ACTIVITY = ("class_uid", "activity_id")
OUTCOME = "status_id"
RULES = {
    "group": (GROUP,),
    "process": (DEVICE, PROCESS),
    "session": (DEVICE, *ACCOUNT, *SESSION, *ACTIVITY),
    "composite": ("rule_id", DEVICE, *ACCOUNT, *ACTIVITY),
}
PLATFORM_RULES = {"platform_trigger": (TRIGGER,)}
OCSF_FIELDS = {field for rule in RULES.values() for field in rule if field != "rule_id"} | {OUTCOME}
ROOTS = ("raw_event.ocsf_event.", "raw_event.")
PATHS = {"rule_id", "event_time", TRIGGER_PATH} | {root + key for root in ROOTS for key in OCSF_FIELDS}


class SourceContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: UUID
    source: Name
    connector_id: UUID | None
    connector_type: Name | None
    lake_namespace: Name | None = None
    trusted_fields: frozenset[str]
    timeless_group: StrictBool = False
    extractor: Literal["ocsf", "platform_detection"] = "ocsf"
    enabled_rules: tuple[Literal["group", "process", "session", "composite"], ...] | None = None

    @property
    def rules(self):
        if self.extractor == "platform_detection":
            return PLATFORM_RULES
        return RULES if self.enabled_rules is None else {key: RULES[key] for key in self.enabled_rules}

    @property
    def domain(self):
        return self.tenant_id, self.source, self.connector_id, self.connector_type, self.lake_namespace

    @model_validator(mode="after")
    def validate_paths(self):
        if self.trusted_fields - PATHS:
            raise ValueError("unsupported_membership_field")
        if self.extractor == "platform_detection":
            if (self.lake_namespace is not None or self.enabled_rules is not None
                    or self.trusted_fields != {"event_time", TRIGGER_PATH}):
                raise ValueError("invalid_platform_trigger_contract")
        elif TRIGGER_PATH in self.trusted_fields:
            raise ValueError("trigger_requires_platform_detection_contract")
        if self.enabled_rules is not None:
            if not self.enabled_rules or len(set(self.enabled_rules)) != len(self.enabled_rules):
                raise ValueError("invalid_membership_rule_selection")
            for fields in self.rules.values():
                if not any(all((k if k == "rule_id" else root + k) in self.trusted_fields
                               for k in fields) for root in ROOTS):
                    raise ValueError("membership_rule_requires_trusted_fields")
        if self.timeless_group and not any(root + GROUP in self.trusted_fields for root in ROOTS):
            raise ValueError("timeless_group_requires_non_reusable_group_contract")
        return self


class MembershipPolicy(BaseModel):
    """Parse the selected JSON file with model_validate_json. No site defaults."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    rule_version: Name
    window_seconds: Positive
    max_span_seconds: Positive
    late_tolerance_seconds: Annotated[StrictInt, Field(ge=0)]
    max_members: Positive
    outcome_policy: Literal["same_only", "allow_session_change"]
    sources: tuple[SourceContract, ...]

    @model_validator(mode="after")
    def unique_domains(self):
        if len({source.domain for source in self.sources}) != len(self.sources):
            raise ValueError("duplicate_source_contract")
        return self
