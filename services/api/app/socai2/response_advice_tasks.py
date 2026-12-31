"""Per-source advice queue. GET resolves the business pointer, never the newest task."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, ValidationError
from sqlalchemy import text

from .baseline_contracts import Contract
from .baseline_service import BaselineService
from .baseline_store import BaselineStore, StoreError, digest, encoded
from .investigation_answer_gateway import execute_call
from .response_advice import AdviceAnswer, AdviceContext, AdviceSource, ResponseAdvice
from .response_advice_catalog import VERSION, Subject
from .response_advice_generation import (
    AdvicePolicy,
    AdviceProjection,
    parse_advice,
    prepare_advice,
)
from .response_advice_operations import OperationPlan, bind_operations
from .response_advice_sources import ResolvedSource, resolve_source

Projector = Callable[[BaselineStore, ResolvedSource], Awaitable[AdviceProjection]]


class AdviceView(Contract):
    subject_type: Subject
    subject_id: UUID
    source_state: Literal["current", "historical", "missing", "stale", "unavailable"]
    source: AdviceSource | None
    task_id: UUID | None
    state: Literal[
        "not_generated",
        "queued",
        "running",
        "completed",
        "failed",
        "unknown",
        "skipped",
    ]
    attempt: int = Field(ge=0)
    error_code: str | None
    advice: ResponseAdvice | None
    review_hint: str | None = None


_REVIEW_HINTS = {
    "alert": "对照当前分诊依据和告警原始记录，核实活动时间、涉及对象及该活动是否获授权。",
    "incident": "对照当前事件诊断和成员告警时间线，逐条核实关联依据，标出尚未证实的受影响对象。",
    "case": "对照案件当前采用的判断和成员事件证据，核实影响范围，记录仍需补证的结论。",
}


def _review_hint(resolution: ResolvedSource, task: Mapping | None) -> str | None:
    if resolution.state != "current" or resolution.source is None:
        return None
    hint = _REVIEW_HINTS[resolution.source.subject_type]
    if task is None:
        return hint
    state, code = task["state"], task["error_code"]
    if state == "unknown":
        return "先核对本次建议生成的调用回执，结果未确认前不要重复派发。" + hint
    if state == "failed" and code not in {
        "advice_source_invalid", "advice_identity_conflict", "advice_projection_mismatch", "source_changed"
    }:
        return hint
    if state == "skipped" and code == "no_eligible_target":
        return hint
    return None


class ChainAdviceReview(Contract):
    advice_id: UUID
    item_id: str
    version_id: UUID
    run_id: UUID


class CaseAdviceView(AdviceView):
    chain_reviews: tuple[ChainAdviceReview, ...] = ()


async def _reviews(store, advice):
    from sqlalchemy import Integer, cast

    from .baseline_store import F
    from .case_attack_chain import VERSION as chain_schema
    from .case_attack_chain import ChainVersion
    from .case_attack_store import _checked, _rows

    if not advice or not advice.run_id:
        return ()
    # Binding is already resolved by the advice reader. Never select a different run.
    row = await store.one(_rows(store, advice.subject_id, advice.run_id, chain_schema).order_by(
        cast(F.c.content_json["revision"].astext, Integer).desc()).limit(1))
    if not row:
        return ()
    try:
        version = ChainVersion.model_validate(_checked(row))
    except (StoreError, ValueError):
        return ()
    if (version.case_id != advice.subject_id or version.run_id != advice.run_id
            or version.result_id != advice.result_id or version.scope_revision != advice.scope_revision
            or version.version_id != row["id"]):
        return ()
    refs = {f"alert_material:{r.material_id}:{path}": activity.id
            for activity in version.process.activities if activity.review in {"excluded", "corrected"}
            for r in activity.evidence if r.material_id for path in r.material_paths}
    return tuple(ChainAdviceReview(advice_id=item.id, item_id=matched,
            version_id=version.version_id, run_id=version.run_id)
        for item in advice.items
        if (matched := next((refs[key] for key in item.evidence_refs if key in refs), None)))


def _binding(source):
    return {
        "kind": source.subject_type,
        "subject": source.subject_id,
        "version": source.assessment_id or source.result_id,
        "schema": VERSION,
    }


async def _lookup(store, source):
    return (
        (
            await store.db.execute(
                text("""
        SELECT id, source, state, attempt, error_code
          FROM socai2.response_advice_tasks
         WHERE tenant_id=:tenant AND subject_type=:kind AND subject_id=:subject
           AND version_id=:version AND schema_version=:schema
    """),
                {"tenant": store.tenant_id, **_binding(source)},
            )
        )
        .mappings()
        .one_or_none()
    )


async def enqueue_advice(store, source: AdviceSource) -> UUID:
    """Register a published source on the caller's transaction. No model call or commit."""
    existing = await _lookup(store, source)
    if existing is not None:
        if existing["source"] != source.model_dump(mode="json"):
            raise StoreError("advice_identity_conflict")
        return existing["id"]
    current = await resolve_source(store, source.subject_type, source.subject_id)
    if current.source != source:
        raise StoreError("advice_source_not_current")
    params = {
        **_binding(source),
        "tenant": store.tenant_id,
        "id": uuid4(),
        "source": source.model_dump_json(),
    }
    await store.db.execute(
        text("""
        INSERT INTO socai2.response_advice_tasks
            (tenant_id,id,subject_type,subject_id,version_id,schema_version,source,state,attempt,created_at,updated_at)
        VALUES (:tenant,:id,:kind,:subject,:version,:schema,CAST(:source AS jsonb),'queued',0,
                clock_timestamp(),clock_timestamp())
        ON CONFLICT (tenant_id,subject_type,subject_id,version_id,schema_version) DO NOTHING
    """),
        params,
    )
    task = await _lookup(store, source)
    if task is None or task["source"] != source.model_dump(mode="json"):
        raise StoreError("advice_identity_conflict")
    return task["id"]


