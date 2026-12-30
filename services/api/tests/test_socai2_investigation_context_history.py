"""Exercise the history purpose and its native card checks without network calls."""

import hashlib
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from app.socai2 import knowledge_config, knowledge_history, knowledge_source
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.investigation_context_history import recall_history
from test_historical_alert_knowledge import profile as history_profile
from test_historical_alert_knowledge import source
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic fixture
)


class History:
    def __init__(self, context):
        self.tenant = uuid4()
        self.context = context
        self.profile = history_profile()
        self.profile.topics.max_queries = 2
        self.profile.purposes[knowledge_history.PURPOSE].candidate_limit = 4
        self.materials = {}
        self.keys = []
        self.outcomes = []
        self.row = source()
        self.row["material"]["ocsf_json"]["process"].update(
            name="archive-worker", private_detail=uuid4().hex
        )
        self.row["feedback"]["input_material_id"] = str(uuid4())
        self.row["alert"]["source_namespace"] = "lyc-memory"
        for index, (aid, alert) in enumerate(context.alerts.items()):
            alert.alert.update(source_namespace="lyc-memory", title=f"归档任务 {index}")
            self.materials[aid] = {
                "id": alert.material["id"],
                "ocsf_json": {
                    "process": {"name": "archive-worker", "cmd_line": str(index)}
                },
            }
        self.row["alert"]["tenant_id"] = str(self.tenant)
        for kind in ("triage","feedback"):
            if self.row[kind]:
                self.row[kind]["assessed_at"] = context.captured_at.isoformat()
        self.card = knowledge_history.card_from(self.row, self.profile)
        self.document = {
            "tenant_id": self.tenant,
            "id": knowledge_history.document_id(self.tenant, self.card),
            "title": "历史参考",
            "doc_kind": "other",
            "tags": [self.profile.purposes[knowledge_history.PURPOSE].tag],
            "source_url": None,
            "chunk_index": 0,
            "chunk_total": 1,
            "row_generation":"1","revision":0,"available":True,
            "created_at":context.captured_at,"updated_at":context.captured_at,
            "content": knowledge_history.serialize(self.card),
        }
        self.hit = {
            "id": str(self.document["id"]),
            "score": 0.85,
            "payload": {
                "embedding_model": self.profile.embedding.model,
                "content_sha256": knowledge_config.content_hash(self.document),
                "purposes": [knowledge_history.PURPOSE],
            },
        }

    @asynccontextmanager
    async def transaction(self, tenant, *, readonly):
        assert tenant == self.tenant and readonly
        yield SimpleNamespace(db=self)

    async def execute(self, _statement, params=None):
        if params is None:
            assert "clock_timestamp" in str(_statement)
            return SimpleNamespace(scalar_one=lambda: datetime.now(UTC))
        assert params["tenant"] == self.tenant
        docs = [self.document] if params["ids"] else []
        return SimpleNamespace(mappings=lambda: docs)

    async def source_row(self, db, tenant, aid):
        assert db is self and tenant == self.tenant and aid == self.row["alert"]["id"]
        return self.row

    calls = ()

    async def check(self):
        pass

    async def embed(self, texts):
        return [[0.5] for _ in texts]

    async def search(self, tenant, key, _vector):
        assert tenant == self.tenant and key["purpose"] == knowledge_history.PURPOSE
        from app.socai2.knowledge_lifecycle import index_metadata, valid_purposes
        self.hit["payload"] = {**index_metadata(self.document,self.profile,key["profile_sha256"],
            valid_purposes(self.document,self.profile)),"source_alert_id":self.row["alert"]["id"],
            "event_epoch":datetime.fromisoformat(self.card["event"]["event_time"]).timestamp()}
        self.keys.append(key)
        outcome = self.outcomes.pop(0) if self.outcomes else [self.hit]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def recall(self, *members):
        return await recall_history(
            self, self.tenant, self.context, self.materials, set(members)
        )


def _history(monkeypatch, frozen):
    monkeypatch.delenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE", raising=False)
    monkeypatch.delenv("SOCAI2_KNOWLEDGE_PROFILE", raising=False)
    start = datetime(2026, 11, 2, tzinfo=UTC)
    scope = frozen.scope.model_copy(
        update={"window_start": start, "window_end": start + timedelta(hours=1)}
    )
    fixture = History(frozen.model_copy(update={"scope": scope}))
    monkeypatch.setattr(knowledge_source, "Vectors", lambda _profile: fixture)
    monkeypatch.setattr(knowledge_history, "source_row", fixture.source_row)
    return fixture


