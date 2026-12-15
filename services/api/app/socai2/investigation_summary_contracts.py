"""Question-level, immutable input summaries and their direct field locators."""

from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from .baseline_contracts import Contract
from .investigation_answer_contracts import Freshness
from .investigation_memory_contracts import BoundField, Text, Version


class SharedValue(Contract):
    key: Text
    refs: list[Text] = Field(min_length=2)


class SynthesisCompression(Contract):
    before_bytes: Version
    after_bytes: Version
    groups: list[SharedValue] = Field(min_length=1)
    direct_refs: list[Text]
    locator_refs: list[Text]

    @property
    def refs(self):
        return [
            *self.direct_refs,
            *self.locator_refs,
            *(ref for group in self.groups for ref in group.refs),
        ]

    @model_validator(mode="after")
    def distinct_sources(self):
        refs = self.refs
        if (
            self.after_bytes >= self.before_bytes
            or len({group.key for group in self.groups}) != len(self.groups)
            or len(set(refs)) != len(refs)
        ):
            raise ValueError("Invalid shared observations")
        return self


class SummaryRef(Contract):
    analysis_id: UUID
    step_number: Version


class SummaryBinding(Contract):
    packet_number: Version
    field: BoundField


class SummaryEvidence(SummaryBinding):
    ref: Text
    value: JsonValue


class SynthesisSummary(Contract):
    reference: SummaryRef
    request_id: UUID
    prepared_artifact_id: UUID
    run_id: UUID
    question_id: UUID
    version: Version
    sequence: Version
    freshness: Freshness
    compression: SynthesisCompression
    view: dict[str, JsonValue]
    bindings: dict[Text, SummaryBinding]
