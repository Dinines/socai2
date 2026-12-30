"""Read historical change processing and current Case input validity."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.change_contracts import CaseUpdateStatus, IncidentUpdates
from investigation_http.dependencies import analysis_task_service
from investigation_http.errors import check_query, invoke_record
from investigation_http.ports import AnalysisTaskReads
from investigation_http.run_record_contracts import RecordError, RecordValidationError

Service = Annotated[AnalysisTaskReads, Depends(analysis_task_service)]
Context = Annotated[BusinessContext, Depends(business_context)]
router = APIRouter(prefix="/socai2", responses={
    404: {"model": RecordError}, 422: {"model": RecordError | RecordValidationError},
    503: {"model": RecordError},
})


def _register(kind, path, model, label):
    @router.get(path, response_model=model, tags=[f"socai2-{kind}s"], summary=label)
    async def read_updates(request: Request, subject_id: UUID, user: Context, service: Service,
                           limit: Annotated[int | None, Query(ge=1)] = None,
                           cursor: Annotated[str | None, Query(max_length=4096)] = None,
                           change_id: UUID | None = None, run_id: UUID | None = None):
        """按主体变化号倒序，游标绑定主体、筛选与观察版本。已核按实际工件，判断时效另核。"""
        check_query(request, {"limit", "cursor", "change_id", "run_id"})
        return await invoke_record(service.updates(user.tenant_id, kind, subject_id, limit=limit,
                                                  cursor=cursor, change_id=change_id, run_id=run_id))


_register("incident", "/incidents/{subject_id}/updates", IncidentUpdates, "读取事件变化、接收案与诊断核查")
_register("case", "/cases/{subject_id}/update-status", CaseUpdateStatus, "读取案件更新、当前判断时效与待核项")
