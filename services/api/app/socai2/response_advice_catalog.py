"""Closed recommendation vocabulary. No executor, command, or vendor selection."""

from dataclasses import dataclass
from typing import Literal, get_args

Version = Literal["socai2.response-advice.v1"]
(VERSION,) = get_args(Version)
Subject = Literal["alert", "incident", "case"]
Verdict = Literal["malicious", "benign", "false_positive", "needs_review", "unknown"]
Category = Literal[
    "investigation", "endpoint", "network", "identity", "remediation", "coordination", "observation"
]
Intent = Literal["verify", "monitor", "contain", "remediate", "coordinate", "no_intervention"]
TargetType = Literal[
    "alert",
    "incident",
    "case",
    "observation",
    "asset",
    "endpoint",
    "process",
    "file",
    "ip",
    "domain",
    "url",
    "network_flow",
    "account",
    "vulnerability",
    "configuration",
]
Action = Literal[
    "verify_activity",
    "inspect_asset",
    "collect_evidence",
    "scan_endpoint",
    "isolate_endpoint",
    "terminate_process",
    "quarantine_file",
    "block_indicator",
    "restrict_network_access",
    "lock_account",
    "disable_account",
    "reset_credentials",
    "revoke_session",
    "require_mfa",
    "remediate_vulnerability",
    "remediate_configuration",
    "notify_owner",
    "create_ticket",
    "monitor_activity",
    "no_intervention",
]
# Conditions are checked on a server-resolved snapshot. The model cannot set them.
Fact = Literal[
    "question",
    "scope",
    "missing_material",
    "time_window",
    "endpoint",
    "business_dependency",
    "process_instance",
    "path",
    "sha256",
    "indicator_value",
    "source",
    "destination",
    "service",
    "direction",
    "directory",
    "account",
    "credential_kind",
    "session_scope",
    "asset",
    "vulnerability",
    "resource",
    "setting",
    "owner_role",
    "acceptance_criteria",
    "signal",
]


@dataclass(frozen=True)
class Rule:
    label: str
    category: Category
    intent: Intent
    targets: tuple[TargetType, ...]
    required: tuple[Fact, ...] = ()
    one_of: tuple[Fact, ...] = ()
    requires_direct_observation: bool = False

    @property
    def intervention(self) -> bool:
        return self.intent in ("contain", "remediate") or self.requires_direct_observation


ALL = get_args(TargetType)
ACCOUNT: tuple[Fact, ...] = ("directory", "account")
RULES: dict[Action, Rule] = {
    "verify_activity": Rule(
        "核实具体行为", "investigation", "verify", (*get_args(Subject), "observation"), ("question",)
    ),
    "inspect_asset": Rule("排查受影响资产", "investigation", "verify", ("asset", "endpoint"), ("scope",)),
    "collect_evidence": Rule("补充取证", "investigation", "verify", ALL, ("missing_material", "time_window")),
    "scan_endpoint": Rule(
        "扫描终端",
        "investigation",
        "verify",
        ("endpoint",),
        ("endpoint", "scope"),
        requires_direct_observation=True,
    ),
    "isolate_endpoint": Rule(
        "隔离终端", "endpoint", "contain", ("endpoint",), ("endpoint", "scope", "business_dependency")
    ),
    "terminate_process": Rule(
        "终止进程", "endpoint", "contain", ("process",), ("endpoint", "process_instance")
    ),
    "quarantine_file": Rule("隔离文件", "endpoint", "contain", ("file",), ("endpoint",), ("path", "sha256")),
    "block_indicator": Rule(
        "封禁指标", "network", "contain", ("ip", "domain", "url"), ("indicator_value", "scope")
    ),
    "restrict_network_access": Rule(
        "限制网络访问",
        "network",
        "contain",
        ("network_flow",),
        ("source", "destination", "service", "direction"),
    ),
    "lock_account": Rule("锁定账号", "identity", "contain", ("account",), ACCOUNT),
    "disable_account": Rule(
        "停用账号", "identity", "contain", ("account",), (*ACCOUNT, "business_dependency")
    ),
    "reset_credentials": Rule(
        "重置凭据", "identity", "remediate", ("account",), (*ACCOUNT, "credential_kind")
    ),
    "revoke_session": Rule("撤销会话", "identity", "contain", ("account",), (*ACCOUNT, "session_scope")),
    "require_mfa": Rule("要求多因素验证", "identity", "remediate", ("account",), (*ACCOUNT, "scope")),
    "remediate_vulnerability": Rule(
        "修复漏洞", "remediation", "remediate", ("vulnerability",), ("asset", "vulnerability")
    ),
    "remediate_configuration": Rule(
        "修正配置", "remediation", "remediate", ("configuration",), ("resource", "setting")
    ),
    "notify_owner": Rule("通知责任方", "coordination", "coordinate", ALL, ("owner_role",)),
    "create_ticket": Rule("建议派单", "coordination", "coordinate", ALL, ("scope", "acceptance_criteria")),
    "monitor_activity": Rule("持续观察", "observation", "monitor", ALL, ("signal",)),
    "no_intervention": Rule("暂不干预", "observation", "no_intervention", ALL),
}