@pytest.fixture
def history(monkeypatch, frozen):
    fixture = _history(monkeypatch, frozen)
    monkeypatch.setenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE",str(Path(__file__).resolve()))
    monkeypatch.setattr(knowledge_config, "load", lambda **_: (fixture.profile, "frozen"))
    monkeypatch.setattr(knowledge_source, "load", knowledge_config.load)
    return fixture


@pytest.mark.asyncio
async def test_native_history_profile_never_falls_back_to_shared(
    frozen, monkeypatch, tmp_path
):
    fixture = _history(monkeypatch, frozen)
    member = next(iter(fixture.materials))
    private = tmp_path / "history.json"
    shared = tmp_path / "knowledge.json"
    shared.write_text(fixture.profile.model_dump_json())
    fixture.profile.history.sync_after_adopted_triage = False
    private.write_text(fixture.profile.model_dump_json(indent=2))

    async def check_source(expected):
        result = await fixture.recall(member)
        assert result["status"] == "matched" and result["items"]
        assert (
            result["profile_sha256"]
            == hashlib.sha256(expected.read_bytes()).hexdigest()
        )
        assert fixture.keys[-1]["profile_sha256"] == result["profile_sha256"]
        assert str(private) not in json.dumps(result)

    monkeypatch.setenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE", str(private))
    assert not knowledge_config.configured()
    await check_source(private)
    monkeypatch.setenv("SOCAI2_KNOWLEDGE_PROFILE", str(shared))
    await check_source(private)
    assert knowledge_config.load()[1] == hashlib.sha256(shared.read_bytes()).hexdigest()
    monkeypatch.delenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE")
    assert (await fixture.recall(member))["status"] == "not_queried"


@pytest.mark.asyncio
async def test_explicit_bad_or_changed_profile_never_uses_the_shared_backend(
    frozen, monkeypatch, tmp_path
):
    fixture = _history(monkeypatch, frozen)
    member = next(iter(fixture.materials))
    shared = tmp_path / "knowledge.json"
    shared.write_text(fixture.profile.model_dump_json())
    monkeypatch.setenv("SOCAI2_KNOWLEDGE_PROFILE", str(shared))
    monkeypatch.setattr(
        knowledge_source, "Vectors", lambda _: pytest.fail("backend accessed")
    )
    private = tmp_path / "history.json"
    for path in ("", "knowledge.json", str(private)):
        monkeypatch.setenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE", path)
        result = await fixture.recall(member)
        assert result["status"] == "failed"
        assert result["gaps"] == [{"reason": "knowledge_profile_missing_or_invalid"}]
    raw = fixture.profile.model_dump(mode="json")
    private.write_text(
        json.dumps({**raw, "embedding": {**raw["embedding"], "protocol": ""}})
    )
    assert (await fixture.recall(member))["status"] == "failed"
    raw["purposes"].pop(knowledge_history.PURPOSE)
    private.write_text(json.dumps({**raw, "history": None}))
    result = await fixture.recall(member)
    assert result["status"] == "not_queried"
    assert result["gaps"] == [{"reason": "history_purpose_unavailable"}]

    private.write_bytes(shared.read_bytes())
    selectors = knowledge_config.selectors

    def change_after_selection(*args):
        keys = selectors(*args)
        private.write_bytes(private.read_bytes() + b"\n")
        return keys

    monkeypatch.setattr(knowledge_config, "selectors", change_after_selection)
    changed = await fixture.recall(member)
    assert changed["status"] == "failed"
    assert changed["gaps"][0]["reason"] == "knowledge_profile_changed"


