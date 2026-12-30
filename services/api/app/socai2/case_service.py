"""New Case writers and manual execution adapter; no legacy table fallback."""
from uuid import UUID, uuid4

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.dialects.postgresql import insert

from . import case_relations
from .baseline_contracts import Actor
from .baseline_service import BaselineService
from .baseline_store import R, StoreError, digest
from .case_contracts import (
    BaselinePreparation,
)
from .investigation_answer_contracts import (
    CandidatePreview,
    MemoryAnalysisReceipt,
    MemoryAnalysisRecord,
    MemoryAnalysisRequest,
    MemoryFollowupRequest,
)
from .investigation_batch_contracts import BatchContinuationRequest, BatchRecord
from .investigation_context_contracts import (
    MemoryContextReceipt,
    MemoryContextRequest,
    PendingContextRequest,
    PreparedContext,
)
from .investigation_continuations import ContinuationPlan, read_plan
from .investigation_hindsight_contracts import (
    MemoryRefreshReceipt,
    MemoryRefreshRecord,
    MemoryRefreshRequest,
    RefreshGateway,
)
from .investigation_memory_contracts import (
    CandidateSource,
    CaseMemory,
    DirectionBasis,
    DirectionSource,
    FieldRef,
    MemoryCommand,
    MemoryReceipt,
)
from .investigation_memory_run import MemoryRunReceipt
from .investigation_reply_contracts import Reply, ReplyBody, ReplyPage
from .investigation_report_entities import ReportEntities
from .investigation_report_evidence import ExpandedEvidence, ReportEvidence
from .investigation_stage_report import (
    StageReportDraft,
    StageReportPage,
    StageReportReceipt,
    StageReportRequest,
)
from .investigation_summary_contracts import (
    SummaryEvidence,
    SummaryRef,
    SynthesisSummary,
)
from .investigation_task_memory import TaskMemoryPreview
from .investigation_task_run import TaskMemoryReceipt, TaskMemoryRuntime
from .investigation_war_room import WarRoom, WarRoomProjection
from .investigation_war_room_contracts import (
    ActionReceipt,
    AssignBody,
    ConfirmBody,
    OpenBody,
    WarRoomActions,
)
from .investigation_war_room_direction_contracts import (
    DirectionReviewBody,
    DirectionReviewPage,
)

USERS = table("users", column("id", PGUUID(as_uuid=True)), column("tenant_id", PGUUID(as_uuid=True)), schema="public")


