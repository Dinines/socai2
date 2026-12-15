"""One meter per isolated SDK transport. Charge every internal model call."""

from threading import Lock
from time import monotonic

from .investigation_hindsight_contracts import (
    RefreshLimits,
    RefreshStage,
    RefreshUsage,
    Stage,
)


class RefreshBlocked(Exception):
    """The arguments are internal codes, never an upstream error message."""


class RefreshMeter:
    """The injected SDK's only transport must reserve before it sends a request.

    The transport enforces the same hard context/output bounds on the upstream.
    Reserve an entire context per generation. Keep embedding counts separate.
    Never let a late response from an uncertain call enter another refresh.
    """

    def __init__(self, *, max_tokens: int):
        self.max_tokens = max_tokens
        self._lock = Lock()
        self.active = False
        self._closed = False

    def begin(
        self, limits: RefreshLimits, *, call_plan: list[RefreshStage] | None = None
    ) -> None:
        with self._lock:
            if self.active or self._closed:
                raise RefreshBlocked("transport_unavailable")
            self.planned = {item.stage: item for item in call_plan or ()}
            if not self.planned or len(self.planned) != len(call_plan):
                raise RefreshBlocked("call_plan_invalid")
            self.stages = []
            self.active = True
            self.limits = limits
            self.until = monotonic() + limits.deadline_seconds
            self.generating = False
            self.calls = self.embeddings = self.reserved = 0
            self.completed = self.inputs = self.outputs = 0
            self.error = None
            self.unknown = False

    def abort(self, code: str, *, unknown: bool = False) -> None:
        with self._lock:
            if self.active:
                self.error = self.error or code
                self.unknown |= unknown

    def _block(self, code):
        self.error = self.error or code
        raise RefreshBlocked(self.error)

    def reserve(
        self, *, stage: Stage, context=None, output=None, before_send=None
    ) -> float:
        """Reserve exactly once at dispatch. Return the remaining network timeout."""
        with self._lock:
            if not self.active:
                raise RefreshBlocked("outside_refresh")
            if self.error:
                raise RefreshBlocked(self.error)
            remaining = self.until - monotonic()
            if remaining <= 0:
                self._block("refresh_deadline")
            limits = self.limits
            if stage not in self.planned:
                self._block("unplanned_stage")
            if stage != "embed":
                if not self.generating:
                    self._block("outside_generation")
                if type(context) is not int or not 0 < context <= limits.context_tokens:
                    self._block("model_context_limit")
                if type(output) is not int or not 0 < output <= min(
                    context, limits.max_output_tokens, self.max_tokens
                ):
                    self._block("model_output_limit")
                if limits.exceeds_call_limit(self.calls + 1):
                    self._block("model_call_limit")
                if self.reserved + context > limits.max_total_tokens:
                    self._block("model_token_limit")
            if before_send is not None:
                before_send(self.planned[stage])
            self.stages.append(stage)
            if stage == "embed":
                self.embeddings += 1
            else:
                self.calls += 1
                self.reserved += context
            return min(remaining, limits.single_model_timeout_seconds)

    def record(self, inputs, outputs, *, context: int, output: int) -> None:
        with self._lock:
            if not self.active or self.completed >= self.calls:
                raise RefreshBlocked("unexpected_response")
            if not all(type(n) is int and n >= 0 for n in (inputs, outputs)):
                self._block("usage_missing")
            self.inputs += inputs
            self.outputs += outputs
            self.completed += 1
            if outputs > output or inputs + outputs > context:
                self._block("usage_exceeded")

    def finish(self) -> RefreshUsage:
        with self._lock:
            self.active = False
            if self.completed != self.calls:
                self.unknown = True
                self.error = self.error or "usage_missing"
            self._closed = self.unknown
            measured = self.calls and self.completed == self.calls
            return RefreshUsage(
                stages=list(self.stages),
                model_calls=self.calls,
                embedding_calls=self.embeddings,
                input_tokens=self.inputs if measured else None,
                output_tokens=self.outputs if measured else None,
            )
