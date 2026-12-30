"""Read advice for the current judgment or an explicitly selected version."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.contracts import AdviceView, CaseAdviceView, RunSubject
from investigation_http.dependencies import response_advice_service
from investigation_http.errors import check_query, invoke_record, record_error
from investigation_http.ports import ResponseAdviceReads
from investigation_http.run_record_contracts import RecordError, RecordValidationError

Service = Annotated[ResponseAdviceReads, Depends(response_advice_service)]
Context = Annotated[BusinessContext, Depends(business_context)]
router = APIRouter(
    prefix="/socai2",
    responses={
        404: {
            "model": RecordError,
            "description": "subject_not_found / advice_source_not_found",
        },
        422: {
            "model": RecordError | RecordValidationError,
            "description": "invalid_input 或字段校验错误",
        },
        503: {"model": RecordError, "description": "service_unavailable"},
    },
)


def analysis_route(kind: RunSubject, label: str):
    @router.get(
        f"/{kind}s/{{subject_id}}/response-advice",
        tags=[f"socai2-{kind}s"],
        response_model=AdviceView,
        summary=f"读取{label}响应建议",
    )
    async def read_advice(
        request: Request,
        subject_id: UUID,
        user: Context,
        service: Service,
        run_id: UUID | None = None,
        result_id: UUID | None = None,
    ):
        """默认读取当前发布结果。查询历史版本时同时指定 run_id 和 result_id。读取不触发生成或处置。"""
        check_query(request, {"run_id", "result_id"})
        if (run_id is None) != (result_id is None):
            raise record_error("invalid_input", 422)
        return await invoke_record(
            service.read(
                user.tenant_id, kind, subject_id, run_id=run_id, result_id=result_id
            )
        )


analysis_route("alert", "告警")
analysis_route("incident", "事件")


@router.get(
    "/cases/{subject_id}/response-advice",
    tags=["socai2-cases"],
    response_model=CaseAdviceView,
    summary="读取案件响应建议",
)
async def read_case_advice(
    request: Request,
    subject_id: UUID,
    user: Context,
    service: Service,
    assessment_id: UUID | None = None,
    run_id: UUID | None = None,
    result_id: UUID | None = None,
):
    """默认读取当前采用的判断。历史版本指定 assessment_id，可另传配对的 run_id 和 result_id 核对模型来源。"""
    check_query(request, {"assessment_id", "run_id", "result_id"})
    if (run_id is None) != (result_id is None) or (
        run_id is not None and assessment_id is None
    ):
        raise record_error("invalid_input", 422)
    return await invoke_record(
        service.read(
            user.tenant_id,
            "case",
            subject_id,
            assessment_id=assessment_id,
            run_id=run_id,
            result_id=result_id,
        )
    )
