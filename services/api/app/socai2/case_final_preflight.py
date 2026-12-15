"""Size the real, frozen C6 before allocating a question. No send or C6 claim."""

import asyncio
from datetime import timedelta
from math import ceil
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import select

from .baseline_analysis import budget_reason
from .baseline_capacity import final_wire_reason, remaining_seconds
from .baseline_contracts import Contract
from .baseline_store import F, StoreError, digest, encoded
from .runtime_policy import active_policy, draft_limit


class C6Preflight(Contract):
    """Evidence of an estimate, never a charge or permission to dispatch."""

    version: Literal["socai2.case-final-preflight.v1"]
    mode: Literal["single", "grouped", "blocked"]
    source_binding: str
    calls: int = Field(ge=0)
    reserved_tokens: int = Field(ge=0)
    seconds: int = Field(ge=0)
    reason: str | None
    body_sha256: list[str]
    charges: list[int]
    group_version: str | None
    synthesis_extra_bytes: int = Field(ge=0)

    @model_validator(mode="after")
    def check_totals(self):
        if (
            self.calls != len(self.charges)
            or self.calls != len(self.body_sha256)
            or self.reserved_tokens != sum(self.charges)
            or any(n < 1 for n in self.charges)
            or (self.mode == "blocked") != bool(self.reason)
            or self.mode == "single" and self.calls != 1
            or self.mode == "grouped" and (self.calls < 3 or not self.group_version)
            or self.mode != "blocked" and self.seconds < self.calls
        ):
            raise ValueError("invalid final preflight")
        return self

    def protect(self, minimum):
        return {
            "model_calls": max(minimum["model_calls"], self.calls),
            "reserved_tokens": max(minimum["reserved_tokens"], self.reserved_tokens),
            "seconds": max(minimum["seconds"], self.seconds),
        }


def _receipt(binding, mode, *, reason=None, bodies=(), charges=(), seconds=0, version=None, extra=0):
    return C6Preflight(
        version="socai2.case-final-preflight.v1", source_binding=binding,
        mode="blocked" if reason else mode, reason=reason, group_version=version,
        calls=len(charges), reserved_tokens=sum(charges), seconds=seconds,
        body_sha256=list(bodies), charges=list(charges), synthesis_extra_bytes=extra,
    )


async def source_binding(store, case_id, run_id):
    """All immutable Run inputs, excluding model traces and detached question artifacts."""
    rows = await store.db.execute(select(F.c.id, F.c.sha256).where(*store.where(
        F, F.c.case_id == case_id, F.c.run_id == run_id, F.c.content_json.is_not(None),
        F.c.kind.not_in(["model_request", "model_response"]))).order_by(F.c.id))
    return digest([str(case_id), str(run_id), [(str(key), sha) for key, sha in rows]])


