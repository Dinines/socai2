"""Precomputed candidates and explicitly requested joint reviews."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.contracts import (
    JointCandidatePage,
    JointHistory,
    JointReceipt,
    JointRequest,
    JointView,
)
from investigation_http.dependencies import joint_service
from investigation_http.errors import actor, check_query, invoke_record, record_error
from investigation_http.ports import JointReads
from investigation_http.run_record_contracts import RecordError, RecordValidationError

router = APIRouter(
    prefix="/socai2",
    tags=["socai2-incidents"],
    responses={
        404: {"model": RecordError, "description": "事件不存在"},
        409: {"model": RecordError, "description": "候选范围已变化，请刷新"},
        422: {"model": RecordError | RecordValidationError, "description": "参数无效"},
        503: {"model": RecordError, "description": "查询不可用"},
    },
)


@router.get(
    "/incidents/{incident_id}/joint-candidates",
    response_model=JointCandidatePage,
    summary="读取跨事件候选、弱线索和排除依据",
)
async def list_candidates(
    request: Request,
    incident_id: UUID,
    user: Annotated[BusinessContext, Depends(business_context)],
    service: Annotated[JointReads, Depends(joint_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
):
    check_query(request, {"limit", "cursor"})
    if await request.body():
        raise record_error("invalid_input", 422)
    return await invoke_record(
        service.candidates(user.tenant_id, incident_id, limit, cursor)
    )


User = Annotated[BusinessContext, Depends(business_context)]
Service = Annotated[JointReads, Depends(joint_service)]


@router.post(
    "/incidents/{incident_id}/joint-runs",
    response_model=JointReceipt,
    summary="人工提交所选事件的联合研判",
)
async def submit_joint(
    request: Request,
    incident_id: UUID,
    body: JointRequest,
    user: User,
    service: Service,
):
    check_query(request, set())
    return await invoke_record(
        service.submit(user.tenant_id, incident_id, body, actor=actor(user))
    )


@router.get(
    "/incidents/{incident_id}/joint-runs",
    response_model=JointHistory,
    summary="按参与事件查询联合研判历史",
)
async def joint_history(
    request: Request, incident_id: UUID, user: User, service: Service
):
    check_query(request, set())
    if await request.body():
        raise record_error("invalid_input", 422)
    return await invoke_record(service.history(user.tenant_id, incident_id))


@router.get(
    "/joint-runs/{run_id}",
    response_model=JointView,
    summary="查看联合研判的冻结依据和当前有效性",
)
async def joint_detail(request: Request, run_id: UUID, user: User, service: Service):
    check_query(request, set())
    if await request.body():
        raise record_error("invalid_input", 422)
    return await invoke_record(service.detail(user.tenant_id, run_id))
