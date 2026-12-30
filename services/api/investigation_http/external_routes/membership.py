"""A read-only impact calculation, explicit human decision and interval history."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.contracts import (
    MembershipHistory,
    MembershipIntent,
    MembershipPreview,
    MembershipReceipt,
    MembershipReview,
)
from investigation_http.dependencies import membership_service
from investigation_http.errors import actor, check_query, invoke_record
from investigation_http.ports import MembershipOperations
from investigation_http.run_record_contracts import RecordError, RecordValidationError

User = Annotated[BusinessContext, Depends(business_context)]
Service = Annotated[MembershipOperations, Depends(membership_service)]
router = APIRouter(
    prefix="/socai2/alerts/{alert_id}",
    tags=["socai2-alerts"],
    responses={
        404: {"model": RecordError, "description": "告警或目标事件不存在"},
        409: {
            "model": RecordError,
            "description": "归属、目标或影响已变化，或操作键冲突",
        },
        422: {
            "model": RecordError | RecordValidationError,
            "description": "请求参数无效",
        },
        503: {"model": RecordError, "description": "服务配置不可用"},
    },
)


@router.post(
    "/membership-preview", response_model=MembershipPreview, summary="预览告警归属纠正"
)
async def preview_membership(
    request: Request,
    alert_id: UUID,
    body: MembershipIntent,
    user: User,
    service: Service,
):
    """选择目标事件或拆出。只读，确认时原样传回 preview_id 和 expected。"""
    check_query(request, set())
    return await invoke_record(service.preview(user.tenant_id, alert_id, body))


@router.post(
    "/membership-reviews", response_model=MembershipReceipt, summary="提交告警归属纠正"
)
async def review_membership(
    request: Request,
    alert_id: UUID,
    body: MembershipReview,
    user: User,
    service: Service,
):
    """以操作键重读首次成功回执。影响已变时需重新预览。"""
    check_query(request, set())
    return await invoke_record(
        service.review(user.tenant_id, alert_id, body, actor=actor(user))
    )


@router.get(
    "/membership-history", response_model=MembershipHistory, summary="读取告警归属历史"
)
async def membership_history(
    request: Request,
    alert_id: UUID,
    user: User,
    service: Service,
    cursor: str | None = None,
    limit: int | None = None,
):
    """按归入时间倒序读取各版有效期间。旧记录不推断缺失的历史依据。"""
    check_query(request, {"cursor", "limit"})
    return await invoke_record(
        service.history(user.tenant_id, alert_id, cursor=cursor, limit=limit)
    )