async def preflight_final(prepared, gateway, output_for, limits, now, prior, reservation, binding):
    """Measure the exact ordinary wire or all local requests plus the synthesis upper bound."""
    from .baseline_reasoning import reasoning_body, stream_final
    from .case_group_execution import align_passages
    from .case_group_plan import (
        CONTEXT_STOPS,
        check_wire,
        plan_stage,
        valid_measurement,
    )
    from .case_successor_view import drop_wire_reference
    from .token_budget import measure_with_deadline

    loop = asyncio.get_running_loop()
    start = loop.time()

    def current():
        return now + timedelta(seconds=loop.time() - start)

    def wire(messages, schema, synthesis):
        return reasoning_body(gateway, "C6", messages, schema)

    async def ordinary(body):
        measured = await measure_with_deadline(gateway, body, "C6", remaining_seconds(limits, current()))
        if not valid_measurement(measured, body):
            raise StoreError("token_measurement_invalid", 422)
        reason = budget_reason(prior, limits, len(encoded(body)), current(), measurement=measured)
        return measured, reason or final_wire_reason(body, reservation, measured)

    data = prepared.get("case_group_data")
    trigger = prepared.get("case_group_trigger")
    policy = active_policy()
    if not trigger:
        if not prepared["ready"]:
            return _receipt(binding, "blocked", reason=prepared["reason"])
        stream = stream_final(gateway, prepared)
        body = reasoning_body(gateway, "C6", prepared["messages"], output_for(prepared["source_map"]), stream=stream)
        predecessor = prepared.get("case_boundary", {}).get("predecessor_reference", {})
        if predecessor.get("length") and len(encoded(body)) > draft_limit():
            drop_wire_reference(body, prepared, "wire_budget")
        from . import case_history_view
        original = body
        body = case_history_view.offer(original, prepared, "C6")
        measured, reason = await ordinary(body)
        if (predecessor.get("length") or body is not original) and reason in case_history_view.CAPACITY:
            if body is not original:
                case_history_view.omit(prepared, reason, measured)
                body = original
            else:
                drop_wire_reference(body, prepared, reason, measured)
            measured, reason = await ordinary(body)
        if not data or reason not in CONTEXT_STOPS:
            if reason is None and not check_wire(body, "C6"):
                reason = "case_input_exceeds_prepared_limit"
            timeout = policy.c6_stream_timeout_seconds if stream else policy.single_model_timeout_seconds
            return _receipt(binding, "single", reason=reason, bodies=[measured["body_sha256"]],
                            charges=[measured["reserved_total_tokens"]], seconds=timeout)
        trigger = reason
        align_passages("C6", data, prepared)
    if not data:
        return _receipt(binding, "blocked", reason="case_group_source_invalid")
    plan = await plan_stage(prepared, "C6", trigger, gateway, wire=wire, output=output_for,
                            calls=limits.max_model_calls - len(prior), limits=limits,
                            now=current(), reservation=reservation, prior=prior)
    receipt = plan["receipt"]
    version = receipt["version"]
    if receipt.get("reason"):
        # These are the portions we actually measured. An incomplete estimate
        # is useful for diagnosis but never replaces the original reservation.
        trials = [part["measurement"] for part in receipt["parts"]]
        synthesis = receipt.get("synthesis")
        charges = [m["reserved_total_tokens"] for m in trials]
        for packet in receipt.get("relation_packets", ()):
            trials.append(packet["measurement"])
            charges.append(packet["reserved_tokens"])
        if synthesis:
            trials.append(synthesis["measurement"])
            charges.append(synthesis["reserved_tokens"])
        return _receipt(binding, "blocked", reason=receipt["reason"], version=version,
                        bodies=[m["body_sha256"] for m in trials], charges=charges,
                        extra=synthesis["extra_bytes"] if synthesis else 0)
    charges = receipt["reserve"]["charges"]
    seconds = ceil(receipt["reserve"]["seconds_per_step"] * len(charges))
    reason = budget_reason(prior, limits, 0, current(), reserve_calls=len(charges) - 1,
                           measurement={"context_fits": True, "reserved_total_tokens": sum(charges)})
    sequence = [*receipt["parts"], *receipt.get("relation_packets", ()), receipt["synthesis"]]
    bodies = [p["measurement"]["body_sha256"] for p in sequence]
    return _receipt(binding, "grouped", reason=reason, bodies=bodies, charges=charges, version=version,
                    seconds=seconds, extra=receipt["synthesis"]["extra_bytes"])


async def before_questions(service, tenant, decision, gateway):
    """No DB transaction spans tokenization. Formal delivery always rebuilds its input."""
    from .baseline_analysis_model import TenantChatGateway
    from .baseline_delivery import BaselineDelivery
    from .case_followup_output import final_format
    from .case_group_results import frozen_results

    case_id, run_id = decision.case_id, decision.binding.run_id
    owner = BaselineDelivery(service)
    async with service.transaction(tenant) as store:
        run = await owner.locked(store, case_id, run_id)
        binding = await source_binding(store, case_id, run_id)
        if run["state"] != "running":
            return _receipt(binding, "blocked", reason="baseline_not_running")
        try:
            await owner.idle(store, run_id)
            inputs = await owner.final_inputs(store, run)
            _, reservation, limits, _, unknown = await owner.budget_state(store, run, "C6")
            if unknown or limits != decision.limits or not reservation:
                return _receipt(binding, "blocked", reason="prior_model_execution_unknown" if unknown
                                else "memory_task_policy_mismatch")
        except StoreError as exc:
            return _receipt(binding, "blocked", reason=exc.code)
    if inputs.capacity_reason:
        return _receipt(binding, "blocked", reason=inputs.capacity_reason)
    gateway = gateway or TenantChatGateway()
    try:
        prepared = await owner.final_view(tenant, case_id, run_id, inputs, frozen_only=True)
        async with service.transaction(tenant, readonly=True) as store:
            if data := prepared.get("case_group_data"):
                data["frozen_results"] = await frozen_results(store, case_id, run_id, data["activity"])
            now = await store.now()

        def output(sources):
            return final_format({**prepared, "source_map": sources}, inputs.context, inputs.comparison)

        window = remaining_seconds(decision.limits, now, decision.final_reservation)
        if window < 1:
            return _receipt(binding, "blocked", reason="final_model_time_reserved")
        loop = asyncio.get_running_loop()
        start = loop.time()
        async with asyncio.timeout(window):
            if not await gateway.configure(service, tenant):
                return _receipt(binding, "blocked", reason="model_not_configured")
            return await preflight_final(
                prepared, gateway, output, decision.limits, now + timedelta(seconds=loop.time() - start),
                [s.step() for s in decision.baseline], reservation, binding)
    except StoreError as exc:
        return _receipt(binding, "blocked", reason=exc.code)
    except TimeoutError:
        return _receipt(binding, "blocked", reason="token_measurement_deadline_reached")
    except Exception:  # noqa: BLE001 -- never leak model or tokenizer configuration
        return _receipt(binding, "blocked", reason="investigation_model_preparation_failed")
