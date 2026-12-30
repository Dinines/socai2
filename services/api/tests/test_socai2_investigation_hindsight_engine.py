"""SDK boundary tests without Hindsight, a model, or a database."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2.investigation_hindsight_budget import RefreshBlocked, RefreshMeter
from app.socai2.investigation_hindsight_contracts import (
    RefreshLimits,
    RefreshPlan,
    refresh_contract_hash,
)
from app.socai2.investigation_hindsight_engine import HindsightGateway
from app.socai2.investigation_hindsight_projection import refresh_stages


class RefreshError(Exception):
    reason = "structured_output_failed"
    outcome = "refresh_failed_structured_output"


class Engine:
    def __init__(self, meter):
        self.meter = meter
        self.docs, self.units = {}, {}
        self.model = None
        self.banks = set()
        self.creation_count = self.generations = 0
        self.actions = []
        self.refresh_error = None
        self.extract_error = None
        self.projection = {"checks": [{"ref": uuid4().hex}], "n": 0}

    async def ensure_bank_profile(self, bank, *, request_context):
        assert bank not in self.banks
        self.banks.add(bank)

    async def get_bank_config(self, bank, *, request_context):
        assert bank in self.banks
        return SimpleNamespace(config={"retain_extraction_mode": "chunks"})

    async def get_document(self, doc, bank, *, request_context):
        if (bank, doc) in self.docs:
            count = sum(
                row["document_id"] == doc and row["state"] == "valid"
                for row in self.units.values()
            )
            return {
                "bank_id": bank,
                "id": doc,
                "original_text": self.docs[bank, doc],
                "memory_unit_count": count,
            }

    async def retain_batch_async(self, bank, docs, *, request_context):
        self.meter.reserve(stage="embed")
        (item,) = docs
        assert set(item) == {"document_id", "content"}
        doc = item["document_id"]
        self.docs[bank, doc] = item["content"]
        self.actions.append(("retain", bank, doc))
        ids = [uuid4().hex, uuid4().hex]
        for uid in ids:
            self.units[bank, uid] = {"id": uid, "document_id": doc, "state": "valid"}
        return [ids]

    async def get_memory_unit(self, bank, uid, *, request_context):
        return self.units.get((bank, uid))

    async def update_memory_unit(self, bank, uid, *, state, request_context):
        self.actions.append((state, bank, uid))
        self.units[bank, uid]["state"] = state

    async def get_mental_model(self, bank, model, *, request_context):
        return self.model

    async def create_mental_model(
        self,
        bank,
        name,
        query,
        text,
        *,
        mental_model_id,
        trigger,
        max_tokens,
        request_context,
    ):
        assert trigger["exclude_mental_models"]
        self.creation_count += 1
        self.model = {
            "id": mental_model_id,
            "bank_id": bank,
            "source_query": query,
            "trigger": trigger,
            "max_tokens": max_tokens,
        }

    async def update_mental_model(
        self, bank, model, *, source_query, trigger, request_context
    ):
        self.actions.append(("update", bank, model))
        self.model.update(source_query=source_query, trigger=trigger)

    async def refresh_mental_model(self, bank, model, *, mode, request_context):
        assert self.model["bank_id"] == bank and self.model["id"] == model
        assert mode == "full"
        projected = self.model["trigger"].get("response_schema") is not None
        for stage in (
            ["search", "document", "extract"] if projected else ["search", "document"]
        ):
            self.meter.reserve(stage=stage, context=32, output=4)
            self.generations += 1
            if self.refresh_error:
                raise self.refresh_error
            self.meter.record(12, 3, context=32, output=4)
        if self.extract_error:
            raise self.extract_error
        # Only one fact from the last document is actually cited.
        self.model.update(
            content=uuid4().hex,
            is_stale=False,
            reflect_response={
                "based_on": {"world": [{"id": next(reversed(self.units))[1]}]}
            },
        )
        if projected and self.projection is not None:
            self.model["reflect_response"]["structured_output"] = self.projection
        return {"content": self.model["content"]}


@pytest.fixture
def setup():
    meter = RefreshMeter(max_tokens=4)
    engine = Engine(meter)
    gateway = HindsightGateway(engine, object(), meter, refresh_error=RefreshError)
    plan = RefreshPlan(
        bank_id=uuid4().hex,
        model_id=uuid4().hex,
        query=uuid4().hex,
        documents={uuid4().hex: uuid4().hex for _ in range(2)},
        call_plan=refresh_stages(),
        previous_units={},
        limits=RefreshLimits(
            max_model_calls=2,
            max_total_tokens=64,
            max_output_tokens=4,
            context_tokens=32,
            deadline_seconds=10,
            single_model_timeout_seconds=4,
        ),
    )
    return gateway, engine, plan


@pytest.mark.asyncio
async def test_refresh_reuses_exact_units_and_withdraws_all_chunks(setup):
    gateway, engine, plan = setup
    first = await gateway.refresh(plan)
    assert first.execution == "returned"
    assert first.usage.model_dump() == {
        "model_calls": 2,
        "stages": ["embed", "embed", "search", "document"],
        "embedding_calls": 2,
        "input_tokens": 24,
        "output_tokens": 6,
    }
    drop, keep = plan.documents
    add = uuid4().hex
    assert first.facts == first.units[keep][-1:]
    engine.actions.clear()
    second = await gateway.refresh(
        plan.model_copy(
            update={
                "documents": {keep: plan.documents[keep], add: uuid4().hex},
                "previous_units": first.units,
            }
        )
    )
    assert second.execution == "returned" and second.retired == [drop]
    assert second.usage.embedding_calls == 1 and engine.creation_count == 1
    assert engine.actions == [
        ("retain", plan.bank_id, add),
        *(("invalidated", plan.bank_id, uid) for uid in first.units[drop]),
    ]
    assert second.units[keep] == first.units[keep]
    assert second.facts == second.units[add][-1:]


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["document", "foreign_fact", "incomplete", "query"])
async def test_refuses_wrong_prior_before_writing(setup, fault):
    gateway, engine, plan = setup
    first = await gateway.refresh(plan)
    drop, keep = plan.documents
    units = first.units
    documents = {keep: plan.documents[keep]}
    query = plan.query
    if fault == "document":
        documents[keep] = uuid4().hex
    if fault == "foreign_fact":
        units[drop] = units[keep]
    if fault == "incomplete":
        units[drop] = units[drop][:1]
    if fault == "query":
        query = uuid4().hex
    engine.actions.clear()
    reply = await gateway.refresh(
        plan.model_copy(
            update={
                "previous_units": units,
                "documents": documents,
                "query": query,
            }
        )
    )
    assert reply.execution == "failed" and not engine.actions
    assert not reply.usage.model_calls and not reply.usage.embedding_calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,limit,count,error",
    [
        ("max_model_calls", 1, 1, "model_call_limit"),
        ("max_total_tokens", 63, 1, "model_token_limit"),
        ("max_output_tokens", 3, 0, "model_output_limit"),
        ("context_tokens", 31, 0, "model_context_limit"),
    ],
)
async def test_every_generation_is_bounded_before_send(
    setup, field, limit, count, error
):
    gateway, engine, plan = setup
    limits = plan.limits.model_copy(update={field: limit})
    reply = await gateway.refresh(plan.model_copy(update={"limits": limits}))
    assert reply.error == error and reply.execution == "failed"
    assert engine.generations == reply.usage.model_calls == count
    assert reply.usage.output_tokens == (3 if count else None)


@pytest.mark.asyncio
async def test_no_retry_no_raw_exception_and_no_assumed_usage(setup):
    gateway, engine, plan = setup
    marker = uuid4().hex
    engine.refresh_error = RuntimeError(marker)
    reply = await gateway.refresh(plan)
    assert marker not in reply.model_dump_json()
    assert reply.execution == "unknown" and reply.error == "sdk_error"
    assert reply.usage.model_calls == 1 and reply.usage.input_tokens is None
    assert (await gateway.refresh(plan)).execution == "not_sent"
    assert engine.generations == 1


def test_transport_closes_on_missing_usage_and_rejects_outside_window(setup):
    gateway, _, plan = setup
    meter = gateway.meter
    with pytest.raises(RefreshBlocked, match="outside_refresh"):
        meter.reserve(stage="embed")
    meter.begin(plan.limits, call_plan=plan.call_plan)
    meter.generating = True
    timeout = meter.reserve(stage="document", context=32, output=4)
    assert 0 < timeout <= plan.limits.single_model_timeout_seconds
    with pytest.raises(RefreshBlocked, match="usage_missing"):
        meter.record(None, 1, context=32, output=4)
    with pytest.raises(RefreshBlocked, match="usage_missing"):
        meter.reserve(stage="document", context=32, output=4)
    assert meter.finish().output_tokens is None
    assert meter.unknown


def _projected(plan):
    return plan.model_copy(
        update={
            "limits": plan.limits.model_copy(
                update={"max_model_calls": 3, "max_total_tokens": 96}
            ),
            "response_schema": {
                "type": "object",
                "properties": {
                    "checks": {"type": "array", "items": {"type": "object"}}
                },
            },
        }
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("present", [True, False])
async def test_sdk_document_and_projection_are_independent(setup, present):
    gateway, engine, plan = setup
    if not present:
        engine.projection = None
    plan = _projected(plan)
    reply = await gateway.refresh(plan)
    assert reply.execution == "returned" and reply.content == engine.model["content"]
    assert engine.model["trigger"]["response_schema"] == plan.response_schema
    assert engine.model["max_tokens"] == gateway.meter.max_tokens
    assert reply.facts and reply.structured_output == engine.projection
    assert reply.usage.model_calls == 3 and reply.usage.output_tokens == 9


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field", ["response_schema", "exclude_mental_models", "max_tokens"]
)
async def test_reused_question_requires_matching_trigger_before_write(setup, field):
    gateway, engine, plan = setup
    plan = _projected(plan)
    first = await gateway.refresh(plan)
    engine.actions.clear()
    prior = engine.model if field == "max_tokens" else engine.model["trigger"]
    prior.pop(field)
    reply = await gateway.refresh(
        plan.model_copy(update={"previous_units": first.units})
    )
    assert reply.error == "model_contract_mismatch" and not engine.actions
    assert reply.usage.model_calls == 0


@pytest.mark.asyncio
async def test_schema_extraction_cannot_exceed_original_budget(setup):
    gateway, engine, plan = setup
    reply = await gateway.refresh(
        _projected(plan).model_copy(update={"limits": plan.limits})
    )
    assert reply.error == "model_call_limit"
    assert reply.usage.model_calls == engine.generations == 2
    assert reply.content is None and reply.structured_output is None


@pytest.mark.asyncio
@pytest.mark.parametrize("known", [True, False])
async def test_failed_extraction_does_not_reuse_old_content(setup, known):
    gateway, engine, plan = setup
    plan = _projected(plan)
    first = await gateway.refresh(plan)
    engine.extract_error = RefreshError(uuid4().hex)
    if not known:
        engine.extract_error.outcome = uuid4().hex
    reply = await gateway.refresh(
        plan.model_copy(update={"previous_units": first.units})
    )
    assert first.content and first.structured_output and reply.units == first.units
    assert reply.content is None and reply.structured_output is None and not reply.facts
    assert reply.usage.model_calls == 3
    assert reply.execution == ("failed" if known else "unknown")
    assert reply.error == ("structured_output_failed" if known else "sdk_error")


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [True, False])
async def test_previous_hash_enables_only_a_verified_manifest_update(setup, change):
    gateway, engine, plan = setup
    plan = _projected(plan)
    first = await gateway.refresh(plan)
    prior = refresh_contract_hash(plan.query, plan.response_schema)
    engine.actions.clear()
    next_plan = plan.model_copy(
        update={
            "previous_units": first.units,
            "previous_contract_hash": prior,
            "query": plan.query + uuid4().hex if change else plan.query,
            "response_schema": {
                "type": "object",
                "properties": {"q1": {"type": "object"}},
            }
            if change
            else plan.response_schema,
        }
    )
    reply = await gateway.refresh(next_plan)
    assert reply.execution == "returned"
    assert engine.model["trigger"]["response_schema"] == next_plan.response_schema
    assert engine.model["source_query"] == next_plan.query
    assert engine.actions == (
        [("update", plan.bank_id, plan.model_id)] if change else []
    )
    assert reply.usage.stages == ["search", "document", "extract"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["query", "schema", "hash", "no_hash", "scope"])
async def test_drift_stops_before_retiring_any_unit(setup, fault):
    gateway, engine, plan = setup
    plan = _projected(plan)
    first = await gateway.refresh(plan)
    engine.actions.clear()
    prior = refresh_contract_hash(plan.query, plan.response_schema)
    if fault == "query":
        engine.model["source_query"] = uuid4().hex
    elif fault == "schema":
        engine.model["trigger"]["response_schema"] = {}
    elif fault == "scope":
        engine.model["trigger"]["exclude_mental_models"] = False
    elif fault == "hash":
        prior = uuid4().hex
    else:
        prior = None
    keep = next(iter(plan.documents))
    result = await gateway.refresh(
        plan.model_copy(
            update={
                "previous_contract_hash": prior,
                "previous_units": first.units,
                "documents": {keep: plan.documents[keep]},
                "query": uuid4().hex,
            }
        )
    )
    assert (
        result.execution == "failed" and not engine.actions and not result.usage.stages
    )


def test_only_declared_dispatches_can_be_counted(setup):
    gateway, _, plan = setup
    meter = gateway.meter
    with pytest.raises(RefreshBlocked, match="call_plan_invalid"):
        meter.begin(plan.limits)
    meter.begin(
        plan.limits, call_plan=[s for s in plan.call_plan if s.stage == "embed"]
    )
    journal = []
    meter.reserve(stage="embed", before_send=journal.append)
    meter.generating = True
    with pytest.raises(RefreshBlocked, match="unplanned_stage"):
        meter.reserve(stage="search", context=32, output=4, before_send=journal.append)
    usage = meter.finish()
    assert usage.stages == [s.stage for s in journal] == ["embed"]
    assert not usage.model_calls


@pytest.mark.asyncio
@pytest.mark.parametrize("fault",["unit","reply"])
async def test_refuse_foreign_bank(setup,monkeypatch,fault):
    gateway,engine,plan = setup
    name = "get_memory_unit" if fault=="unit" else "refresh_mental_model"
    original = getattr(engine,name)

    async def foreign(*args,**kwargs):
        return {**await original(*args,**kwargs),"bank_id":uuid4().hex}

    monkeypatch.setattr(engine,name,foreign)
    result=await gateway.refresh(plan)
    assert result.execution!="returned"
    assert result.error==("fact_mismatch" if fault=="unit" else "question_mismatch")
