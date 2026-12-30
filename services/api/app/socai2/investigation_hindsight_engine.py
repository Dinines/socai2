"""Optional Hindsight SDK adapter. The API process need not install the SDK."""

import asyncio
from copy import deepcopy

from .investigation_hindsight_budget import RefreshBlocked, RefreshMeter
from .investigation_hindsight_contracts import (
    RefreshPlan,
    RefreshReply,
    refresh_contract_hash,
)


def _require(condition, code):
    if not condition:
        raise RefreshBlocked(code)


def _sources(current):
    """The actual persisted grounding is distinct from all retained facts."""
    based_on = (current.get("reflect_response") or {}).get("based_on") or {}
    ids = {}
    for kind, entries in based_on.items():
        if not entries:
            continue
        _require(
            kind in {"world", "experience", "observation"}, "unsupported_grounding"
        )
        for entry in entries:
            uid = entry.get("id")
            _require(isinstance(uid, str) and uid.strip(), "invalid_grounding")
            ids[uid] = None
    return list(ids)


class HindsightGateway:
    """One authenticated engine wired exclusively to the supplied metered transport."""

    def __init__(
        self, engine, request_context, meter: RefreshMeter, *, refresh_error=()
    ):
        self._refresh_error = refresh_error
        self.engine = engine
        self.auth = {"request_context": request_context}
        self.meter = meter

    async def refresh(self, plan: RefreshPlan) -> RefreshReply:
        try:
            self.meter.begin(plan.limits, call_plan=plan.call_plan)
        except RefreshBlocked as exc:
            return RefreshReply(execution="not_sent", error=exc.args[0])

        units, retired, facts = {}, [], []
        content = structured = error = None
        try:
            async with asyncio.timeout(plan.limits.deadline_seconds):
                await self._sync(plan, units, retired)
                self.meter.generating = True
                try:
                    result = await self.engine.refresh_mental_model(
                        plan.bank_id, plan.model_id, mode="full", **self.auth
                    )
                except self._refresh_error as exc:
                    # SDK preserves the OLD document on extraction failure. Never
                    # read it back as a response to this refresh.
                    if (
                        exc.reason == "structured_output_failed"
                        and exc.outcome == "refresh_failed_structured_output"
                        and self.meter.calls
                        and self.meter.calls == self.meter.completed
                        and not self.meter.error
                    ):
                        raise RefreshBlocked("structured_output_failed") from None
                    raise
                finally:
                    self.meter.generating = False
                _require(
                    result.get("bank_id",plan.bank_id)==plan.bank_id
                    and result.get("model_id",plan.model_id)==plan.model_id
                    and result.get("id",plan.model_id)==plan.model_id, "question_mismatch"
                )
                text = result.get("content")
                _require(
                    isinstance(text, str) and text.strip() and "\0" not in text,
                    "missing_content",
                )
                text.encode("utf-8")
                content = text
                current = await self._model(plan)
                _require(
                    current and current["content"] == content,
                    "refresh_readback_mismatch",
                )
                structured = (current.get("reflect_response") or {}).get(
                    "structured_output"
                )
                facts.extend(_sources(current))
                _require(current.get("is_stale") is False, "stale_model")
                # A missing/unknown based_on id remains visible for the question-level
                # coverage check. Also detect changes to our actual retained facts.
                for document, ids in units.items():
                    await self._verify(plan, document, ids)
        except RefreshBlocked as exc:
            error = exc.args[0]
        except asyncio.CancelledError:
            self.meter.abort("refresh_cancelled", unknown=True)
            raise
        except TimeoutError:
            self.meter.abort("refresh_timeout", unknown=True)
        except Exception:  # noqa: BLE001 - sanitize provider exceptions at the SDK boundary
            # SDK exceptions may contain source text or a provider response. Never
            # persist them or retry a write whose outcome is ambiguous.
            self.meter.abort("sdk_error", unknown=True)
        finally:
            usage = self.meter.finish()
        error = self.meter.error or error
        if not error and not usage.model_calls:
            error = "generation_not_metered"
        execution = (
            "unknown" if self.meter.unknown else "failed" if error else "returned"
        )
        return RefreshReply(
            execution=execution,
            error=error,
            content=content,
            structured_output=structured,
            units=units,
            retired=retired,
            facts=facts,
            usage=usage,
        )

    async def _model(self, plan, *, previous_hash=None):
        current = await self.engine.get_mental_model(
            plan.bank_id, plan.model_id, **self.auth
        )
        if current is not None:
            _require(
                current["bank_id"] == plan.bank_id and current["id"] == plan.model_id,
                "question_mismatch",
            )
            trigger = current.get("trigger") or {}
            _require(
                trigger.get("exclude_mental_models") is True
                and trigger.get("keep_trace") is True
                and current.get("max_tokens") == self.meter.max_tokens,
                "model_contract_mismatch",
            )
            schema = trigger.get("response_schema")
            if previous_hash is not None:
                _require(
                    refresh_contract_hash(current["source_query"], schema)
                    == previous_hash,
                    "previous_contract_mismatch",
                )
            else:
                _require(current["source_query"] == plan.query, "question_mismatch")
                _require(schema == plan.response_schema, "model_contract_mismatch")
        return current

    async def _verify(self, plan, document, ids, *, retired=False):
        bank = plan.bank_id
        row = await self.engine.get_document(document, bank, **self.auth)
        _require(
            ids
            and len(set(ids)) == len(ids)
            and all(isinstance(uid, str) and uid.strip() for uid in ids)
            and row
            and row["bank_id"] == bank
            and row["id"] == document
            and row["memory_unit_count"] == (0 if retired else len(ids)),
            "document_mismatch",
        )
        if document in plan.documents:
            _require(
                row["original_text"] == plan.documents[document], "document_changed"
            )
        for uid in ids:
            item = await self.engine.get_memory_unit(bank, uid, **self.auth)
            _require(
                item
                and item.get("bank_id",bank)==bank
                and item["id"] == uid
                and item["document_id"] == document
                and item["state"] == ("invalidated" if retired else "valid"),
                "fact_mismatch",
            )

    async def _sync(self, plan, units, retired):
        _require(
            type(self.meter.max_tokens) is int
            and 0 < self.meter.max_tokens <= plan.limits.max_output_tokens,
            "model_output_limit",
        )
        bank, prior = plan.bank_id, plan.previous_units
        _require(prior or plan.previous_contract_hash is None, "model_receipt_mismatch")
        # SDK 1.3 requires an existing bank for configuration reads. Never
        # recreate a missing bank behind an earlier write receipt.
        if not prior:
            await self.engine.ensure_bank_profile(bank, **self.auth)
        settings = await self.engine.get_bank_config(bank, **self.auth)
        _require(
            settings.config.get("retain_extraction_mode") == "chunks"
            and not settings.config.get("retain_default_strategy"),
            "chunks_required",
        )
        current = await self._model(plan, previous_hash=plan.previous_contract_hash)
        _require((current is not None) == bool(prior), "model_receipt_mismatch")
        # Validate the entire previous receipt before any mutation, including
        # exact membership and counts of documents about to be withdrawn.
        for document, ids in prior.items():
            await self._verify(plan, document, ids)
        for document in plan.documents.keys() - prior.keys():
            _require(
                await self.engine.get_document(document, bank, **self.auth) is None,
                "document_exists",
            )
        for document, text in plan.documents.items():
            if document in prior:
                units[document] = prior[document]
            else:
                (ids,) = await self.engine.retain_batch_async(
                    bank, [{"content": text, "document_id": document}], **self.auth
                )
                await self._verify(plan, document, ids)
                units[document] = ids
        for document, ids in prior.items():
            if document not in plan.documents:
                for uid in ids:
                    await self.engine.update_memory_unit(
                        bank, uid, state="invalidated", **self.auth
                    )
                await self._verify(plan, document, ids, retired=True)
                retired.append(document)
        if current is not None and (
            current["source_query"] == plan.query
            and current["trigger"].get("response_schema") == plan.response_schema
        ):
            return
        trigger = {"keep_trace": True, "exclude_mental_models": True}
        if plan.response_schema is not None:
            trigger["response_schema"] = deepcopy(plan.response_schema)
        if current is None:
            await self.engine.create_mental_model(
                bank,
                "review",
                plan.query,
                "",
                mental_model_id=plan.model_id,
                trigger=trigger,
                max_tokens=self.meter.max_tokens,
                **self.auth,
            )
        else:
            # The application already bound this exact prior query/schema to the
            # same question. Change only the new manifest and extraction shape.
            await self.engine.update_mental_model(
                bank,
                plan.model_id,
                source_query=plan.query,
                trigger=trigger,
                **self.auth,
            )
        _require(await self._model(plan) is not None, "model_not_stored")
