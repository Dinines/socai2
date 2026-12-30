"""Read-only SOC statistics. The use case owns definitions and storage."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from investigation_http.adapters.identity import BusinessContext, business_context
from investigation_http.contracts import (
    StatisticsCatalog,
    StatisticsPage,
    StatisticsQuery,
)
from investigation_http.dependencies import statistics_service
from investigation_http.errors import check_query, invoke
from investigation_http.ports import StatisticsReads

Service = Annotated[StatisticsReads, Depends(statistics_service)]
Context = Annotated[BusinessContext, Depends(business_context)]
router = APIRouter(prefix="/socai2/statistics", tags=["socai2-statistics"])


@router.get(
    "/catalog",
    response_model=StatisticsCatalog,
    summary="运营指标公式、可选维度与缺失依据",
)
async def catalog(request: Request, user: Context, service: Service):
    check_query(request, set())
    return service.catalog()


def _add_resource(resource, title):
    async def read(
        request: Request,
        user: Context,
        service: Service,
        query: Annotated[StatisticsQuery, Query()],
    ):
        check_query(request, set(StatisticsQuery.model_fields))
        return await invoke(service.read(user.tenant_id, resource, query))

    router.add_api_route(
        "/" + resource,
        read,
        methods=["GET"],
        response_model=StatisticsPage,
        name="statistics_" + resource,
        summary=title + "统计、按日趋势与贡献明细",
    )


_add_resource("alerts", "告警")
_add_resource("incidents", "事件")
_add_resource("investigations", "调查")
_add_resource("models", "模型")
_add_resource("knowledge", "知识")
_add_resource("human", "人工")
