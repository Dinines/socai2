"""Schedule case memory preparation without passing case material through the graph."""

from operator import add
from typing import Annotated, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from langsmith import tracing_context


class MemoryWork(Protocol):
    async def required(self) -> list[str]: ...

    async def recall(self) -> list[str]: ...

    def plan(self, required: list[str], history: list[str]) -> list[int]: ...

    def render(self, number: int) -> None: ...


class _State(TypedDict, total=False):
    required_keys: list[str]
    history_keys: list[str]
    packets: list[int]
    completed: Annotated[list[int], add]


def _keys(keys: list[str]) -> list[str]:
    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise ValueError("Expected local memory keys")
    return keys


async def run_memory_graph(work: MemoryWork, *, max_concurrency: int) -> list[int]:
    """Join the two source lookups and collect only successfully rendered packets."""
    if type(max_concurrency) is not int or max_concurrency < 1:
        raise ValueError("Expected a positive concurrency limit")

    async def required(_: _State) -> _State:
        return {"required_keys": _keys(await work.required())}

    async def recall(_: _State) -> _State:
        return {"history_keys": _keys(await work.recall())}

    def plan(state: _State) -> _State:
        packets = work.plan(state["required_keys"], state["history_keys"])
        if not isinstance(packets, list) or not all(type(n) is int for n in packets):
            raise ValueError("Expected integer packet numbers")
        if len(set(packets)) != len(packets):
            raise ValueError("Duplicate packet number")
        return {"packets": packets}

    def dispatch(state: _State) -> str | list[Send]:
        packets = state["packets"]
        if not packets:
            return END
        if len(packets) == 1:
            return "render"
        return [Send("render", {"packets": [number]}) for number in packets]

    def render(state: _State) -> _State:
        (number,) = state["packets"]
        work.render(number)
        return {"completed": [number]}

    graph = StateGraph(_State)
    graph.add_node("required", required)
    graph.add_node("recall", recall)
    graph.add_node("plan", plan)
    graph.add_node("render", render)
    graph.add_edge(START, "required")
    graph.add_edge(START, "recall")
    graph.add_edge(["required", "recall"], "plan")
    graph.add_conditional_edges("plan", dispatch, ["render", END])
    graph.add_edge("render", END)

    # Keep material and service handles in the closures. Even the local keys
    # must stay out of inherited checkpoints and remote tracing callbacks.
    with tracing_context(enabled=False, parent=False):
        result = await graph.compile(checkpointer=False).ainvoke(
            {}, config={"max_concurrency": max_concurrency, "callbacks": []}
        )
    return sorted(result.get("completed", []))


async def prepare_context(service, tenant_id, case_id, request, *, actor, profile_path):
    return await service.prepare_investigation_context(
        tenant_id,
        case_id,
        request,
        actor=actor,
        profile_path=profile_path,
        workflow=run_memory_graph,
    )


async def prepare_pending_context(
    service, tenant_id, case_id, request, *, actor, profile_path
):
    """The investigation service resolves the Run's linked questions before dispatch."""
    return await service.prepare_pending_investigation_context(
        tenant_id,
        case_id,
        request,
        actor=actor,
        profile_path=profile_path,
        workflow=run_memory_graph,
    )


async def run_memory_investigation(
    service, tenant_id, case_id, request, *, actor, profile_path, gateway=None
):
    """Explicitly request preparation and analysis. Preparation alone stays read-only for models."""
    return await service.run_investigation_memory(
        tenant_id,
        case_id,
        request,
        actor=actor,
        profile_path=profile_path,
        workflow=run_memory_graph,
        gateway=gateway,
    )
