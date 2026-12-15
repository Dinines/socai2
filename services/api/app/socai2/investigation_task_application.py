"""Internal Case application. Supply the authenticated principal once at startup."""

import os
from pathlib import Path
from uuid import UUID

from .baseline_contracts import Actor
from .baseline_store import StoreError
from .case_service import CaseService
from .investigation_context import load_profile
from .investigation_task_run import TaskMemoryReceipt, TaskMemoryRuntime
from .runtime_policy import active_policy


def task_memory_runtime(*, required: bool) -> TaskMemoryRuntime | None:
    """Shared composition for dispatcher and explicit commands, without a second DB pool."""
    path = os.environ.get("SOCAI2_INVESTIGATION_MEMORY_PROFILE")
    if path is None and not required:
        return None
    if not path or not Path(path).is_absolute():
        raise StoreError("memory_context_profile_required", 503)
    profile = load_profile(path)
    active_policy()
    try:
        from agents.app.investigation_v2.memory_graph import run_memory_graph
    except ImportError:
        raise StoreError("memory_task_runtime_not_configured", 503) from None
    return TaskMemoryRuntime(profile=profile, workflow=run_memory_graph)


class InvestigationTaskMemory:
    def __init__(self, *, tenant_id: UUID, actor: Actor):
        if not isinstance(tenant_id, UUID) or not isinstance(actor, Actor):
            raise StoreError("case_actor_not_in_tenant", 403)
        runtime = task_memory_runtime(required=True)
        try:
            from app.db.case_database import get_case_write_sessions
        except ImportError:
            raise StoreError("memory_task_runtime_not_configured", 503) from None
        self._tenant_id = tenant_id
        self._actor = actor
        self._service = CaseService(get_case_write_sessions(), task_memory=runtime)

    async def run(
        self, case_id: UUID, task_id: UUID, run_id: UUID
    ) -> TaskMemoryReceipt:
        return await self._service.run_investigation_task_memory(
            self._tenant_id, case_id, task_id, run_id, actor=self._actor
        )

    async def read(
        self, case_id: UUID, task_id: UUID, run_id: UUID
    ) -> TaskMemoryReceipt:
        return await self._service.read_investigation_task_memory(
            self._tenant_id, case_id, task_id, run_id
        )
