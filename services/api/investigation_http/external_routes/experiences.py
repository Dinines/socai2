"""Human knowledge is reviewed independently of the originating assessment."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from investigation_http.contracts import (
    ExperiencePublications,
    ExperienceReceipt,
    PublishExperience,
    RecommendationPage,
    WithdrawExperience,
)
from investigation_http.dependencies import (
    CurrentUser,
    case_service,
    require_permission,
)
from investigation_http.errors import actor, check_query, invoke_record
from investigation_http.ports import CaseOperations

Service = Annotated[CaseOperations, Depends(case_service)]
Reader = Annotated[CurrentUser, Depends(require_permission("cases:read"))]
Writer = Annotated[CurrentUser, Depends(require_permission("cases:write"))]
router = APIRouter(prefix="/socai2/experiences", tags=["socai2-experiences"])


@router.get(
    "/recommendations",
    response_model=RecommendationPage,
    summary="查看有独立人工依据的经验推荐",
)
async def suggestions(request: Request, user: Reader, service: Service):
    check_query(request, set())
    return await invoke_record(service.experience_recommendations(user.tenant_id))


@router.get(
    "/publications",
    response_model=ExperiencePublications,
    summary="回读调查知识可用状态",
)
async def publications(request: Request, user: Reader, service: Service):
    check_query(request, set())
    return await invoke_record(service.experience_publications(user.tenant_id))


@router.post(
    "/publish",
    response_model=ExperienceReceipt,
    summary="将已确认的经验发布到调查知识库",
)
async def publish(
    request: Request, body: PublishExperience, user: Writer, service: Service
):
    check_query(request, set())
    return await invoke_record(
        service.publish_experience(user.tenant_id, body, actor=actor(user))
    )


@router.post(
    "/withdraw", response_model=ExperienceReceipt, summary="撤回调查知识，保留历史引用"
)
async def withdraw(
    request: Request, body: WithdrawExperience, user: Writer, service: Service
):
    check_query(request, set())
    return await invoke_record(
        service.withdraw_experience(user.tenant_id, body, actor=actor(user))
    )