async def _delivery(store, task, source):
    row = (
        (
            await store.db.execute(
                text("""
        SELECT advice, sha256, state FROM socai2.response_advice_attempts
         WHERE tenant_id=:tenant AND task_id=:task AND attempt=:attempt
    """),
                {
                    "tenant": store.tenant_id,
                    "task": task["id"],
                    "attempt": task["attempt"],
                },
            )
        )
        .mappings()
        .one_or_none()
    )
    try:
        if (
            row is None
            or row["state"] != "completed"
            or digest(row["advice"]) != row["sha256"]
        ):
            raise ValueError("missing or altered delivery")
        saved = ResponseAdvice.model_validate(row["advice"])
        if not saved.items or any(
            getattr(saved, key) != value for key, value in source.model_dump().items()
        ):
            raise ValueError("delivery source mismatch")
        return saved
    except (ValueError, TypeError) as exc:
        raise StoreError("service_unavailable", 503) from exc


class ResponseAdviceService(BaselineService):
    async def read(
        self,
        tenant_id,
        kind,
        subject_id,
        *,
        run_id=None,
        result_id=None,
        assessment_id=None,
    ):
        async with self.transaction(tenant_id, readonly=True) as store:
            resolution = await resolve_source(
                store,
                kind,
                subject_id,
                run_id=run_id,
                result_id=result_id,
                assessment_id=assessment_id,
            )
            source = resolution.source
            task = None
            if source and resolution.state in ("current", "historical"):
                task = await _lookup(store, source)
            if task and task["source"] != source.model_dump(mode="json"):
                raise StoreError("service_unavailable", 503)
            hint = _review_hint(resolution, task)
            if (resolution.state == "missing" and kind in ("alert", "incident")
                    and run_id is None and result_id is None and assessment_id is None):
                from .analysis_status import missing_source_review
                hint = await missing_source_review(store, kind, subject_id)
            view = AdviceView(
                subject_type=kind,
                subject_id=subject_id,
                source_state=resolution.state,
                review_hint=hint,
                source=source,
                task_id=task["id"] if task else None,
                state=task["state"] if task else "not_generated",
                attempt=task["attempt"] if task else 0,
                error_code=task["error_code"] if task else None,
                advice=await _delivery(store, task, source)
                if task and task["state"] == "completed"
                else None,
            )
            if kind == "case":
                impact = await _reviews(store, view.advice) if resolution.state == "current" else ()
                return CaseAdviceView(**view.model_dump(), chain_reviews=impact)
            return view


