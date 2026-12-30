"""External Case allocation, queries and explicit business operations."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime

from investigation_http.analysis_submission_contracts import (
    AnalysisTaskReceipt,
    InvestigateBody,
)
from investigation_http.case_allocation_contracts import (
    CaseAllocationReceipt,
    CaseMoveReceipt,
    CaseReplacementReceipt,
    RelatedCasePage,
)
from investigation_http.case_info_contracts import CaseInfoSummary
from investigation_http.contracts import (
    ActionReceipt,
    ArtifactContent,
    AssessmentHistory,
    AssignBody,
    AssignmentState,
    AssociationRequest,
    CaseAlertSelection,
    CaseCloseRequest,
    CaseCreate,
    CaseDataReceipt,
    CaseDataUpdate,
    CaseDetail,
    CaseInvestigationPlan,
    CaseLifecycleRequest,
    CaseManagementReceipt,
    CaseManagementUpdate,
    CaseManagementView,
    CaseMetric,
    CasePageData,
    CasePlanConfirm,
    CasePlanStart,
    CasePreparation,
    CaseQueuePage,
    CaseQueueQuery,
    CaseReportEdition,
    CaseReportPage,
    CaseScopeChange,
    CaseSelectedAlert,
    CaseSort,
    ChainReviewReceipt,
    ChainReviewRequest,
    ChainView,
    Classification,
    ConfirmBody,
    ConfirmReceipt,
    DirectionReviewBody,
    DirectionReviewPage,
    EvidencePublish,
    HistoryPage,
    HumanAssessmentReceipt,
    HumanAssessmentRequest,
    MemberChange,
    MoveMembers,
    OpenBody,
    OpenReceipt,
    ProactiveCaseCreate,
    RecheckBody,
    RecheckWork,
    RecordPage,
    Reply,
    ReplyBody,
    ReplyPage,
    ResultAdoptionPreview,
    ResultAdoptionReceipt,
    ResultAdoptionRequest,
    ReviewReport,
    Severity,
    SortOrder,
    StageReportPage,
    WarRoom,
    WarRoomActions,
    WorkStatus,
    WriteAnswer,
)
from investigation_http.dependencies import (
    CurrentUser,
    analysis_submission_service,
    require_permission,
)
from investigation_http.dependencies import case_service as get_service
from investigation_http.errors import (
    actor,
    check_query,
    invoke,
    invoke_record,
    query_input,
)
from investigation_http.ports import AnalysisSubmissions, CaseOperations
from investigation_http.record_links import comparison_links, directory_links
from investigation_http.run_record_contracts import (
    RecordError,
    RecordValidationError,
    ResultDetailWithComparison,
    RunDetailWithDirectories,
)

ReadUser = Annotated[CurrentUser, Depends(require_permission("cases:read"))]
WriteUser = Annotated[CurrentUser, Depends(require_permission("cases:write"))]
Service = Annotated[CaseOperations, Depends(get_service)]
router = APIRouter(prefix="/socai2/cases", tags=["socai2-cases"])
ALLOCATION_RESPONSES = {
    404: {"model": RecordError, "description": "案件、所选告警或事件不存在"},
    409: {"model": RecordError, "description": "operation_conflict / scope_conflict / subject_closed / empty_scope，或来源与续建关系不满足要求"},
    422: {"model": RecordError | RecordValidationError, "description": "invalid_input，或请求字段校验detail数组"},
    503: {"model": RecordError, "description": "service_unavailable；保存未确认时沿原operation_key重放"},
}


@router.post("/proactive", response_model=CasePreparation, status_code=201, responses=ALLOCATION_RESPONSES)
async def create_proactive_case(request: Request, body: ProactiveCaseCreate, user: WriteUser, service: Service):
    """主动立案并登记准备项，暂不发起正式调查。"""
    check_query(request, set())
    return await invoke_record(service.create_proactive_case(user.tenant_id, body, actor=actor(user)))


@router.get("/{case_id}/plan-start", response_model=CasePlanStart, responses=ALLOCATION_RESPONSES)
async def read_case_plan_start(request: Request, case_id: UUID, user: ReadUser, service: Service):
    """读取当前范围的计划启动状态、人工补写及已落库报告。"""
    check_query(request, set())
    return await invoke_record(service.read_case_plan_start(user.tenant_id, case_id))


@router.post("/{case_id}/plan-start", response_model=CasePlanStart, responses=ALLOCATION_RESPONSES)
async def confirm_case_plan(request: Request, case_id: UUID, body: CasePlanConfirm, user: WriteUser, service: Service):
    """确认当前主动调查计划并登记正式首轮任务。"""
    check_query(request, set())
    return await invoke_record(service.confirm_case_plan(user.tenant_id, case_id, body, actor=actor(user)))


@router.post("/{case_id}/scope", response_model=CasePreparation, responses=ALLOCATION_RESPONSES)
async def change_case_scope(request: Request, case_id: UUID, body: CaseScopeChange, user: WriteUser, service: Service):
    """按当前范围和计划版本调整调查对象、时间窗或确认扩围建议。"""
    check_query(request, set())
    return await invoke_record(service.change_case_scope(user.tenant_id, case_id, body, actor=actor(user)))


@router.post("/{case_id}/select-alert", response_model=CaseSelectedAlert, responses=ALLOCATION_RESPONSES)
async def select_case_alert(request: Request, case_id: UUID, body: CaseAlertSelection, user: WriteUser, service: Service):
    """从当前计划中显式选入一条带材料版本的告警。"""
    check_query(request, set())
    return await invoke_record(service.select_case_alert(user.tenant_id, case_id, body, actor=actor(user)))


@router.get("/{case_id}/investigation-plan", response_model=CaseInvestigationPlan, responses=ALLOCATION_RESPONSES)
async def read_investigation_plan(request: Request, case_id: UUID, user: ReadUser, service: Service):
    """读取当前范围的调查计划、关联观察与缺口。"""
    check_query(request, set())
    return await invoke_record(service.read_investigation_plan(user.tenant_id, case_id))


@router.get("/{case_id}/preparation", response_model=CasePreparation, responses=ALLOCATION_RESPONSES)
async def read_preparation(request: Request, case_id: UUID, user: ReadUser, service: Service):
    """读取发起方式和当前主动调查范围。"""
    check_query(request, set())
    return await invoke_record(service.read_preparation(user.tenant_id, case_id))


@router.post("", response_model=CaseAllocationReceipt, status_code=201, responses=ALLOCATION_RESPONSES)
async def create_case(request: Request, body: CaseCreate, user: WriteUser, service: Service):
    """创建并按容量分配，返回各案版本及真实首轮任务；受理不等于调查完成。"""
    check_query(request, set())
    return await invoke_record(service.create_case(user.tenant_id, body, actor=actor(user)))


@router.get("", response_model=CaseQueuePage)
async def case_queue(
    user: ReadUser,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    handling_status: WorkStatus | None = None,
    severity: Severity | None = None,
    owner_id: UUID | None = None,
    assignment_state: AssignmentState | None = None,
    metric: CaseMetric | None = None,
    classification: Classification | Literal["not_set"] | None = None,
    time_from: AwareDatetime | None = None,
    time_to: AwareDatetime | None = None,
    sort_by: CaseSort | None = None,
    sort_order: SortOrder | None = None,
):
    query = query_input(CaseQueueQuery,
        limit=limit,
        cursor=cursor,
        q=q,
        handling_status=handling_status,
        severity=severity,
        owner_id=owner_id,
        assignment_state=assignment_state,
        metric=metric,
        classification=classification,
        time_from=time_from,
        time_to=time_to,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return await invoke(service.read_cases(user.tenant_id, query))


@router.get("/{case_id}", response_model=CaseDetail)
async def case_detail(case_id: UUID, user: ReadUser, service: Service):
    return await invoke(service.read_case(user.tenant_id, case_id))


@router.get("/{case_id}/war-room", response_model=WarRoom, responses={
    404: {"model": RecordError, "description": "案件或指定记忆位置不存在"},
    409: {"model": RecordError, "description": "案内记忆未通过核对"},
    422: {"model": RecordError | RecordValidationError, "description": "查询参数或比较区间无效"},
    503: {"model": RecordError, "description": "调查记忆读取服务不可用"},
}, summary="读取本案 War Room 的判断、变化与待跟进问题")
async def case_war_room(
    request: Request, case_id: UUID, user: ReadUser, service: Service,
    sequence: Annotated[int | None, Query(ge=1, description="截止的案内记忆序号，省略时读取最新位置")] = None,
    since_sequence: Annotated[int | None, Query(ge=0, description="不含起点，0 表示从头查看，省略时按最近正式回答确定")] = None,
):
    check_query(request, {"sequence", "since_sequence"})
    return await invoke_record(service.read_investigation_war_room(
        user.tenant_id, case_id, sequence=sequence, since_sequence=since_sequence,
    ))


ACTION_RESPONSES = {
    404: {"model": RecordError, "description": "案件、原题或办理人不可用"},
    409: {"model": RecordError, "description": "操作键冲突、案件已结、选项或版本已变化"},
    422: {"model": RecordError | RecordValidationError, "description": "请求或逐项核查不符合要求"},
    503: {"model": RecordError, "description": "服务或人员配置不可用，提交结果未知时先回读"},
}


@router.get("/{case_id}/war-room/actions", response_model=WarRoomActions,
            responses=ACTION_RESPONSES, summary="读取本案可提问题、办理人与当前可核准的候选")
async def war_room_actions(request: Request, case_id: UUID, user: ReadUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.read_war_room_actions(user.tenant_id, case_id, actor=actor(user)))


@router.get("/{case_id}/war-room/stage-reports", response_model=StageReportPage, responses={
    404: {"model": RecordError, "description": "案件或指定阶段稿不存在"},
    409: {"model": RecordError, "description": "冻结目录或阶段稿校验失败"},
    422: {"model": RecordError | RecordValidationError, "description": "查询参数无效"},
    503: {"model": RecordError, "description": "调查记忆读取服务不可用"},
}, summary="查阅本案已保存的最近一份或指定阶段稿")
async def war_room_stage_reports(
    request: Request, case_id: UUID, user: ReadUser, service: Service, report_id: UUID | None = None,
):
    check_query(request, {"report_id"})
    return await invoke_record(service.read_war_room_stage_reports(
        user.tenant_id, case_id, report_id=report_id,
    ))


@router.get("/{case_id}/war-room/direction-reviews", response_model=DirectionReviewPage,
            responses=ACTION_RESPONSES, summary="读取本案原题的证据方向分歧和历史复核")
async def war_room_direction_reviews(
    request: Request, case_id: UUID, user: ReadUser, service: Service, question_id: UUID | None = None,
):
    check_query(request, {"question_id"})
    return await invoke_record(service.read_war_room_direction_reviews(
        user.tenant_id, case_id, question_id=question_id,
    ))


@router.post("/{case_id}/war-room/questions/{question_id}/direction-reviews",
             response_model=ActionReceipt, responses=ACTION_RESPONSES,
             summary="逐项复核原题证据方向并保存人工答复")
async def war_room_apply_direction_review(
    request: Request, case_id: UUID, question_id: UUID, body: DirectionReviewBody,
    user: WriteUser, service: Service,
):
    check_query(request, set())
    return await invoke_record(service.apply_war_room_direction_review(
        user.tenant_id, case_id, question_id, body, actor=actor(user),
    ))


RECHECKS = "/{case_id}/war-room/questions/{question_id}/rechecks"


@router.post(RECHECKS, status_code=202, response_model=RecheckWork, responses=ACTION_RESPONSES,
             summary="按当前依据受理原题复核")
async def accept_recheck(request: Request, case_id: UUID, question_id: UUID, body: RecheckBody,
                         user: WriteUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.accept_recheck(
        user.tenant_id, case_id, question_id, body, actor=actor(user)))


@router.get(RECHECKS + "/{work_id}", response_model=RecheckWork, responses=ACTION_RESPONSES,
            summary="查看原题复核依据和工作进度")
async def read_recheck(request: Request, case_id: UUID, question_id: UUID, work_id: UUID,
                       user: ReadUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.read_recheck(user.tenant_id, case_id, question_id, work_id))


@router.post(RECHECKS + "/{work_id}/answer", response_model=RecheckWork, responses=ACTION_RESPONSES,
             summary="保存原题复核答复和已核依据")
async def answer_recheck(request: Request, case_id: UUID, question_id: UUID, work_id: UUID,
                         body: WriteAnswer, user: WriteUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.answer_recheck(
        user.tenant_id, case_id, question_id, work_id, body, actor=actor(user)))


@router.post("/{case_id}/war-room/questions/{question_id}/investigate", response_model=AnalysisTaskReceipt,
             status_code=202, responses=ACTION_RESPONSES, summary="受理本案原题调查，返回原任务查询地址")
async def war_room_investigate(
    request: Request, case_id: UUID, question_id: UUID, body: InvestigateBody, user: WriteUser,
    service: Annotated[AnalysisSubmissions, Depends(analysis_submission_service)],
):
    """仅受理本题。实际尝试读同案任务，核查范围与候选读最新办理视图，正式答复另行确认。"""
    check_query(request, set())
    return await invoke_record(service.investigate_question(
        user.tenant_id, case_id, question_id, body, actor_id=actor(user).user_id))


@router.post("/{case_id}/war-room/questions", response_model=OpenReceipt,
             responses=ACTION_RESPONSES, summary="在本案提问并登记首任跟进人")
async def war_room_open(
    request: Request, case_id: UUID, body: OpenBody, user: WriteUser, service: Service,
):
    """可直接提问、选择基础题或按原题版追问。省略跟进人时由提出人跟进。登记不启动调查。"""
    check_query(request, set())
    return await invoke_record(service.apply_war_room_action(
        user.tenant_id, case_id, body, actor=actor(user),
    ))


@router.post("/{case_id}/war-room/questions/{question_id}/assign", response_model=ActionReceipt,
             responses=ACTION_RESPONSES, summary="分派、改派或清空本题办理人")
async def war_room_assign(
    request: Request, case_id: UUID, question_id: UUID, body: AssignBody, user: WriteUser, service: Service,
):
    check_query(request, set())
    return await invoke_record(service.apply_war_room_action(
        user.tenant_id, case_id, body, actor=actor(user), question_id=question_id,
    ))


@router.post("/{case_id}/war-room/questions/{question_id}/confirm", response_model=ConfirmReceipt,
             responses=ACTION_RESPONSES, summary="按题版和逐项人工核查确认本案原题候选")
async def war_room_confirm(
    request: Request, case_id: UUID, question_id: UUID, body: ConfirmBody, user: WriteUser, service: Service,
):
    check_query(request, set())
    return await invoke_record(service.apply_war_room_action(
        user.tenant_id, case_id, body, actor=actor(user), question_id=question_id,
    ))


REPLY_RESPONSES = {
    404: {"model": RecordError, "description": "案件或原题不存在"},
    409: {"model": RecordError, "description": "操作键冲突、案件已结或回应目标已换版"},
    422: {"model": RecordError | RecordValidationError, "description": "分页、回应目标或正文不符合要求"},
    503: {"model": RecordError, "description": "回应服务不可用，提交结果未知时先回读"},
}


@router.get("/{case_id}/war-room/replies", response_model=ReplyPage,
            responses=REPLY_RESPONSES, summary="按本案读取整案判断和原题各版的人工回应")
async def war_room_replies(
    request: Request, case_id: UUID, user: ReadUser, service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    check_query(request, {"limit", "offset"})
    return await invoke_record(service.read_war_room_replies(
        user.tenant_id, case_id, actor=actor(user), limit=limit, offset=offset,
    ))


@router.post("/{case_id}/war-room/replies", response_model=Reply,
             responses=REPLY_RESPONSES, summary="向本案当前判断或指定原题的当前版本追加人工回应")
async def war_room_reply(
    request: Request, case_id: UUID, body: ReplyBody, user: WriteUser, service: Service,
):
    check_query(request, set())
    return await invoke_record(service.reply_to_war_room(
        user.tenant_id, case_id, body, actor=actor(user),
    ))


@router.get("/{case_id}/info-summary", response_model=CaseInfoSummary, responses={
    404: {"model": RecordError, "description": "案件不存在"},
    422: {"model": RecordError | RecordValidationError, "description": "请求无效"},
    503: {"model": RecordError, "description": "案件资料摘要读取服务不可用"},
}, summary="读取案件资料摘要")
async def case_info_summary(request: Request, case_id: UUID, user: ReadUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.read_info_summary(user.tenant_id, case_id))


@router.get("/{case_id}/attack-chain", response_model=ChainView, summary="查看本案攻击链路", responses={
    404: {"model": RecordError, "description": "案件或所选轮次、版本不存在"},
    409: {"model": RecordError, "description": "链路与调查依据不一致"},
    422: {"model": RecordError | RecordValidationError, "description": "固定版本须指定运行"},
})
async def case_attack_chain(request: Request, case_id: UUID, user: ReadUser, service: Service,
                            run_id: UUID | None = None, version_id: UUID | None = None):
    check_query(request, {"run_id", "version_id"})
    return await invoke_record(service.read_attack_chain(
        user.tenant_id, case_id, run_id=run_id, version_id=version_id))


@router.post("/{case_id}/attack-chain/reviews", response_model=ChainReviewReceipt,
             summary="复核当前攻击链路的一项活动或联系", responses={
    404: {"model": RecordError, "description": "案件不存在"},
    409: {"model": RecordError, "description": "案件、链路版本、操作键或证据已变化"},
    422: {"model": RecordError | RecordValidationError, "description": "复核目标、决定或依据不匹配"},
})
async def review_attack_chain(request: Request, case_id: UUID, body: ChainReviewRequest,
                              user: WriteUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.review_attack_chain(
        user.tenant_id, case_id, body, actor=actor(user)))


@router.get("/{case_id}/related-cases", response_model=RelatedCasePage, responses={
    404: {"model": RecordError, "description": "case_not_found"},
    409: {"model": RecordError, "description": "cursor_stale：关联集合或顺序变化，重新读取第一页"},
    422: {"model": RecordError | RecordValidationError, "description": "invalid_input / invalid_cursor，或字段校验detail数组"},
    503: {"model": RecordError, "description": "service_unavailable"},
}, summary="查询容量续建及共享事件关联案件")
async def related_cases(
    request: Request, case_id: UUID, user: ReadUser, service: Service,
    limit: Annotated[int | None, Query(ge=1, description="单页条数，省略时采用配置默认值；最大值由同一配置限制。")] = None,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    """续建组优先、共享事件组其次，同Case去重并保留两种来源；只读，不改变事件接收目标。"""
    check_query(request, {"limit", "cursor"})
    return await invoke_record(service.read_related_cases(user.tenant_id, case_id, limit=limit, cursor=cursor))


@router.patch("/{case_id}/page-data", response_model=CaseDataReceipt)
async def update_page_data(
    case_id: UUID, body: CaseDataUpdate, user: WriteUser, service: Service
):
    return await invoke(
        service.update_page_data(user.tenant_id, case_id, body, actor=actor(user))
    )


@router.get("/{case_id}/page-data", response_model=CasePageData)
async def page_data(case_id: UUID, user: ReadUser, service: Service):
    return await invoke(service.read_page_data(user.tenant_id, case_id))


@router.post("/{case_id}/evidence-index", response_model=CaseDataReceipt)
async def publish_evidence(
    case_id: UUID, body: EvidencePublish, user: WriteUser, service: Service
):
    return await invoke(
        service.publish_evidence(user.tenant_id, case_id, body, actor=actor(user))
    )


@router.put("/{case_id}/members", response_model=CaseReplacementReceipt, responses=ALLOCATION_RESPONSES)
async def replace_members(
    request: Request, case_id: UUID, body: MemberChange, user: WriteUser, service: Service
):
    """仅替换指定案件成员；新增按实际接收案分配，空数组只清空本案。"""
    check_query(request, set())
    return await invoke_record(
        service.change_members(user.tenant_id, case_id, body, actor=actor(user))
    )


@router.post("/{case_id}/associations", response_model=CaseAllocationReceipt, responses=ALLOCATION_RESPONSES)
async def associate(
    request: Request, case_id: UUID, body: AssociationRequest, user: WriteUser, service: Service
):
    """关联告警或完整事件，返回本次全部实际分配与接收目标变化。"""
    check_query(request, set())
    return await invoke_record(
        service.associate(user.tenant_id, case_id, body, actor=actor(user))
    )


@router.post("/{case_id}/members/move", response_model=CaseMoveReceipt, responses={
    **ALLOCATION_RESPONSES,
    422: {**ALLOCATION_RESPONSES[422], "description":
          "指定目标或目标串实际接收案为源案时整批拒绝，detail.code 为 case_move_requires_different_target。"
          "其他输入错误返回 invalid_input 或字段校验 detail 数组。"},
})
async def move_members(
    request: Request, case_id: UUID, body: MoveMembers, user: WriteUser, service: Service
):
    """移动前核对目标串接收案。成功后返回源案版本和各目标实际成员，同键同请求重放原回执。"""
    check_query(request, set())
    return await invoke_record(
        service.move_members(user.tenant_id, case_id, body, actor=actor(user))
    )


@router.get("/{case_id}/history", response_model=HistoryPage)
async def history(
    case_id: UUID,
    user: ReadUser,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
):
    return await invoke(
        service.read_history(user.tenant_id, case_id, limit=limit, cursor=cursor)
    )


@router.get("/{case_id}/runs/{run_id}", response_model=RunDetailWithDirectories)
async def run_detail(case_id: UUID, run_id: UUID, user: ReadUser, service: Service):
    detail = await invoke(service.read_run(user.tenant_id, case_id, run_id))
    return {**detail, **directory_links(run_id),
        **comparison_links(case_id, detail["run"].comparison_context)}


@router.get("/{case_id}/results/{result_id}", response_model=ResultDetailWithComparison)
async def result_detail(
    case_id: UUID, result_id: UUID, user: ReadUser, service: Service
):
    detail = await invoke(service.read_result(user.tenant_id, case_id, result_id))
    return {**detail, **comparison_links(case_id, detail["result"].comparison_context)}


REPORTS = "/{case_id}/results/{result_id}/reports"


@router.get(REPORTS, response_model=CaseReportPage, responses=ACTION_RESPONSES,
            summary="按调查结果查看原始与人工复核报告")
async def report_editions(request: Request, case_id: UUID, result_id: UUID, user: ReadUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.case_reports(user.tenant_id, case_id, result_id))


@router.get(REPORTS + "/{report_id}", response_model=CaseReportEdition, responses=ACTION_RESPONSES,
            summary="读取固定版调查报告及来源")
async def report_edition(request: Request, case_id: UUID, result_id: UUID, report_id: UUID,
                         user: ReadUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.case_reports(user.tenant_id, case_id, result_id, report_id))


@router.post(REPORTS, response_model=CaseReportEdition, responses=ACTION_RESPONSES,
             summary="按选定链版生成独立的人工复核报告")
async def review_report(request: Request, case_id: UUID, result_id: UUID, body: ReviewReport,
                        user: WriteUser, service: Service):
    check_query(request, set())
    return await invoke_record(service.review_case_report(user.tenant_id, case_id, result_id, body, actor=actor(user)))


@router.get("/{case_id}/results/{result_id}/adoption-preview", response_model=ResultAdoptionPreview,
    summary="Preview adoption of a saved whole-case result")
async def preview_result_adoption(request: Request, case_id: UUID, result_id: UUID,
    user: ReadUser, service: Service):
    if request.query_params:
        raise HTTPException(422, "result_adoption_query_parameter_not_supported")
    return await invoke(service.preview_result_adoption(user.tenant_id, case_id, result_id))


@router.post("/{case_id}/results/{result_id}/adopt", response_model=ResultAdoptionReceipt,
    summary="Explicitly adopt a saved whole-case result",
    responses={404: {"description": "Case or Result not found in this scope"},
        409: {"description": "Preview changed, result ineligible, pending work not acknowledged, or operation conflict"}})
async def adopt_result(case_id: UUID, result_id: UUID, body: ResultAdoptionRequest,
    user: WriteUser, service: Service):
    return await invoke(service.adopt_result(user.tenant_id, case_id, result_id, body, actor=actor(user)))


@router.post("/{case_id}/assessments", response_model=HumanAssessmentReceipt,
    summary="Record an independent human judgment on the current case and scope",
    responses={404: {"description": "Case not found in this scope"},
               409: {"description": "Case closed, assessment or scope changed, or operation conflict"}})
async def create_human_assessment(request: Request, case_id: UUID, body: HumanAssessmentRequest,
    user: WriteUser, service: Service):
    if request.query_params:
        raise HTTPException(422, "human_assessment_query_parameter_not_supported")
    return await invoke(service.create_human_assessment(user.tenant_id, case_id, body, actor=actor(user)))


@router.get("/{case_id}/assessments", response_model=AssessmentHistory,
    summary="Read adopted judgment versions and their saved sources")
async def assessment_history(request: Request, case_id: UUID, user: ReadUser, service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0):
    if set(request.query_params) - {"limit", "offset"}:
        raise HTTPException(422, "assessment_history_query_parameter_not_supported")
    return await invoke(service.read_assessment_history(user.tenant_id, case_id, limit=limit, offset=offset))


@router.get(
    "/{case_id}/runs/{run_id}/artifacts/{artifact_id}", response_model=ArtifactContent
)
async def artifact_content(
    case_id: UUID, run_id: UUID, artifact_id: UUID, user: ReadUser, service: Service
):
    return await invoke(
        service.read_artifact(user.tenant_id, case_id, run_id, artifact_id)
    )


@router.get("/{case_id}/artifacts/{artifact_id}", response_model=ArtifactContent)
async def case_source_artifact(
    case_id: UUID, artifact_id: UUID, user: ReadUser, service: Service
):
    return await invoke(
        service.read_artifact(user.tenant_id, case_id, None, artifact_id)
    )


@router.get("/{case_id}/activities", response_model=RecordPage)
async def case_activities(
    case_id: UUID,
    user: ReadUser,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    return await invoke(
        service.read_activities(user.tenant_id, case_id, limit=limit, offset=offset)
    )


@router.get("/{case_id}/runs/{run_id}/materials/{material_id}")
async def frozen_material(
    case_id: UUID, run_id: UUID, material_id: UUID, user: ReadUser, service: Service
):
    return await invoke(
        service.read_frozen_material(user.tenant_id, case_id, run_id, material_id)
    )


@router.get("/{case_id}/management", response_model=CaseManagementView)
async def management(case_id: UUID, user: ReadUser, service: Service):
    return await invoke(service.read_management(user.tenant_id, case_id))


@router.patch("/{case_id}/management", response_model=CaseManagementReceipt)
async def update_management(
    case_id: UUID, body: CaseManagementUpdate, user: WriteUser, service: Service
):
    return await invoke(
        service.manage_case(
            user.tenant_id, case_id, body, actor(user), action="case_management_updated"
        )
    )


@router.post("/{case_id}/close", response_model=CaseManagementReceipt)
async def close_case(
    case_id: UUID, body: CaseCloseRequest, user: WriteUser, service: Service
):
    return await invoke(
        service.manage_case(
            user.tenant_id, case_id, body, actor(user), action="case_closed"
        )
    )


@router.post("/{case_id}/reopen", response_model=CaseManagementReceipt)
async def reopen_case(
    case_id: UUID, body: CaseLifecycleRequest, user: WriteUser, service: Service
):
    return await invoke(
        service.manage_case(
            user.tenant_id, case_id, body, actor(user), action="case_reopened"
        )
    )
