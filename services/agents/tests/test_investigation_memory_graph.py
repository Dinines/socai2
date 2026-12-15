"""Exercise the LangGraph adapter with local keys and no external services."""

import asyncio
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, sentinel

import pytest
from app.investigation_v2.memory_graph import (
    prepare_context,
    prepare_pending_context,
    run_memory_graph,
    run_memory_investigation,
)
from langgraph.config import get_config
from langsmith import get_tracing_context


def work_for(packets):
    return SimpleNamespace(
        required=AsyncMock(return_value=["r1"]),
        recall=AsyncMock(return_value=["h1"]),
        plan=Mock(return_value=packets),
        render=Mock(return_value=None),
    )


@pytest.mark.parametrize("packets", [[], [7]])
async def test_empty_or_single_packet_is_rendered_exactly_as_planned(packets):
    work = work_for(packets)
    assert await run_memory_graph(work, max_concurrency=1) == packets
    work.required.assert_awaited_once_with()
    work.recall.assert_awaited_once_with()
    work.plan.assert_called_once_with(["r1"], ["h1"])
    assert work.render.call_args_list == [call(n) for n in packets]


async def test_parallel_sources_join_before_fanout_and_out_of_order_completion():
    work = work_for([9, 3, 5])
    both_started = asyncio.Barrier(2)
    second_finished = Event()
    completed = []

    async def lookup(key):
        assert get_tracing_context()["enabled"] is False
        assert get_config()["max_concurrency"] == 2
        await asyncio.wait_for(both_started.wait(), timeout=3)
        return [key]

    def render(number):
        assert get_tracing_context()["enabled"] is False
        assert get_config()["max_concurrency"] == 2
        if number == 9:
            assert second_finished.wait(timeout=3)
        completed.append(number)
        if number == 3:
            second_finished.set()

    work.required = lambda: lookup("r1")
    work.recall = lambda: lookup("h1")
    work.render = render
    assert await run_memory_graph(work, max_concurrency=2) == [3, 5, 9]
    work.plan.assert_called_once_with(["r1"], ["h1"])
    assert sorted(completed) == [3, 5, 9]
    assert completed.index(3) < completed.index(9)


async def test_duplicate_batch_is_rejected_before_rendering():
    work = work_for([4, 4])
    with pytest.raises(ValueError, match="Duplicate packet"):
        await run_memory_graph(work, max_concurrency=2)
    work.render.assert_not_called()


@pytest.mark.parametrize("stage", ["required", "plan"])
async def test_only_local_keys_and_packet_numbers_enter_graph_state(stage):
    work = work_for([1])
    getattr(work, stage).return_value = [object()]
    with pytest.raises(ValueError, match="Expected"):
        await run_memory_graph(work, max_concurrency=1)
    work.render.assert_not_called()


@pytest.mark.parametrize("stage", ["required", "recall", "render"])
async def test_failure_never_returns_partial_coverage(stage):
    work = work_for([1, 2])
    getattr(work, stage).side_effect = RuntimeError(stage)
    with pytest.raises(RuntimeError, match=stage):
        await run_memory_graph(work, max_concurrency=2)
    if stage != "render":
        work.plan.assert_not_called()
        work.render.assert_not_called()


@pytest.mark.parametrize(
    "entry, method",
    [
        (prepare_context, "prepare_investigation_context"),
        (prepare_pending_context, "prepare_pending_investigation_context"),
    ],
)
async def test_prepare_context_injects_the_graph_and_returns_the_service_receipt(
    entry, method
):
    port = AsyncMock()
    service = SimpleNamespace(**{method: port})
    args = (sentinel.tenant, sentinel.case, sentinel.request)
    kwargs = {"actor": sentinel.actor, "profile_path": sentinel.path}
    receipt = await entry(service, *args, **kwargs)
    port.assert_awaited_once_with(*args, **kwargs, workflow=run_memory_graph)
    assert receipt is port.return_value


async def test_explicit_investigation_injects_graph_and_gateway_once():
    service = SimpleNamespace(run_investigation_memory=AsyncMock())
    args = (sentinel.tenant, sentinel.case, sentinel.request)
    options = {
        "actor": sentinel.actor,
        "profile_path": sentinel.path,
        "gateway": sentinel.gateway,
    }
    result = await run_memory_investigation(service, *args, **options)
    service.run_investigation_memory.assert_awaited_once_with(
        *args, **options, workflow=run_memory_graph
    )
    assert result is service.run_investigation_memory.return_value
