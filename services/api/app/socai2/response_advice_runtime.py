"""One independent response recommendation consumer in the configured dispatcher."""

import asyncio
import logging
from functools import partial
from pathlib import Path

from .baseline_store import StoreError
from .response_advice_generation import AdvicePolicy
from .response_advice_sources import resolve_source
from .response_advice_tasks import AdviceWorker, enqueue_advice

LOG = logging.getLogger(__name__)


async def register_published(
    kind, store, subject_id, run_id=None, result_id=None, *, assessment_id=None
):
    """Keep publication atomic with registration, but isolate a broken optional writer."""
    try:
        async with store.db.begin_nested():
            resolved = await resolve_source(store, kind, subject_id)
            source = resolved.source
            if (
                not source
                or source.assessment_id != assessment_id
                or (
                    kind != "case"
                    and (source.run_id, source.result_id) != (run_id, result_id)
                )
            ):
                LOG.warning("%s_advice_source_unavailable", kind)
                return
            await enqueue_advice(store, source)
    except Exception:  # noqa: BLE001 -- never forward SQL parameters or roll back a valid decision
        LOG.error("%s_advice_registration_failed", kind)


async def register_adopted(store, case_id, assessment_id):
    await register_published("case", store, case_id, assessment_id=assessment_id)


def configure_case_writer(service, policy_path):
    """Explicit HTTP adoption shares the dispatcher's policy, without starting a worker."""
    if not policy_path:
        return

    async def on_adopted(store, case_id, assessment_id):
        try:
            policy = AdvicePolicy.load(Path(policy_path))
        except (OSError, ValueError, StoreError):
            LOG.error("case_advice_policy_unavailable")
            return
        if policy.enabled and policy.case_enabled:
            await register_adopted(store, case_id, assessment_id)

    service.on_case_adopted = on_adopted


def configure_advice(executors, policy_path, *, gateway_factory=None):
    """Wire publication and consumption together, independently of the triage gateway."""
    if not policy_path:
        return None
    policy = AdvicePolicy.load(Path(policy_path))
    if not policy.enabled:
        return None

    from .response_advice_alert import project_alert

    alert = executors["alert_triage"].service
    projectors = {"alert": project_alert}
    if policy.incident_enabled:
        from .response_advice_incident import project_incident

        incident = executors["incident_diagnosis"].service
        if incident.sessions is not alert.sessions:
            raise ValueError("advice consumers require one configured database")
        projectors["incident"] = project_incident
        incident.on_incident_published = partial(register_published, "incident")
    if policy.case_enabled:
        from .response_advice_case import project_case

        case = executors["case_investigation"].service
        if case.sessions is not alert.sessions:
            raise ValueError("advice consumers require one configured database")
        projectors["case"] = project_case
        case.on_case_adopted = register_adopted
    alert.on_alert_published = partial(register_published, "alert")
    return AdviceWorker(
        alert.sessions, policy, projectors, gateway_factory=gateway_factory
    )


async def consume(worker, tenant_id, interval, stop):
    while not stop.is_set():
        try:
            if await worker.run_one(tenant_id) is not None:
                continue
        except Exception:  # noqa: BLE001 -- keep the dispatcher available, suppress sensitive error text
            LOG.error("response_advice_worker_failed")
        try:
            await asyncio.wait_for(stop.wait(), interval)
        except TimeoutError:
            pass
