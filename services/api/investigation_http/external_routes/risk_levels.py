"""Independent risk reads. Source alert contracts stay unchanged."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.contracts import RiskDetail, RiskKind, RiskPage, RiskQuery
from investigation_http.dependencies import risk_service
from investigation_http.errors import (
    check_query,
    invoke_record,
    query_input,
    record_error,
)
from investigation_http.ports import RiskReads
from investigation_http.run_record_contracts import RecordError, RecordValidationError

router = APIRouter(
    prefix="/socai2/risk-levels",
    tags=["socai2-risk-levels"],
    responses={
        404: {"model": RecordError, "description": "主体或版本不存在"},
        409: {"model": RecordError, "description": "等级或筛选已变化，请刷新"},
        422: {"model": RecordError | RecordValidationError, "description": "参数无效"},
        503: {"model": RecordError, "description": "查询不可用"},
    },
)
User = Annotated[BusinessContext, Depends(business_context)]
Service = Annotated[RiskReads, Depends(risk_service)]


@router.get("", response_model=RiskPage, summary="按风险等级筛选及排序")
async def list_levels(
    request: Request,
    user: User,
    service: Service,
    kind: RiskKind,
    level: Literal["high", "medium", "low", "pending"] | None = None,
    ids: Annotated[str | None, Query(max_length=1849)] = None,
    sort_order: Literal["asc", "desc"] | None = None,
    sort_by: str | None = None,
    q: str | None = None,
    handling_status: str | None = None,
    severity: str | None = None,
    owner_id: UUID | None = None,
    assignment_state: str | None = None,
    source: str | None = None,
    asset: str | None = None,
    event_type: str | None = None,
    time_from: AwareDatetime | None = None,
    time_to: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: str | None = None,
):
    """省略 sort_by 按等级排序，待评估置末。ids 为逗号分隔的主体 UUID。"""
    check_query(request, set(RiskQuery.model_fields) - {"before_id"})
    if await request.body():
        raise record_error("invalid_input", 422)
    return await invoke_record(
        service.list(
            user.tenant_id, query_input(RiskQuery, **dict(request.query_params))
        )
    )


@router.get(
    "/{kind}/{subject_id}", response_model=RiskDetail, summary="读取风险等级与分级依据"
)
async def detail_level(
    request: Request,
    user: User,
    service: Service,
    kind: RiskKind,
    subject_id: UUID,
    revision: Annotated[int | None, Query(ge=1)] = None,
):
    check_query(request, {"revision"})
    if await request.body():
        raise record_error("invalid_input", 422)
    return await invoke_record(
        service.detail(user.tenant_id, kind, subject_id, revision)
    )
