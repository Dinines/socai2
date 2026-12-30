"""Three explicit public reads backed by the same use case."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.contracts import CluePage, ClueQuery
from investigation_http.dependencies import clue_service
from investigation_http.errors import (
    check_query,
    invoke_record,
    query_input,
    record_error,
)
from investigation_http.ports import ClueReads
from investigation_http.run_record_contracts import RecordError, RecordValidationError

router = APIRouter(
    prefix="/socai2",
    responses={
        404: {"model": RecordError, "description": "主体或范围内的线索不存在"},
        409: {"model": RecordError, "description": "材料或分页范围已变化，请刷新"},
        422: {
            "model": RecordError | RecordValidationError,
            "description": "查询参数无效",
        },
        503: {"model": RecordError, "description": "查询服务不可用"},
    },
)


def _register(kind, label):
    @router.get(
        f"/{kind}s/{{subject_id}}/clues",
        name=f"{kind}_clues",
        tags=[f"socai2-{kind}s"],
        response_model=CluePage,
        summary=f"读取{label}当前线索或回查相关告警",
    )
    async def read(
        request: Request,
        subject_id: UUID,
        user: Annotated[BusinessContext, Depends(business_context)],
        service: Annotated[ClueReads, Depends(clue_service)],
        object_id: UUID | None = None,
        time_from: AwareDatetime | None = None,
        time_to: AwareDatetime | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: Annotated[str | None, Query(min_length=1, max_length=4096)] = None,
    ):
        """省略 object_id 列出可选线索。时间成对指定，左闭右开。仅命中告警分页。"""
        check_query(request, set(ClueQuery.model_fields))
        # Pydantic also coerces epoch strings into UTC. Require an explicit offset here.
        for key in ("time_from", "time_to"):
            if key in request.query_params:
                try:
                    stamp = datetime.fromisoformat(request.query_params[key])
                except ValueError:
                    raise record_error("invalid_input", 422) from None
                if stamp.tzinfo is None:
                    raise record_error("invalid_input", 422)
        if await request.body():
            raise record_error("invalid_input", 422)
        query = query_input(
            ClueQuery,
            object_id=object_id,
            time_from=time_from,
            time_to=time_to,
            limit=limit,
            cursor=cursor,
        )
        return await invoke_record(
            service.read(user.tenant_id, kind, subject_id, query)
        )


for _kind, _label in (("alert", "告警"), ("incident", "事件"), ("case", "案件")):
    _register(_kind, _label)
