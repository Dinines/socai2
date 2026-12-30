"""Load the real dispatcher factory offline. Never start queues, locks or a dispatcher."""

import asyncio
import hashlib
import importlib
import inspect
import ipaddress
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from agents.app.investigation_v2.memory_graph import run_memory_graph
from app.socai2.analysis_case_executor import CaseTaskExecutor
from app.socai2.analysis_dispatch_runtime import load_profile, validate_executors
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_executor import BaselineExecutor
from app.socai2.case_service import CaseService
from app.socai2.investigation_context import load_profile as memory_profile
from app.socai2.investigation_task_run import TaskMemoryRuntime
from app.socai2.response_advice_runtime import configure_advice
from app.socai2.runtime_policy import active_policy
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def check_history(memory, fingerprints, tenant):
    from app.core.airgap import is_host_allowed_for_airgap
    from app.socai2 import investigation_alert_reference as refs
    from app.socai2 import knowledge_config, knowledge_history

    memory_sha, history_sha, *manifest_shas = fingerprints
    source = Path(os.environ["SOCAI2_INVESTIGATION_MEMORY_PROFILE"])
    profile, fingerprint = knowledge_config.load(
        profile_path=os.environ["SOCAI2_INVESTIGATION_HISTORY_PROFILE"]
    )
    if not (
        memory.use_history
        and hashlib.sha256(source.read_bytes()).hexdigest() == memory_sha
        and fingerprint == history_sha
        and knowledge_history.PURPOSE in profile.purposes
        and profile.history
        and not profile.history.sync_after_adopted_triage
    ):
        raise ValueError("history selection mismatch")
    if profile.history.source == refs.MODE:
        (expected,) = manifest_shas
        refs.load_manifest(expected_sha256=expected).authorized(
            tenant, profile, fingerprint
        )
    elif manifest_shas or refs.MANIFEST in os.environ:
        raise ValueError("unexpected history manifest")
    for endpoint in (profile.embedding.url, profile.vector.url):
        url = urlsplit(str(endpoint))
        host = (url.hostname or "").rstrip(".")
        if url.username or url.password or not is_host_allowed_for_airgap(host):
            raise ValueError("local service endpoint required")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            loopback = host == "localhost" or host.endswith(".localhost")
        else:
            address = getattr(address, "ipv4_mapped", None) or address
            loopback = address.is_loopback or address.is_unspecified
        if loopback:
            raise ValueError("container loopback is not the host")
    if profile.vector.api_key_file is not None:
        key = Path(profile.vector.api_key_file)
        if not key.is_absolute() or not key.is_file() or not key.read_text().strip():
            raise ValueError("unreadable vector key")


async def check(path, *fingerprints):
    config = load_profile(path)
    if not config["enabled"]:
        raise ValueError("dispatcher disabled")
    policy = active_policy().require_execution_profiles()
    profile = memory_profile(os.environ["SOCAI2_INVESTIGATION_MEMORY_PROFILE"])
    if fingerprints:
        check_history(profile, fingerprints, UUID(config["tenant_id"]))
    lifecycle = AnalysisTaskPolicy(
        **json.loads(Path(config["lifecycle_policy_file"]).read_bytes())
    )
    engine = create_async_engine(
        Path(config["database_url_file"]).read_text().strip(),
        hide_parameters=True,
        connect_args=config["database_connect_args"],
        pool_size=config["database_pool_size"],
        max_overflow=0,
    )
    redis = Redis.from_url(
        Path(config["redis_url_file"]).read_text().strip(),
        socket_timeout=config["redis_socket_timeout_seconds"],
        socket_connect_timeout=config["redis_connect_timeout_seconds"],
    )
    try:
        tasks = AnalysisTaskService(
            async_sessionmaker(engine, expire_on_commit=False), lifecycle
        )
        module, name = config["executor_factory"].split(":")
        factory = getattr(importlib.import_module(module), name)
        executors = factory(
            json.loads(Path(config["executor_config_file"]).read_bytes()), tasks
        )
        validate_executors(executors)
        configure_advice(executors, config.get("response_advice_policy_file"))
        case = executors["case_investigation"]
        if not (
            isinstance(case, CaseTaskExecutor)
            and isinstance(case.service, CaseService)
            and case.service.sessions is tasks.sessions
            and isinstance(case.service.task_memory, TaskMemoryRuntime)
            and case.service.task_memory.workflow is run_memory_graph
            and case.service.task_memory.profile == profile
            and "before_finalize" in inspect.signature(BaselineExecutor).parameters
            and Path(inspect.getfile(run_memory_graph)).is_relative_to("/app/agents")
            and Path(inspect.getfile(CaseTaskExecutor)).is_relative_to("/app/app")
        ):
            raise ValueError("task memory not attached")
        raw = json.dumps(
            policy.snapshot(), sort_keys=True, separators=(",", ":")
        ).encode()
        print(hashlib.sha256(raw).hexdigest())
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(check(*sys.argv[1:]))
