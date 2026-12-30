"""One tenant-scoped snapshot for totals, UTC trend and contributing records."""

from datetime import UTC

from sqlalchemy.exc import DBAPIError

from . import (
    statistics_alerts,
    statistics_human,
    statistics_incidents,
    statistics_investigations,
    statistics_knowledge,
    statistics_models,
)
from .baseline_service import BaselineService
from .baseline_store import StoreError
from .read_sources import lookup_error
from .statistics_contracts import StatisticsCatalog
from .statistics_core import aggregate, check_scope

RESOURCES = {
    "alerts": statistics_alerts,
    "incidents": statistics_incidents,
    "investigations": statistics_investigations,
    "models": statistics_models,
    "knowledge": statistics_knowledge,
    "human": statistics_human,
}


class StatisticsService(BaselineService):
    def catalog(self):
        return StatisticsCatalog(
            resources={
                key: {
                    code: spec.definition(code) for code, spec in module.METRICS.items()
                }
                for key, module in RESOURCES.items()
            },
            dimensions={
                key: ["source", *module.DIMENSIONS] for key, module in RESOURCES.items()
            },
            unavailable={
                "mttr_response_seconds": "首次检测至首次实际响应动作。暂无动作回执，建议、分派和结案均不计。",
                "mttc_seconds": "首次检测至确认遏制。暂无遏制核实记录。",
                "mttr_recovery_seconds": "影响开始至确认恢复。暂无成对的影响和恢复回执。",
                "response_success_rate": "已成功执行任务数 / 有确定终态的执行任务数。暂无执行回执。",
                "automation_rate": "自动执行任务数 / 已知执行方式的任务数。暂无执行方式回执。",
            },
        )

    async def read(self, tenant, resource, query):
        module = RESOURCES[resource]
        check_scope(query, module)
        try:
            async with self.transaction(tenant, readonly=True) as store:
                now = await store.now()
                as_of = (query.as_of or now).astimezone(UTC)
                if as_of > now:
                    raise StoreError("statistics_time_in_future", 422)
                facts = await module.load(store, query, as_of)
        except DBAPIError as exc:
            lookup_error(exc)
        return aggregate(resource, module, facts, query, as_of)
