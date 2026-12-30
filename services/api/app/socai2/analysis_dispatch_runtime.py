"""Explicit single-process entry point. Never imported to start a loop in HTTP workers."""
import argparse
import asyncio
import fcntl
import importlib
import json
import logging
import signal
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.operational_logging import configure_file_logging, log_exception

from .analysis_dispatch_config import KINDS, DispatchPolicy
from .analysis_dispatch_redis import AnalysisQueues
from .analysis_dispatch_store import DispatchRepository
from .analysis_dispatcher import AnalysisDispatcher
from .analysis_task_policy import AnalysisTaskPolicy
from .analysis_tasks import AnalysisTaskService
from .response_advice_runtime import configure_advice, consume


def joint_policies(config):
    from .joint_candidates import JointPolicy
    from .joint_model import ModelPolicy

    options = dict(config)
    model = ModelPolicy.model_validate(options.pop("model")) if "model" in options else None
    return JointPolicy.model_validate(options), model


def load_profile(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("explicit absolute dispatcher profile required")
    value = json.loads(path.read_text())
    required = {"enabled", "tenant_id", "database_url_file", "database_connect_args", "database_pool_size",
                "redis_url_file", "redis_socket_timeout_seconds", "redis_connect_timeout_seconds",
                "lifecycle_policy_file", "executor_factory", "executor_config_file", "logging_profile_file", "dispatch"}
    if "investigation_plan_policy" in value:
        from .joint_model import ModelPolicy
        ModelPolicy.model_validate(value["investigation_plan_policy"])
        required.add("investigation_plan_policy")
    if "joint_policy" in value:
        joint_policies(value["joint_policy"])
        required.add("joint_policy")
    if "risk_policy" in value:
        from .risk_runtime import validate_policy
        validate_policy(value["risk_policy"])
        required.add("risk_policy")
    if "response_advice_policy_file" in value:
        path = value["response_advice_policy_file"]
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise ValueError("explicit absolute response advice profile required")
        required.add("response_advice_policy_file")
    if set(value) != required or type(value["enabled"]) is not bool:
        raise ValueError("invalid dispatcher profile fields")
    UUID(value["tenant_id"])
    DispatchPolicy(**value["dispatch"])
    for name in ("database_url_file", "redis_url_file", "lifecycle_policy_file", "executor_config_file", "logging_profile_file"):
        if not Path(value[name]).is_absolute():
            raise ValueError("explicit absolute config path required: " + name)
    if type(value["database_pool_size"]) is not int or value["database_pool_size"] < 1:
        raise ValueError("invalid database pool size")
    for name in ("redis_socket_timeout_seconds", "redis_connect_timeout_seconds"):
        if type(value[name]) not in {int, float} or not 0 < value[name] < float("inf"):
            raise ValueError("invalid Redis timeout")
    if not isinstance(value["database_connect_args"], dict):
        raise TypeError("invalid database options")
    if value["enabled"] and (not isinstance(value["executor_factory"], str)
            or value["executor_factory"].count(":") != 1):
        raise ValueError("enabled dispatcher requires an explicit executor factory")
    return value


@contextmanager
def exclusive_process(path):
    """One deployment instance on one host; workers must share this configured path."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("dispatcher instance already active") from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


async def run(profile):
    if not profile["enabled"]:
        logging.getLogger(__name__).info("analysis_dispatch_disabled")
        return
    configure_file_logging(profile["logging_profile_file"])
    policy = DispatchPolicy(**profile["dispatch"])
    with exclusive_process(policy.lock_file):
        lifecycle = AnalysisTaskPolicy(**json.loads(Path(profile["lifecycle_policy_file"]).read_text()))
        engine = create_async_engine(Path(profile["database_url_file"]).read_text().strip(), hide_parameters=True,
            connect_args=profile["database_connect_args"], pool_size=profile["database_pool_size"], max_overflow=0)
        redis = Redis.from_url(Path(profile["redis_url_file"]).read_text().strip(),
            socket_timeout=profile["redis_socket_timeout_seconds"],
            socket_connect_timeout=profile["redis_connect_timeout_seconds"])
        tenant_id = UUID(profile["tenant_id"])
        service = AnalysisTaskService(async_sessionmaker(engine, expire_on_commit=False), lifecycle)
        repository = DispatchRepository(service, tenant_id)
        queues = AnalysisQueues(redis, policy.namespace, tenant_id)
        stop, loop = asyncio.Event(), asyncio.get_running_loop()
        for name in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(name, stop.set)
        try:
            module, factory = profile["executor_factory"].split(":")
            executors = getattr(importlib.import_module(module), factory)(
                json.loads(Path(profile["executor_config_file"]).read_text()), service)
            validate_executors(executors)
            if "incident_diagnosis" in executors and lifecycle.incident_initial_wait_seconds:
                from .runtime_policy import active_policy

                lifecycle.validate_incident_deadline(
                    policy.execution_timeout_seconds, active_policy().incident_diagnosis.deadline_seconds
                )
            worker = configure_advice(executors, profile.get("response_advice_policy_file"))
            dispatcher = AnalysisDispatcher(repository, queues, policy, executors)
            risk = profile.get("risk_policy")
            joint = profile.get("joint_policy")
            from .investigation_plan import consume as consume_preparations
            from .joint_model import ModelPolicy

            planning = profile.get("investigation_plan_policy")
            model = ModelPolicy.model_validate(planning) if planning else None
            case = executors["case_investigation"]
            case.investigation_plan_policy = model
            async with asyncio.TaskGroup() as group:
                group.create_task(consume_preparations(case.service, tenant_id, model,
                                                      policy.poll_interval_seconds, stop, task_policy=lifecycle))
                if joint:
                    from .joint_candidates import consume as consume_joint
                    from .joint_worker import consume as consume_reviews

                    candidates, reviews = joint_policies(joint)
                    group.create_task(consume_reviews(service, tenant_id, reviews,
                                                      policy.poll_interval_seconds, stop))
                    group.create_task(consume_joint(service.sessions, tenant_id, candidates,
                                                    policy.poll_interval_seconds, stop))
                if worker is not None:
                    group.create_task(consume(worker, tenant_id, policy.poll_interval_seconds, stop))
                if risk and risk["enabled"]:
                    from .case_service import CaseService
                    from .risk_runtime import consume as consume_risk
                    group.create_task(consume_risk(CaseService(service.sessions), tenant_id, risk, stop))
                try:
                    await dispatcher.serve(stop)
                finally:
                    stop.set()
        finally:
            for name in (signal.SIGTERM, signal.SIGINT):
                loop.remove_signal_handler(name)
            await redis.aclose()
            await engine.dispose()


def validate_executors(executors):
    required = {"case_investigation", "alert_triage", "incident_diagnosis"}
    if (not isinstance(executors, dict) or not required <= set(executors)
            or set(executors) - set(KINDS)):
        raise ValueError("dispatcher requires current A/I/Case executors")
    if any(not callable(getattr(e, action, None)) for e in executors.values() for action in ("load", "execute")):
        raise ValueError("executors require load and execute")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    try:
        asyncio.run(run(load_profile(args.profile)))
    except Exception:  # noqa: BLE001 -- file handler keeps the stack, CLI never prints dependency bodies
        logger = logging.getLogger(__name__)
        if any(getattr(h, "_investigation_handler", False) for h in logging.getLogger().handlers):
            log_exception(logger, "analysis_dispatch_runtime_failed", extra={"operation": "runtime", "stage": "startup"})
        else:
            sys.stderr.write('{"level":"ERROR","message":"analysis_dispatch_configuration_failed"}\n')
        raise SystemExit(1) from None