@pytest.mark.asyncio
async def test_restrict_topic_but_exclude_every_frozen_member(history):
    first, second = history.materials
    result = await history.recall(first)
    assert result["status"] == "matched"
    (key,) = history.keys
    assert key["alert_ids"] == [first]
    assert set(key["filters"]["exclude_alert_ids"]) == {first, second}
    (item,) = result["items"]
    assert item["alert_ids"] == [first]
    assert item["reference"]["source"] == history.card["source"]
    view = item["view"]
    assert view["role"] == "historical_reference"
    assert view["event_time"] == history.card["event"]["event_time"]
    assert view["triage"]["rationale"] == history.row["triage"]["rationale"]
    assert "feedback" not in view
    assert view["observations"] == [
        {"field": "ocsf.process.name", "value": "archive-worker"}
    ]
    assert history.row["alert"]["id"] not in json.dumps(view)
    assert "private_detail" not in json.dumps(result)


@pytest.mark.asyncio
async def test_same_card_only_lists_members_that_actually_matched(history):
    first, second = sorted(history.materials)
    result = await history.recall(first, second)
    (item,) = result["items"]
    assert item["alert_ids"] == [first, second]
    assert [m["alert_ids"] for m in item["reference"]["matches"]] == [[first], [second]]
    history.outcomes = [[], [history.hit]]
    result = await history.recall(first, second)
    assert result["items"][0]["alert_ids"] == [second]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "status"),
    [
        ([], "empty"),
        (SourceUnavailable("knowledge_query_limit"), "failed"),
        (httpx.ReadTimeout("test"), "unknown"),
    ],
)
async def test_empty_failure_and_unconfirmed_are_distinct(history, response, status):
    history.outcomes = [response]
    result = await history.recall(next(iter(history.materials)))
    assert result["status"] == status and not result["items"]
    assert bool(result["gaps"]) == (status != "empty")


@pytest.mark.asyncio
async def test_incomplete_lookup_keeps_other_members_without_widening_scope(history):
    first, second = sorted(history.materials)
    history.outcomes = [[history.hit], SourceUnavailable("knowledge_profile_changed")]
    result = await history.recall(first, second)
    assert result["status"] == "partial" and result["items"][0]["alert_ids"] == [first]
    assert result["gaps"][0]["alert_ids"] == [second]
    history.profile.topics.max_queries = 1
    result = await history.recall(first, second)
    assert result["status"] == "partial"
    assert result["gaps"] == [
        {"reason": "knowledge_query_budget", "alert_ids": [second]}
    ]


@pytest.mark.asyncio
async def test_superseded_source_is_a_gap_not_an_empty_lookup(history):
    history.row["alert"]["latest_material_id"] = str(uuid4())
    result = await history.recall(next(iter(history.materials)))
    assert result["status"] == "partial" and not result["items"]
    assert result["gaps"][0]["reason"] == "history_superseded"


@pytest.mark.asyncio
async def test_nonfinite_score_cannot_break_saving_other_members(history):
    first, second = sorted(history.materials)
    history.outcomes = [[{**history.hit, "score": float("nan")}], [history.hit]]
    result = await history.recall(first, second)
    assert result["status"] == "partial"
    assert result["items"][0]["alert_ids"] == [second]
    assert result["gaps"][0]["reason"] == "knowledge_vector_response_invalid"
    json.dumps(result, allow_nan=False)


@pytest.mark.asyncio
async def test_no_topic_window_or_profile_never_falls_back_to_network(
    history, monkeypatch
):
    aid = next(iter(history.materials))
    history.materials[aid].pop("ocsf_json")
    assert (await history.recall(aid))["status"] == "not_queried"
    history.context = history.context.model_copy(
        update={
            "scope": history.context.scope.model_copy(
                update={"window_start": None, "window_end": None}
            )
        }
    )
    result = await history.recall(aid)
    assert result["gaps"][0]["reason"] == "history_window_not_defined"
    monkeypatch.delenv("SOCAI2_INVESTIGATION_HISTORY_PROFILE")
    result = await history.recall(aid)
    assert result["gaps"][0]["reason"] == "knowledge_profile_missing"
    assert not history.keys


@pytest.mark.asyncio
async def test_configured_but_invalid_profile_is_failed_without_lookup(
    history, monkeypatch
):
    def invalid_profile(**kwargs):
        raise SourceUnavailable("knowledge_profile_missing_or_invalid")

    monkeypatch.setattr(knowledge_config, "load", invalid_profile)
    result = await history.recall(*history.materials)
    assert result["status"] == "failed"
    assert result["gaps"] == [{"reason": "knowledge_profile_missing_or_invalid"}]
    assert not history.keys
