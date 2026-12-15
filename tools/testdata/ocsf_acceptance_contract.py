"""Explicit, private control files for the bare OCSF acceptance batch."""
from __future__ import annotations

from datetime import datetime
from ipaddress import ip_network
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from acceptance_contract import Control, Text
from acceptance_runtime_contract import LakeConnection, PostgresConnection
from pydantic import Field, field_validator, model_validator


class Scope(Control):
    tenant_id: str
    source_namespace: str
    connector_type: str
    mapping_version: Literal["spirithub-ocsf-lake-v1"]
    source: str
    receive_connector_type: str
    topic: Text

    @field_validator("tenant_id")
    @classmethod
    def tenant(cls, value):
        if str(UUID(value)) != value:
            raise ValueError("canonical tenant UUID required")
        return value

    @field_validator("source_namespace", "connector_type", "source", "receive_connector_type")
    @classmethod
    def test_source(cls, value):
        import re
        if not re.fullmatch(r"lyc[a-zA-Z0-9_.-]*", value):
            raise ValueError("explicit neutral lyc source required")
        return value


class Record(Control):
    path: str = Field(pattern=r"^wire/[a-z0-9-]+\.json$")
    uid: str
    role: Literal["alert", "context"]
    wire_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Manifest(Control):
    version: Literal["socai2.ocsf-acceptance-batch.v1"]
    batch_id: str
    scope: Scope
    records: list[Record] = Field(min_length=5, max_length=5)

    @model_validator(mode="after")
    def distinct(self):
        if str(UUID(self.batch_id)) != self.batch_id:
            raise ValueError("canonical batch UUID required")
        if len({r.uid for r in self.records}) != len(self.records) or len({r.path for r in self.records}) != len(self.records):
            raise ValueError("duplicate manifest identity")
        if [r.role for r in self.records] != ["context"] * 3 + ["alert"] * 2:
            raise ValueError("expected three contexts followed by two alerts")
        return self


class PolicyFiles(Control):
    ingress: Text
    selection: Text
    receive: Text
    query: Text


def http_address(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment):
        raise ValueError("explicit HTTP URL without credentials/query required")
    return value.rstrip("/")


class HttpConfig(Control):
    base_url: Text
    tenant_id: Text
    timeout_seconds: float = Field(gt=0)
    page_size: int = Field(ge=1, le=50)
    max_pages: int = Field(ge=1)

    _url = field_validator("base_url")(http_address)


class KafkaConfig(Control):
    producer_env_file: Text
    expected_bootstrap_servers: Text
    security_protocol: Literal["SSL", "SASL_SSL", "PLAINTEXT", "SASL_PLAINTEXT"]
    timeout_seconds: float = Field(gt=0, le=60)
    request_timeout_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def request_timeout(self):
        if self.request_timeout_ms > self.timeout_seconds * 1000:
            raise ValueError("producer request timeout exceeds send timeout")
        return self


class Connections(Control):
    http: HttpConfig
    postgres: PostgresConnection
    lake: LakeConnection
    kafka: KafkaConfig


class Timing(Control):
    deadline_seconds: float = Field(gt=0)
    poll_interval_seconds: float = Field(gt=0)
    send_interval_seconds: float = Field(ge=0)


class Views(Control):
    product_url: Text
    workbench_url: Text
    environment: Text

    _url = field_validator("product_url", "workbench_url")(http_address)


class Observation(Control):
    title: Text
    description: Text
    analytic_name: Text
    process_name: Text
    command_line: Text
    technique_uid: str = Field(pattern=r"^T[0-9]{4}(\.[0-9]{3})?$")


class Scenario(Control):
    event_time: str
    spacing_milliseconds: int = Field(gt=0)
    hostname_prefix: str = Field(pattern=r"^[a-z][a-z0-9-]{0,20}$")
    username_prefix: str = Field(pattern=r"^[a-z][a-z0-9-]{0,20}$")
    entity_network: Text
    product_name: Text
    vendor_name: Text
    case_title: Text
    tactic_uid: str = Field(pattern=r"^TA[0-9]{4}$")
    alert_severity_id: int = Field(ge=1, le=6)
    context_severity_id: int = Field(ge=1, le=6)
    observations: list[Observation] = Field(min_length=2, max_length=2)

    @field_validator("event_time")
    @classmethod
    def aware_time(cls, value):
        if datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("explicit timezone required")
        return value

    @field_validator("entity_network")
    @classmethod
    def isolated_network(cls, value):
        network = ip_network(value)
        if network.num_addresses < 256 or not network.is_private:
            raise ValueError("private synthetic entity network with >=256 addresses required")
        return value

    @field_validator("hostname_prefix", "username_prefix", "product_name", "vendor_name")
    @classmethod
    def neutral_entity(cls, value):
        if value.lower().startswith("lyc"):
            raise ValueError("lyc belongs to source fields, not business entities")
        return value


class Profile(Control):
    version: Literal["socai2.ocsf-acceptance-profile.v1"]
    batch_id: str
    scope: Scope
    policies: PolicyFiles
    connections: Connections
    timing: Timing
    views: Views
    scenario: Scenario
    max_record_bytes: int = Field(gt=0)

    @model_validator(mode="after")
    def targets(self):
        if str(UUID(self.batch_id)) != self.batch_id:
            raise ValueError("canonical batch UUID required")
        if self.connections.http.tenant_id != self.scope.tenant_id:
            raise ValueError("HTTP tenant mismatch")
        if self.connections.postgres.schema_name != "socai2" or self.connections.lake.table != "raw_events":
            raise ValueError("native socai2/raw_events stores required")
        return self