class _Claim(Contract):
    task_id: UUID
    attempt: int
    source: AdviceSource
    started_at: AwareDatetime

    def params(self, tenant):
        return {"tenant": tenant, "id": self.task_id, "attempt": self.attempt}


class AdviceWorker(BaselineService):
    """One independent consumer run at a time. Only configured layer adapters are eligible."""

    def __init__(
        self,
        session_factory,
        policy: AdvicePolicy,
        projectors: Mapping[Subject, Projector],
        *,
        gateway_factory=None,
    ):
        super().__init__(session_factory)
        self.policy = policy
        self.projectors = dict(projectors)
        self.gateway_factory = gateway_factory

    async def read_operations(
        self, tenant, kind, subject_id, task_id: UUID
    ) -> OperationPlan:
        """Internal processing role only. A prior read never grants permission to execute."""
        async with self.transaction(tenant, readonly=True) as store:
            resolved = await resolve_source(store, kind, subject_id)
            source = resolved.source
            if not source or resolved.state != "current":
                raise StoreError("advice_source_not_current")
            task = await _lookup(store, source)
            if (
                not task
                or task["id"] != task_id
                or task["source"] != source.model_dump(mode="json")
            ):
                raise StoreError("advice_source_not_found", 404)
            if task["state"] != "completed":
                raise StoreError("advice_not_completed")
            advice = await _delivery(store, task, source)
            row = await store.one(
                text("""
                SELECT request->'context' AS context, receipt FROM socai2.response_advice_attempts
                 WHERE tenant_id=:tenant AND task_id=:task AND attempt=:attempt AND state='completed'
            """).bindparams(tenant=tenant, task=task_id, attempt=task["attempt"])
            )
            try:
                receipt = row["receipt"]
                plan = OperationPlan.model_validate(receipt["operation_plan"])
                expected = bind_operations(
                    AdviceContext.model_validate(row["context"]),
                    AdviceAnswer.model_validate_json(receipt["model"]["content"]),
                    advice,
                )
                if plan != expected:
                    raise ValueError("operation plan mismatch")
                return plan
            except (KeyError, TypeError, ValueError) as exc:
                raise StoreError("service_unavailable", 503) from exc

    async def _claim(self, tenant):
        async with self.transaction(tenant) as store:
            job = (
                (
                    await store.db.execute(
                        text("""
                SELECT id, source, attempt, subject_type, subject_id, version_id
                  FROM socai2.response_advice_tasks
                 WHERE tenant_id=:tenant AND schema_version=:schema AND state='queued'
                   AND subject_type = ANY(CAST(:kinds AS text[]))
                 ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
            """),
                        {
                            "tenant": tenant,
                            "schema": VERSION,
                            "kinds": list(self.projectors),
                        },
                    )
                )
                .mappings()
                .one_or_none()
            )
            if job is None:
                return None
            try:
                source = AdviceSource.model_validate(job["source"])
            except ValidationError:
                source = None
            if (
                source is None
                or source.subject_type != job["subject_type"]
                or source.subject_id != job["subject_id"]
                or _binding(source)["version"] != job["version_id"]
            ):
                code = (
                    "advice_source_invalid"
                    if source is None
                    else "advice_identity_conflict"
                )
                await store.db.execute(
                    text("""
                    UPDATE socai2.response_advice_tasks
                       SET state='failed', error_code=:code, updated_at=clock_timestamp()
                     WHERE tenant_id=:tenant AND id=:id AND state='queued'
                    """),
                    {"tenant": tenant, "id": job["id"], "code": code},
                )
                return None
            claim = _Claim(
                task_id=job["id"],
                attempt=job["attempt"] + 1,
                source=source,
                started_at=await store.now(),
            )
            params = {**claim.params(tenant), "started": claim.started_at}
            await store.db.execute(
                text("""
                UPDATE socai2.response_advice_tasks SET state='running', attempt=:attempt,
                       updated_at=:started,error_code=NULL
                 WHERE tenant_id=:tenant AND id=:id
            """),
                params,
            )
            await store.db.execute(
                text("""
                INSERT INTO socai2.response_advice_attempts(tenant_id,task_id,attempt,started_at,state)
                VALUES (:tenant,:id,:attempt,:started,'running')
            """),
                params,
            )
            return claim

    async def retry_failed(self, tenant, task_id, *, attempt: int):
        """Compare-and-set a known failed attempt. Unknown and completed tasks never qualify."""
        if not self.policy.enabled:
            raise StoreError("advice_disabled", 503)
        async with self.transaction(tenant) as store:
            result = await store.db.execute(
                text("""
                UPDATE socai2.response_advice_tasks SET state='queued',updated_at=clock_timestamp(),error_code=NULL
                 WHERE tenant_id=:tenant AND id=:id AND schema_version=:schema
                   AND state='failed' AND attempt=:attempt AND attempt < :maximum
            """),
                {
                    "tenant": tenant,
                    "id": task_id,
                    "schema": VERSION,
                    "attempt": attempt,
                    "maximum": self.policy.max_attempts,
                },
            )
            if result.rowcount != 1:
                raise StoreError("advice_retry_conflict")

    async def _project(self, tenant, claim):
        source = claim.source
        async with self.transaction(tenant, readonly=True) as store:
            current = await resolve_source(
                store, source.subject_type, source.subject_id
            )
            if current.source != source:
                return None
            view = await self.projectors[source.subject_type](store, current)
            if view.context.source != source or view.context.verdict != current.verdict:
                raise StoreError("advice_projection_mismatch", 422)
            return view

    async def _freeze(self, tenant, claim, request, view):
        async with self.transaction(tenant) as store:
            source = claim.source
            current = await resolve_source(
                store, source.subject_type, source.subject_id
            )
            if current.source != source or current.verdict != view.context.verdict:
                return None
            # Full map stays internal. Only the filtered wire is sent to the gateway.
            saved = {
                "request": request,
                "context": view.context.model_dump(mode="json"),
                "incomplete_scope": view.incomplete_scope,
                "policy": self.policy.model_dump(),
            }
            result = await store.db.execute(
                text("""
                UPDATE socai2.response_advice_attempts SET request=CAST(:snapshot AS jsonb)
                 WHERE tenant_id=:tenant AND task_id=:id AND attempt=:attempt
                   AND state='running' AND request IS NULL
            """),
                {**claim.params(tenant), "snapshot": encoded(saved).decode()},
            )
            if result.rowcount != 1:
                raise StoreError("advice_attempt_conflict")
            return (
                claim.started_at - await store.now()
            ).total_seconds() + self.policy.deadline_seconds

    async def _finish(
        self, tenant, claim, state, *, code=None, receipt=None, advice=None, plan=None
    ):
        async with self.transaction(tenant) as store:
            source = claim.source
            record = {"current_at_finish": None, "model": receipt}
            if plan is not None:
                record["operation_plan"] = plan.model_dump(mode="json")
            if advice is not None:
                try:
                    current = await resolve_source(
                        store, source.subject_type, source.subject_id
                    )
                except StoreError as exc:
                    if exc.code != "subject_not_found":
                        raise
                    record["current_at_finish"] = False
                else:
                    record["current_at_finish"] = current.source == source
            if advice is not None and any(
                getattr(advice, k) != v for k, v in source.model_dump().items()
            ):
                raise StoreError("advice_identity_conflict")
            params = {
                **claim.params(tenant),
                "state": state,
                "ended": await store.now(),
                "code": code,
                "receipt": encoded(record).decode(),
                "advice": advice.model_dump_json() if advice else None,
                "sha": digest(advice.model_dump(mode="json")) if advice else None,
            }
            task = await store.db.execute(
                text("""
                UPDATE socai2.response_advice_tasks SET state=:state,updated_at=:ended,error_code=:code
                 WHERE tenant_id=:tenant AND id=:id AND state='running' AND attempt=:attempt
            """),
                params,
            )
            attempt = await store.db.execute(
                text("""
                UPDATE socai2.response_advice_attempts SET state=:state,ended_at=:ended,error_code=:code,
                       receipt=CAST(:receipt AS jsonb),advice=CAST(:advice AS jsonb),sha256=:sha
                 WHERE tenant_id=:tenant AND task_id=:id AND state='running' AND attempt=:attempt
            """),
                params,
            )
            if task.rowcount != 1 or attempt.rowcount != 1:
                raise StoreError("advice_attempt_conflict")
        return claim.task_id

    async def run_one(self, tenant):
        """Claim at most one version. No transaction spans the remote model or tokenizer call."""
        if not self.policy.enabled or not self.projectors:
            return None
        claim = await self._claim(tenant)
        if claim is None:
            return None
        dispatched = False
        receipt = None
        try:
            view = await self._project(tenant, claim)
            if view is None:
                return await self._finish(
                    tenant, claim, "skipped", code="source_changed"
                )
            prepared = await prepare_advice(
                self,
                tenant,
                view,
                self.policy,
                claim.started_at,
                self.gateway_factory() if self.gateway_factory else None,
            )
            if prepared is None:
                return await self._finish(
                    tenant, claim, "skipped", code="no_eligible_target"
                )
            gateway, request = prepared
            remaining = await self._freeze(tenant, claim, request, view)
            if remaining is None:
                return await self._finish(
                    tenant, claim, "skipped", code="source_changed"
                )
            dispatched = True
            receipt = await execute_call(gateway, request, remaining)
        except asyncio.CancelledError:
            await self._finish(
                tenant,
                claim,
                "unknown" if dispatched else "failed",
                code="worker_cancelled",
            )
            raise
        except StoreError as exc:
            # Only internal, bounded reasons cross the job boundary.
            reason = (
                exc.code
                if exc.code
                in {
                    "model_not_configured",
                    "model_token_budget_insufficient",
                    "deadline_reached",
                    "advice_projection_mismatch",
                    "model_context_capacity_exceeded",
                }
                else "preparation_failed"
            )
            return await self._finish(
                tenant,
                claim,
                "unknown" if dispatched else "failed",
                code="generation_unknown" if dispatched else reason,
            )
        except Exception:  # noqa: BLE001 -- adapter exceptions can contain prompts and credentials
            return await self._finish(
                tenant,
                claim,
                "unknown" if dispatched else "failed",
                code="generation_unknown" if dispatched else "preparation_failed",
            )
        # Once the provider has answered, caller cancellation must not lose the
        # receipt or trigger a second provider call on a later retry.
        saving = asyncio.create_task(
            self._finalize_receipt(tenant, claim, view, receipt)
        )
        try:
            return await asyncio.shield(saving)
        except asyncio.CancelledError:
            await saving
            raise

    async def _finalize_receipt(self, tenant, claim, view, receipt):
        if receipt["error"]:
            state = "unknown" if receipt["execution"] == "unknown" else "failed"
            return await self._finish(
                tenant, claim, state, code=receipt["error"], receipt=receipt
            )
        async with self.transaction(tenant, readonly=True) as store:
            generated_at = await store.now()
        try:
            advice = parse_advice(view, receipt, generated_at)
            plan = bind_operations(
                view.context,
                AdviceAnswer.model_validate_json(receipt["content"]),
                advice,
            )
        except (ValueError, TypeError, RecursionError):
            return await self._finish(
                tenant, claim, "failed", code="invalid_response", receipt=receipt
            )
        return await self._finish(
            tenant, claim, "completed", receipt=receipt, advice=advice, plan=plan
        )