class CaseService(BaselineService):
    def __init__(self, session_factory, *, task_memory: TaskMemoryRuntime | None = None):
        super().__init__(session_factory)
        self.task_memory = task_memory

    async def preview_result_adoption(self, tenant_id, case_id, result_id):
        from .case_adoption import read_preview
        return await read_preview(self, tenant_id, case_id, result_id)

    async def adopt_result(self, tenant_id, case_id, result_id, request, *, actor):
        from .case_adoption import adopt
        return await adopt(self, tenant_id, case_id, result_id, request, actor)

    async def create_human_assessment(self, tenant_id, case_id, request, *, actor):
        from .case_adoption import assess
        return await assess(self, tenant_id, case_id, request, actor)

    async def read_assessment_history(self, tenant_id, case_id, *, limit=20, offset=0):
        from .case_adoption import read_history
        return await read_history(self, tenant_id, case_id, limit=limit, offset=offset)

    async def update_page_data(self, tenant_id, case_id, request, *, actor):
        from .case_data import write_data
        return await write_data(self, tenant_id, case_id, request, actor)

    async def publish_evidence(self, tenant_id, case_id, request, *, actor):
        from .case_data import write_data
        return await write_data(self, tenant_id, case_id, request, actor, evidence=True)

    async def read_page_data(self, tenant_id, case_id):
        from .case_data import read_page_data
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_page_data(store, await store.case(case_id, lock=False))

    async def actor(self, store, actor):
        if actor.user_id is None:
            raise StoreError("case_actor_not_in_tenant", 403)
        exists = await store.one(select(USERS.c.id).where(USERS.c.id == actor.user_id,
            USERS.c.tenant_id == store.tenant_id))
        if not exists:
            raise StoreError("case_actor_not_in_tenant", 403)

    def allocation_policies(self):
        from .analysis_task_policy import AnalysisTaskPolicy
        from .case_allocation_policy import CaseAllocationPolicy
        return CaseAllocationPolicy.load(), AnalysisTaskPolicy.load()

    async def create_proactive_case(self, tenant_id, request, *, actor: Actor):
        from .case_preparation import create

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await create(store, request, actor)

    async def read_case_plan_start(self, tenant_id, case_id):
        from .case_plan_start import read

        async with self.transaction(tenant_id, readonly=True) as store:
            return await read(store, case_id)

    async def confirm_case_plan(self, tenant_id, case_id, request, *, actor: Actor):
        from .analysis_task_policy import AnalysisTaskPolicy
        from .case_plan_start import confirm

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await confirm(store, case_id, request, actor, AnalysisTaskPolicy.load())

    async def change_case_scope(self, tenant_id, case_id, request, *, actor: Actor):
        from .case_scope import change_scope

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await change_scope(store, case_id, request, actor)

    async def select_case_alert(self, tenant_id, case_id, request, *, actor: Actor):
        from .case_scope import select_alert

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await select_alert(store, case_id, request, actor, *self.allocation_policies())

    async def read_investigation_plan(self, tenant_id, case_id):
        from .investigation_plan import read

        async with self.transaction(tenant_id, readonly=True) as store:
            return await read(store, case_id)

    async def read_preparation(self, tenant_id, case_id):
        from .case_preparation import read

        async with self.transaction(tenant_id, readonly=True) as store:
            return await read(store, case_id)

    async def create_case(self, tenant_id, request, *, actor: Actor):
        policy, tasks = self.allocation_policies()
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await case_relations.create(store, request, actor, policy, tasks)

    async def create_incident_investigation(self, tenant_id, incident_id, request, *, actor: Actor):
        from .incident_escalation import escalate

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await escalate(store, incident_id, request.operation_key, actor, *self.allocation_policies(),
                                  request=request)

    async def evaluate_incident_escalation(self, tenant_id, incident_id, operation_key, *, actor: Actor | None = None,
                                           risk_reader=None):
        """Internal event consumer. A new diagnosis or risk revision gets a new trigger key."""
        from .case_update_scanner import AutomaticCaseActor
        from .incident_escalation import escalate

        async with self.transaction(tenant_id) as store:
            if actor is None:
                actor = AutomaticCaseActor()
            else:
                await self.actor(store, actor)
            return await escalate(store, incident_id, operation_key, actor, *self.allocation_policies(),
                                  risk_reader=risk_reader)

    async def associate(self, tenant_id, case_id, request, *, actor):
        policy, tasks = self.allocation_policies()
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await case_relations.associate(store, case_id, request, actor, policy, tasks)

    async def move_members(self, tenant_id, case_id, request, *, actor):
        policy, tasks = self.allocation_policies()
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await case_relations.move(store, case_id, request, actor, policy, tasks)

    async def change_members(self, tenant_id, case_id, request, *, actor):
        policy, tasks = self.allocation_policies()
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await case_relations.replace(store, case_id, request, actor, policy, tasks)

    async def follow_incident(self, tenant_id, case_id, request, *, actor):
        policy, tasks = self.allocation_policies()
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await case_relations.follow(store, case_id, request.incident_id, request, actor, policy, tasks)

    async def read_related_cases(self, tenant_id, case_id, *, limit=None, cursor=None):
        from .case_allocation_policy import CaseAllocationPolicy
        from .case_relationship_reader import related_cases
        policy = CaseAllocationPolicy.load()
        async with self.transaction(tenant_id, readonly=True) as store:
            return await related_cases(store, case_id, limit=policy.page_size(limit), cursor=cursor)

    async def start_case(self, tenant_id, case_id, run_id, request, *, actor):
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            now = await store.now()
        from .runtime_policy import active_policy
        policy = active_policy()
        limits = policy.case.limits(now, policy.identity)
        # Await the existing executor. No BackgroundTasks, worker or automatic
        # successor. A client can read Run state while this request is active.
        await self.start_full(tenant_id, case_id, run_id, request, actor=actor, limits=limits)
        return await self.read_run(tenant_id, case_id, run_id)

    async def prepare_baseline(self, tenant_id, case_id, request, *, actor):
        """Explicit user refresh after new human/source facts, without a queue."""
        intent = digest({"actor": str(actor.user_id), "request": request.model_dump(mode="json")})
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            cas = await store.case(case_id)
            prior = await store.receipt(case_id, request.operation_key, "baseline_prepared")
            if prior:
                if prior["request_hash"] != intent:
                    raise StoreError("operation_key_conflict")
                return BaselinePreparation.model_validate(prior["outcome"])
            if cas["scope_revision"] != request.expected_scope_revision:
                raise StoreError("case_scope_revision_conflict")
            if cas["handling_status"] == "resolved":
                raise StoreError("resolved_case_start_policy_not_enabled")
            members = await store.members(case_id)
            if not members:
                raise StoreError("baseline_scope_empty")
            if len(members) > 200:
                raise StoreError("case_member_limit_exceeded", 422)
            pending = await store.one(select(R).where(*store.where(R, R.c.case_id == case_id,
                R.c.kind == "baseline", R.c.state == "pending_update")).with_for_update())
            if pending and pending["scope_revision"] != cas["scope_revision"]:
                raise StoreError("baseline_scope_revision_conflict")
            run_id = pending["id"] if pending else uuid4()
            if pending is None:
                now = await store.now()
                await store.db.execute(insert(R).values(id=run_id, tenant_id=tenant_id, case_id=case_id,
                    kind="baseline", title="完整基础调查", purpose="根据当前材料和人工确认重新调查整案",
                    trigger="manual", scope_revision=cas["scope_revision"], scope_updated_at=cas["business_updated_at"],
                    scope_kind="whole_case", state="pending_update", requested_by=actor.user_id, requested_at=now))
                await store.refresh_members(case_id, run_id)
            out = BaselinePreparation(case_id=case_id, scope_revision=cas["scope_revision"],
                pending_run_id=run_id, created=pending is None)
            await store.event(case_id, request.operation_key, actor.snapshot(), "baseline_prepared",
                {"request_hash": intent, "outcome": out.model_dump(mode="json")},
                [("run_id", run_id, None, {"state": "pending_update", "created": out.created})])
            return out

    async def read_cases(self, tenant_id, query):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            return await CaseReader(store).queue(query)

    async def read_case(self, tenant_id, case_id):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            return await CaseReader(store).case(case_id)

    async def read_attack_chain(self, tenant_id, case_id, *, run_id=None, version_id=None):
        from .case_attack_store import read
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read(store, case_id, run_id, version_id)

    async def suggest_attack_focus(self, tenant_id, case_id, *, run_id, version_id, gateway=None):
        from .case_attack_focus import suggest
        return await suggest(self, tenant_id, case_id, run_id, version_id, gateway)

    async def review_attack_chain(self, tenant_id, case_id, request, *, actor):
        from .case_attack_review import review
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await review(store, case_id, request, actor)

    async def read_info_summary(self, tenant_id, case_id):
        from .case_info import read_info_summary
        return await read_info_summary(self, tenant_id, case_id)

    async def read_history(self, tenant_id, case_id, *, limit=20, cursor=None):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            return await CaseReader(store).history(case_id, limit=limit, cursor=cursor)

    async def read_run(self, tenant_id, case_id, run_id):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            return await CaseReader(store).run(case_id, run_id)

    async def read_investigation_catalog(self, tenant_id, case_id, run_id):
        from .investigation_catalog import build_catalog
        async with self.transaction(tenant_id, readonly=True) as store:
            context_id, context = await store.read_context_record(case_id, run_id)
            return build_catalog(run_id, context_id, context)

    async def write_investigation_memory(
        self, tenant_id: UUID, case_id: UUID, request: MemoryCommand, *, actor: Actor
    ) -> MemoryReceipt:
        from .investigation_memory_store import write_memory
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await write_memory(store, case_id, request, actor)

    async def read_investigation_memory(
        self, tenant_id: UUID, case_id: UUID, *, sequence: int | None = None
    ) -> CaseMemory:
        from .investigation_memory_store import read_memory
        async with self.transaction(tenant_id, readonly=True) as store:
            await store.case(case_id, lock=False)
            return await read_memory(store, case_id, sequence)

    async def read_successor_handoff(self, tenant_id: UUID, case_id: UUID) -> dict | None:
        """Read the exact prior-Case versions bound at allocation, outside this Case's memory."""
        from .case_successor_handoff import read_handoff
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_handoff(store, case_id)

    async def read_investigation_continuations(
        self, tenant_id: UUID, case_id: UUID, run_id: UUID
    ) -> ContinuationPlan | None:
        """Read only what this Run linked, without inferring from later changes."""
        async with self.transaction(tenant_id, readonly=True) as store:
            _, context = await store.read_context_record(case_id, run_id)
            return read_plan(context)

    async def preview_investigation_task_memory(
        self, tenant_id: UUID, case_id: UUID, task_id: UUID, run_id: UUID, *, actor: Actor
    ) -> TaskMemoryPreview:
        from .investigation_task_memory import preview
        if not isinstance(actor, Actor) or not isinstance(actor.user_id, UUID):
            raise StoreError("case_actor_not_in_tenant", 403)
        async with self.transaction(tenant_id, readonly=True) as store:
            await self.actor(store, actor)
            return await preview(store, case_id, task_id, run_id)

    async def run_investigation_task_memory(
        self, tenant_id: UUID, case_id: UUID, task_id: UUID, run_id: UUID, *, actor: Actor
    ) -> TaskMemoryReceipt:
        from .investigation_task_run import run_task
        return await run_task(self, tenant_id, case_id, task_id, run_id, actor)

    async def read_investigation_task_memory(
        self, tenant_id: UUID, case_id: UUID, task_id: UUID, run_id: UUID
    ) -> TaskMemoryReceipt:
        from .investigation_task_run import read_task
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_task(store, case_id, task_id, run_id)

    async def prepare_pending_investigation_context(
        self, tenant_id: UUID, case_id: UUID, request: PendingContextRequest, *,
        actor: Actor, profile_path, workflow,
    ) -> MemoryContextReceipt:
        from .investigation_context import prepare_context
        return await prepare_context(self, tenant_id, case_id, request, actor, profile_path, workflow)

    async def prepare_investigation_context(
        self, tenant_id: UUID, case_id: UUID, request: MemoryContextRequest, *,
        actor: Actor, profile_path, workflow,
    ) -> MemoryContextReceipt:
        from .investigation_context import prepare_context
        return await prepare_context(self, tenant_id, case_id, request, actor, profile_path, workflow)

    async def read_investigation_context(
        self, tenant_id: UUID, case_id: UUID, artifact_id: UUID
    ) -> PreparedContext:
        from .investigation_context import read_context
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_context(store, case_id, artifact_id)

    async def run_investigation_memory(
        self, tenant_id: UUID, case_id: UUID, request: MemoryContextRequest | PendingContextRequest, *,
        actor: Actor, profile_path, workflow, gateway=None,
    ) -> MemoryRunReceipt:
        from .investigation_memory_run import run_memory
        return await run_memory(
            self, tenant_id, case_id, request, actor=actor, profile_path=profile_path,
            workflow=workflow, gateway=gateway,
        )

    async def read_investigation_memory_run(
        self, tenant_id: UUID, case_id: UUID, prepared_artifact_id: UUID,
    ) -> MemoryRunReceipt:
        from .investigation_memory_run import read_memory_run
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_memory_run(store, case_id, prepared_artifact_id)

    async def analyze_investigation_context(
        self, tenant_id: UUID, case_id: UUID, request: MemoryAnalysisRequest, *,
        actor: Actor, gateway=None,
    ) -> MemoryAnalysisReceipt:
        from .investigation_answers import analyze_context
        return await analyze_context(self, tenant_id, case_id, request, actor, gateway)

    async def supplement_investigation_analysis(
        self, tenant_id: UUID, case_id: UUID, request: MemoryFollowupRequest, *,
        actor: Actor, gateway=None,
    ) -> MemoryAnalysisReceipt:
        from .investigation_answers import analyze_context
        return await analyze_context(self, tenant_id, case_id, request, actor, gateway)

    async def read_investigation_analysis(
        self, tenant_id: UUID, case_id: UUID, analysis_id: UUID
    ) -> MemoryAnalysisRecord:
        from .investigation_answer_store import read_analysis
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_analysis(store, case_id, analysis_id)

    async def refresh_investigation_question(
        self, tenant_id: UUID, case_id: UUID, request: MemoryRefreshRequest, *,
        actor: Actor, gateway: RefreshGateway | None = None,
    ) -> MemoryRefreshReceipt:
        from .investigation_hindsight import refresh_question
        return await refresh_question(self, tenant_id, case_id, request, actor, gateway)

    async def read_investigation_refresh(
        self, tenant_id: UUID, case_id: UUID, refresh_id: UUID,
    ) -> MemoryRefreshRecord:
        from .investigation_hindsight_store import read_refresh
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_refresh(store, case_id, refresh_id)

    async def read_investigation_disputes(
        self, tenant_id: UUID, case_id: UUID, source: DirectionSource, question_id: UUID
    ) -> DirectionBasis:
        from .investigation_memory_store import current_disputes, read_memory
        async with self.transaction(tenant_id, readonly=True) as store:
            case = await store.case(case_id, lock=False)
            state = await read_memory(store, case_id)
            return await current_disputes(store, case, state, source, question_id, lock=False)

    async def analyze_investigation_batches(
        self, tenant_id: UUID, case_id: UUID, request: MemoryAnalysisRequest, *,
        actor: Actor, gateway=None,
    ) -> MemoryAnalysisReceipt:
        from .investigation_batches import analyze_batches
        return await analyze_batches(self, tenant_id, case_id, request, actor, gateway)

    async def read_investigation_batches(
        self, tenant_id: UUID, case_id: UUID, analysis_id: UUID
    ) -> BatchRecord:
        from .investigation_batch_store import read_batches
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_batches(store, case_id, analysis_id)

    async def continue_investigation_batches(
        self, tenant_id: UUID, case_id: UUID, request: BatchContinuationRequest, *,
        actor: Actor, gateway=None,
    ) -> MemoryAnalysisReceipt:
        from .investigation_batches import analyze_batches
        if not isinstance(request, BatchContinuationRequest):
            raise StoreError("memory_batch_continuation_required", 422)
        return await analyze_batches(self, tenant_id, case_id, request, actor, gateway)

    async def read_investigation_candidate(
        self, tenant_id: UUID, case_id: UUID, source: CandidateSource, question_id: UUID
    ) -> CandidatePreview:
        from .investigation_candidates import current_candidate
        from .investigation_memory_store import read_memory
        async with self.transaction(tenant_id, readonly=True) as store:
            case = await store.case(case_id, lock=False)
            state = await read_memory(store, case_id)
            return await current_candidate(store, case, state, source, question_id, lock=False)

    async def read_investigation_summary(
        self, tenant_id: UUID, case_id: UUID, reference: SummaryRef
    ) -> SynthesisSummary:
        from .investigation_summary import read_summary
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_summary(store, case_id, reference)

    async def expand_investigation_summary(
        self, tenant_id: UUID, case_id: UUID, reference: SummaryRef
    ) -> list[SummaryEvidence]:
        from .investigation_summary import expand_summary
        async with self.transaction(tenant_id, readonly=True) as store:
            return await expand_summary(store, case_id, reference)

    async def read_investigation_war_room(
        self, tenant_id: UUID, case_id: UUID, *, sequence: int | None = None,
        since_sequence: int | None = None,
    ) -> WarRoom:
        from .investigation_memory_store import read_memory
        async with self.transaction(tenant_id, readonly=True) as store:
            await store.case(case_id, lock=False)
            projection = WarRoomProjection(since_sequence)
            state = await read_memory(store, case_id, sequence, on_change=projection.observe)
            return projection.finish(state)

    async def read_war_room_actions(
        self, tenant_id: UUID, case_id: UUID, *, actor: Actor
    ) -> WarRoomActions:
        from .investigation_war_room_actions import read_actions
        async with self.transaction(tenant_id, readonly=True) as store:
            await self.actor(store, actor)
            return await read_actions(store, case_id, actor)

    async def accept_recheck(self, tenant_id, case_id, question_id, body, *, actor):
        from .investigation_question_work import accept_recheck
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await accept_recheck(store, case_id, question_id, body, actor)

    async def read_recheck(self, tenant_id, case_id, question_id, work_id):
        from .investigation_question_work import read_recheck
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_recheck(store, case_id, question_id, work_id)

    async def answer_recheck(self, tenant_id, case_id, question_id, work_id, body, *, actor):
        from .investigation_question_work import answer_recheck
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await answer_recheck(store, case_id, question_id, work_id, body, actor)

    async def apply_war_room_action(
        self, tenant_id: UUID, case_id: UUID, body: OpenBody | AssignBody | ConfirmBody,
        *, actor: Actor, question_id: UUID | None = None,
    ) -> ActionReceipt:
        from .investigation_war_room_actions import apply_action
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await apply_action(store, case_id, body, actor, question_id=question_id)

    async def read_war_room_replies(
        self, tenant_id: UUID, case_id: UUID, *, actor: Actor, limit: int = 20, offset: int = 0,
    ) -> ReplyPage:
        from .investigation_replies import read_replies
        async with self.transaction(tenant_id, readonly=True) as store:
            await self.actor(store, actor)
            return await read_replies(store, case_id, actor, limit=limit, offset=offset)

    async def reply_to_war_room(
        self, tenant_id: UUID, case_id: UUID, body: ReplyBody, *, actor: Actor
    ) -> Reply:
        from .investigation_replies import save_reply
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await save_reply(store, case_id, actor, body)

    async def read_war_room_stage_reports(
        self, tenant_id: UUID, case_id: UUID, *, report_id: UUID | None = None,
    ) -> StageReportPage:
        from .investigation_stage_report_store import read_stage_reports
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_stage_reports(store, case_id, report_id=report_id)

    async def read_war_room_direction_reviews(
        self, tenant_id: UUID, case_id: UUID, *, question_id: UUID | None = None,
    ) -> DirectionReviewPage:
        from .investigation_war_room_directions import read_direction_reviews
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_direction_reviews(store, case_id, question_id=question_id)

    async def apply_war_room_direction_review(
        self, tenant_id: UUID, case_id: UUID, question_id: UUID, body: DirectionReviewBody,
        *, actor: Actor,
    ) -> ActionReceipt:
        from .investigation_war_room_directions import apply_direction_review
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await apply_direction_review(store, case_id, question_id, body, actor)

    async def prepare_investigation_stage_report(
        self, tenant_id: UUID, case_id: UUID, request: StageReportRequest, *, actor: Actor
    ) -> StageReportReceipt:
        from .investigation_stage_report_store import prepare_stage_report
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await prepare_stage_report(store, case_id, request, actor)

    async def read_investigation_stage_report(
        self, tenant_id: UUID, case_id: UUID, report_id: UUID
    ) -> StageReportDraft:
        from .investigation_stage_report_store import read_stage_report
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_stage_report(store, case_id, report_id)

    async def read_investigation_report_evidence(
        self, tenant_id: UUID, case_id: UUID, report_id: UUID
    ) -> ReportEvidence:
        from .investigation_report_evidence import report_evidence
        draft = await self.read_investigation_stage_report(tenant_id, case_id, report_id)
        return report_evidence(draft)

    async def expand_investigation_report_evidence(
        self, tenant_id: UUID, case_id: UUID, report_id: UUID, field: FieldRef
    ) -> ExpandedEvidence:
        from .investigation_report_evidence import expand_report_evidence
        from .investigation_stage_report_store import read_stage_report
        async with self.transaction(tenant_id, readonly=True) as store:
            draft = await read_stage_report(store, case_id, report_id)
            return await expand_report_evidence(store, draft, field)

    async def read_investigation_report_entities(
        self, tenant_id: UUID, case_id: UUID, report_id: UUID
    ) -> ReportEntities:
        from .investigation_report_entities import report_entities
        from .investigation_stage_report_store import read_stage_report
        async with self.transaction(tenant_id, readonly=True) as store:
            draft = await read_stage_report(store, case_id, report_id)
            return await report_entities(store, draft)

    async def experience_recommendations(self, tenant_id):
        from .experience_publication import selectable_conditions
        from .experience_recommendations import recommendations

        async with self.transaction(tenant_id, readonly=True) as store:
            page = await recommendations(store)
        return page.model_copy(update={"items": [
            row.model_copy(update={"selectable_conditions": selectable_conditions(row)})
            for row in page.items
        ]})

    async def experience_publications(self, tenant_id):
        from .experience_publication import publications

        async with self.transaction(tenant_id, readonly=True) as store:
            return await publications(store)

    async def publish_experience(self, tenant_id, body, *, actor):
        from .experience_publication import publish

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await publish(store, body, actor)

    async def withdraw_experience(self, tenant_id, body, *, actor):
        from .experience_publication import withdraw

        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await withdraw(store, body, actor)

    async def case_reports(self, tenant_id, case_id, result_id, report_id=None):
        from . import case_report_editions as reports
        async with self.transaction(tenant_id, readonly=True) as store:
            await store.case(case_id, lock=False)
            if report_id:
                return await reports.read(store, case_id, result_id, report_id)
            items = await reports.editions(store, case_id, result_id)
            if not items:
                # Older results keep their original reports. A read never creates an edition.
                await reports.load_sources(store, case_id, result_id)
            return reports.CaseReportPage(case_id=case_id, result_id=result_id, items=items)

    async def review_case_report(self, tenant_id, case_id, result_id, body, *, actor):
        from .case_report_review import review
        async with self.transaction(tenant_id) as store:
            await self.actor(store, actor)
            return await review(store, case_id, result_id, body, actor)

    async def read_result(self, tenant_id, case_id, result_id):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            return await CaseReader(store).result(case_id, result_id)

    async def read_artifact(self, tenant_id, case_id, run_id, artifact_id):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            if run_id is None:
                await store.case(case_id, lock=False)
            else:
                await CaseReader(store).run_row(case_id, run_id)
            return await CaseReader(store).artifact(case_id, run_id, artifact_id)

    async def read_activities(self, tenant_id, case_id, *, limit=50, offset=0):
        from .case_reader import CaseReader
        async with self.transaction(tenant_id, readonly=True) as store:
            return await CaseReader(store).activities(case_id, limit=limit, offset=offset)

    async def read_frozen_material(self, tenant_id, case_id, run_id, material_id):
        async with self.transaction(tenant_id, readonly=True) as store:
            return await store.read_material(case_id, run_id, material_id)
