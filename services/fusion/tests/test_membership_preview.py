"""Step 05. Synthetic Fusion inputs; no live worker, broker, cache or model."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from pydantic import ValidationError

from app.models.alert import CorrelationBasis, FusedAlert, RawAlert
from app.services.delivery_recovery import make_snapshot
from app.services.membership_preview import (
    MembershipPolicy,
    Snapshot,
    capture_snapshot,
    decide_membership,
)
from app.services.membership_preview.identity import freeze
from app.services.membership_preview.snapshot import Candidate, Member

ROOT = "raw_event.ocsf_event."
AT = datetime(2026, 1, 1, tzinfo=UTC)
GROUP = "metadata.correlation_uid"
PROCESS = ("device.uid", "process.uid")
SESSION = (
    "device.uid",
    "actor.user.domain",
    "actor.user.uid",
    "actor.session.uid",
    "actor.session.created_time",
    "actor.session.expiration_time",
    "class_uid",
    "activity_id",
    "status_id",
)


def alert(tenant, doc, *, at=AT, **fields):
    return RawAlert(
        tenant_id=tenant,
        identity_version="source-v1",
        source_alert_id=uuid4(),
        source="lyc-preview",
        connector_type="lyc-preview",
        title=str(uuid4()),
        event_time=at,
        raw_event={"ocsf_event": doc},
        **fields,
    )


def policy(incoming, *paths, **changes):
    source = {
        "tenant_id": incoming.tenant_id,
        "source": incoming.source,
        "connector_type": incoming.connector_type,
        "connector_id": incoming.connector_id,
        "trusted_fields": ["event_time", *(ROOT + key for key in paths)],
    }
    return MembershipPolicy.model_validate(
        {
            "rule_version": str(uuid4()),
            "window_seconds": 60,
            "max_span_seconds": 120,
            "late_tolerance_seconds": 30,
            "max_members": 5,
            "outcome_policy": "same_only",
            "sources": [source],
            **changes,
        }
    )


def candidate(*alerts):
    members = tuple(Member(json.dumps({"alert_id": str(a.deterministic_id())}), freeze(a), ()) for a in alerts)
    return Candidate(uuid4(), 1, "new", None, "fusion.v1", members, False)


def snapshot(incoming, *candidates, received=AT):
    return Snapshot(freeze(incoming), received, None, candidates, (), len(candidates))


def process(device, instance, group=None):
    doc = {"device": {"uid": device}, "process": {"uid": instance}}
    if group:
        doc["metadata"] = {"correlation_uid": group}
    return doc


def session(outcome):
    return {
        "device": {"uid": "d"},
        "actor": {
            "user": {"uid": "u", "domain": "realm"},
            "session": {
                "uid": "s",
                "created_time": int(AT.timestamp() - 30) * 1000,
                "expiration_time": int(AT.timestamp() + 30) * 1000,
            },
        },
        "class_uid": 3002,
        "activity_id": 1,
        "status_id": outcome,
    }


def test_cross_target_conflict_and_hard_exclusions():
    t = uuid4()
    incoming = alert(t, process("d", "p", "g"))
    a = candidate(alert(t, process("d", "other", "g")))
    b = candidate(alert(t, process("d", "p")))
    p = policy(incoming, GROUP, *PROCESS, max_members=2)
    result = decide_membership(snapshot(incoming, a, b), p)
    assert result["action"] == "new_incident"
    assert "conflicting_strong_targets" in result["reasons"]
    assert result == decide_membership(snapshot(incoming, b, a), p)
    for excluded in (
        replace(a, blocked=True),
        replace(a, handling_status="resolved"),
        replace(a, members=a.members + candidate(alert(t, {})).members),
        candidate(alert(t, process("d", "other", "g"), at=AT - timedelta(seconds=61))),
        candidate(alert(t, process("d", "other", "g")).model_copy(update={"source": "lyc-other"})),
    ):
        decision = decide_membership(snapshot(incoming, excluded, b), p)
        assert decision["target_incident_id"] == str(b.incident_id)


def test_outcome_conflict_cannot_be_bypassed_by_another_member():
    t = uuid4()
    incoming = alert(t, session(1))
    s = snapshot(incoming, candidate(alert(t, session(2)), alert(t, session(1))))
    same = decide_membership(s, policy(incoming, *SESSION))
    assert same["action"] == "new_incident"
    assert "outcome_conflict" in same["candidates"][0]["reasons"]
    allow = policy(incoming, *SESSION, outcome_policy="allow_session_change")
    changed = decide_membership(s, allow)
    assert changed["action"] == "join" and changed["outcome_changed"]
    for bad in ("uid", "expiration_time", "created_time"):
        doc = session(2)
        doc["actor"]["session"].pop(bad)
        assert decide_membership(snapshot(incoming, candidate(alert(t, doc))), allow)["action"] == "new_incident"
    expired = session(2)
    expired["actor"]["session"]["expiration_time"] = int(AT.timestamp() * 1000)
    assert decide_membership(snapshot(incoming, candidate(alert(t, expired))), allow)["action"] == "new_incident"


def test_weak_and_mixed_member_evidence_cannot_form_a_strong_key():
    t = uuid4()
    incoming = alert(t, process("d", "p"), username="u", mitre_tactics=["a"])
    s = snapshot(
        incoming,
        candidate(
            alert(t, {"device": {"uid": "d"}}, username="u"),
            alert(t, {"process": {"uid": "p"}}, mitre_tactics=["a"]),
        ),
    )
    decision = decide_membership(s, policy(incoming, *PROCESS))
    assert "weak_only" in decision["reasons"]
    assert all(m["weak_paths"] and not m["matches"] for m in decision["candidates"][0]["members"])
    other = candidate(alert(t, process("other", "p"), username="u"))
    assert decide_membership(snapshot(incoming, other), policy(incoming, *PROCESS))["action"] == "new_incident"
    mixed = candidate(alert(t, process("d", "p")), alert(t, process("other", "p")))
    assert decide_membership(snapshot(incoming, mixed), policy(incoming, *PROCESS))["action"] == "new_incident"
    with pytest.raises(ValidationError):
        policy(incoming, "trusted", "actor.user.name")
    with pytest.raises(ValidationError):
        policy(incoming, *PROCESS, window_seconds=True)


def test_clock_and_incomplete_evidence():
    t = uuid4()
    doc = process("d", "p", "g")
    incoming = alert(t, doc)
    target = candidate(alert(t, doc))
    p = policy(incoming, GROUP, *PROCESS)
    assert decide_membership(snapshot(incoming, target, received=AT + timedelta(seconds=30)), p)["action"] == "join"
    assert (
        decide_membership(snapshot(incoming, target, received=AT + timedelta(seconds=31)), p)["action"]
        == "new_incident"
    )
    spanning = candidate(alert(t, doc), alert(t, doc, at=AT - timedelta(seconds=121)))
    assert "max_span_exceeded" in decide_membership(snapshot(incoming, spanning), p)["candidates"][0]["reasons"]
    timeless = policy(incoming, sources=[{**p.sources[0].model_dump(), "timeless_group": True}])
    for unknown in (
        alert(t, doc, at=None),
        alert(t, doc, at=AT.replace(tzinfo=None)),
        alert(t, doc, field_metadata={"event_time_source": "unknown"}),
        alert(t, doc, field_metadata={"event_time_source": "ocsf.time"}),
        alert(t, doc, field_metadata={"event_time_fallback": True}),
    ):
        assert decide_membership(snapshot(unknown, target), p)["action"] == "new_incident"
        assert decide_membership(snapshot(unknown, target), timeless)["action"] == "join"
    incomplete = replace(target, incident_id=uuid4(), members=(Member("{}", None, ("current_material_missing",)),))
    result = decide_membership(snapshot(incoming, target, incomplete), p)
    assert result["action"] == "new_incident" and not result["complete"]


def test_composite_roles_and_policy_revision():
    t = uuid4()
    incoming = alert(t, session(1), rule_id="family")
    target = candidate(alert(t, session(1), rule_id="family"))
    s = snapshot(incoming, target)
    p = policy(incoming, "device.uid", "actor.user.domain", "actor.user.uid", "class_uid", "activity_id", "status_id")
    assert decide_membership(s, p)["action"] == "new_incident"
    source = p.sources[0].model_dump()
    source["trusted_fields"] |= {"rule_id"}
    p2 = policy(incoming, sources=[source])
    result = decide_membership(s, p2)
    assert result["action"] == "join"
    assert result["candidates"][0]["members"][0]["matches"] == ["composite"]
    assert result["rule_version"] != p.rule_version
    assert decide_membership(s, p)["action"] == "new_incident"


def test_timeless_group_cannot_override_observed_bounds():
    t = uuid4()
    doc = {"metadata": {"correlation_uid": str(uuid4())}}
    incoming = alert(t, doc)
    missing = alert(t, doc, at=None)
    source = policy(incoming, GROUP).sources[0].model_dump()
    p = policy(incoming, window_seconds=90, max_span_seconds=240, sources=[{**source, "timeless_group": True}])

    def compare(subject, *seconds):
        known = [alert(t, doc, at=AT - timedelta(seconds=value)) for value in seconds]
        return decide_membership(snapshot(subject, candidate(missing, *known)), p)

    for subject, offsets in ((incoming, (250,)), (alert(t, doc, at=None), (0, 250))):
        result = compare(subject, *offsets)
        assert result["action"] == "new_incident"
        report = result["candidates"][0]
        assert "max_span_exceeded" in report["reasons"]
        assert report["span_lower_bound_seconds"] == 250 and report["span_seconds"] is None
    far = compare(incoming, 175)
    assert far["action"] == "new_incident"
    assert "outside_window" in far["candidates"][0]["reasons"]
    assert compare(incoming, 175, 90)["action"] == "join"
    assert compare(incoming)["action"] == "join"
    assert compare(alert(t, doc, at=None))["action"] == "join"


def test_no_inferred_status_or_source_time():
    t = uuid4()
    incoming = alert(t, session(1))
    target = candidate(alert(t, session(2)))
    untrusted = policy(incoming, *SESSION[:-1], outcome_policy="allow_session_change")
    result = decide_membership(snapshot(incoming, target), untrusted)
    assert "outcome_unproven" in result["candidates"][0]["reasons"]
    allow = policy(incoming, *SESSION, outcome_policy="allow_session_change")
    for value in (AT.replace(tzinfo=None).isoformat(), (AT - timedelta(minutes=2)).isoformat(), False):
        shifted = alert(t, {**session(1), "time": value}, field_metadata={"event_time_source": "ocsf.time"})
        result = decide_membership(snapshot(shifted, target), allow)
        assert result["incoming"]["time_issue"] == "time_source_mismatch"
        assert result["action"] == "new_incident"


def test_multiple_targets_and_direct_ocsf_event():
    tenant = uuid4()
    doc = {"class_uid": 1007, **process("d", "p")}

    def event():
        identity = str(uuid4())
        return RawAlert(
            tenant_id=tenant,
            source="lyc-event",
            connector_type="lyc-event",
            title=str(uuid4()),
            event_time=AT,
            identity_version="event-v1",
            identity_event_id=identity,
            identity_origin="rule",
            source_event_ids=[identity],
            rule_id="family",
            raw_event=doc,
        )

    incoming = event()
    source = policy(incoming).sources[0].model_dump()
    source["trusted_fields"] |= {"raw_event." + key for key in PROCESS}
    p = MembershipPolicy.model_validate_json(policy(incoming, sources=[source]).model_dump_json())
    a, b = candidate(event()), candidate(event())
    both = decide_membership(snapshot(incoming, a, b), p)
    assert "multiple_strong_targets" in both["reasons"]
    assert decide_membership(snapshot(incoming, a), p)["action"] == "join"
    assert decide_membership(snapshot(incoming, a), policy(incoming, *PROCESS))["action"] == "new_incident"


def test_known_exclusions_do_not_hide_a_distinct_target():
    t = uuid4()
    incoming = alert(t, process("d", "p"))
    target = candidate(alert(t, process("d", "p")))
    p = policy(incoming, *PROCESS, max_members=2)
    missing = Member("{}", None, ("current_material_missing",))
    legacy = Member("{}", None, ("current_material_unstable_identity",))
    unknown = replace(candidate(), members=(missing,))
    for excluded in (
        replace(unknown, handling_status="resolved"),
        replace(unknown, blocked=True),
        replace(unknown, members=(missing, missing)),
        replace(unknown, members=(legacy,)),
    ):
        result = decide_membership(snapshot(incoming, excluded, target), p)
        assert result["target_incident_id"] == str(target.incident_id)
    assert decide_membership(snapshot(incoming, unknown, target), p)["action"] == "new_incident"


async def _seed(conn, analysis, raw, incident_id, *, revision=None):
    """Seed pre-142 records directly, including old material revisions and legacy IDs."""
    from app.services import socai2_projection as projection
    from app.services.socai2_analysis_tasks import register_initial
    from app.services.socai2_sink import insert

    raw.id = raw.deterministic_id()
    basis = CorrelationBasis(
        entity_type=None,
        entity_value=None,
        tactic=None,
        correlation_key=raw.correlation_key(),
        window_seconds=90,
        max_alerts=2,
        decision="new_incident",
        reason="no_index",
        decided_at=AT,
    )
    fused = FusedAlert(
        id=raw.id,
        tenant_id=raw.tenant_id,
        alert=raw,
        incident_id=incident_id,
        fusion_decision=basis.decision,
        correlation_basis=basis,
    )
    async with conn.transaction():
        await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(raw.tenant_id))
        tenant, sid = raw.tenant_id, projection.snapshot_id(raw.id)
        fields, _, _, _ = projection.project(fused, raw, sid)
        await insert(conn, "alerts", {"tenant_id": tenant, "id": raw.id, **fields,
            "source_namespace": projection.STORE_NAMESPACE, "source_identity_key": raw.fingerprint()})
        snapshot = make_snapshot(fused)
        retention = projection.retained(snapshot)
        await insert(conn, "artifacts", {"tenant_id": tenant, "alert_id": raw.id, "id": sid,
            "kind": "source_snapshot", "schema_version": "fusion.first-result.v1", "content_json": snapshot,
            "mime_type": "application/json", "sha256": retention["retained_sha256"],
            "size_bytes": retention["retained_size_bytes"], "captured_at": AT, "material_state": "complete",
            "source_refs": [], "retention": retention})
        for n, value in enumerate([raw, revision] if revision else [raw], 1):
            _, material, _, _ = projection.project(fused, value, sid)
            mid = projection.material_id(value)
            await insert(conn, "alert_materials", {"tenant_id": tenant, "alert_id": raw.id, "id": mid,
                "revision": n, "received_at": AT, "source_version": projection.VERSION, **material})
            await conn.execute("UPDATE socai2.alerts SET latest_material_id=$3 WHERE tenant_id=$1 AND id=$2",
                               tenant, raw.id, mid)
        await insert(conn, "incidents", {"id": incident_id, "tenant_id": tenant, "title": raw.title,
            "source_namespace": projection.STORE_NAMESPACE, "source_incident_id": str(incident_id)})
        await insert(conn, "incident_alerts", {"id": uuid4(), "tenant_id": tenant, "incident_id": incident_id,
            "alert_id": raw.id, "linked_at": AT, "membership_source": "fusion", "source_operation_id": sid,
            "correlation_basis": projection.correlation(fused, sid), "basis_version": basis.policy_version})
        await register_initial(conn, tenant, raw.id, AT, analysis)
        await register_initial(conn, tenant, incident_id, AT, analysis, subject_type="incident")


async def _state(conn, tenant):
    tables = ("alerts", "alert_materials", "artifacts", "incident_alerts", "incidents", "analysis_tasks")
    state = {}
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(tenant))
        for table in tables:
            state[table] = await conn.fetch(
                f"SELECT to_jsonb(t)::text FROM socai2.{table} t WHERE tenant_id=$1 ORDER BY id", tenant
            )
    assert all(state.values())
    return state


@pytest.mark.asyncio
async def test_isolated_postgres():
    # Opt in only with an explicit disposable database profile: postgres
    # points to the connection JSON; reader and analysis are test settings.
    path = os.environ.get("SOCAI2_PREVIEW_TEST_PROFILE")
    if not path:
        pytest.skip("explicit isolated PostgreSQL profile required")

    profile = json.loads(Path(path).read_bytes())
    db = json.loads((Path(path).parent / profile["postgres"]).read_bytes())
    conn = await asyncpg.connect(
        **{key: db[key] for key in ("host", "port", "password", "database")}, user=db["username"]
    )
    t, other, target = uuid4(), uuid4(), uuid4()
    first = alert(t, process("d", "p"), at=AT - timedelta(seconds=5))
    revision = first.model_copy(update={"title": str(uuid4()), "event_time": AT - timedelta(seconds=20)})
    incoming = alert(t, process("d", "p"))
    foreign = alert(other, process("d", "p"))
    try:
        for tenant in (t, other):
            await conn.execute(
                """INSERT INTO public.tenants
                   (id,name,slug,plan,is_active,settings,limits,created_at,updated_at)
                   VALUES ($1,$2,$2,$2,true,'{}','{}',now(),now())""",
                tenant,
                str(tenant),
            )
        await _seed(conn, profile["analysis"], first, target, revision=revision)
        await _seed(conn, profile["analysis"], foreign, uuid4())
        legacy = alert(t, {}).model_copy(update={"identity_version": "legacy-v1", "source_alert_id": None})
        await _seed(conn, profile["analysis"], legacy, uuid4())
        before = await _state(conn, t)
        await conn.fetchval("SELECT set_config('role',$1,false)", profile["reader"])
        assert not await conn.fetchval("SELECT has_table_privilege('socai2.alerts','INSERT,UPDATE,DELETE')")
        p = policy(incoming, *PROCESS)

        async def preview(raw, **options):
            s = await capture_snapshot(conn, raw, received_at=AT, **options)
            return decide_membership(s, p)

        s = await capture_snapshot(conn, incoming, received_at=AT)
        assert len(s.candidates) == 2
        result = decide_membership(s, p)
        assert result["action"] == "join" and result["target_incident_id"] == str(target)
        matched = next(row for row in result["candidates"] if row["eligible"])
        assert matched["members"][0]["gap_seconds"] == 20
        assert matched["members"][0]["current_material"]["revision"] == 2
        assert matched["members"][0]["membership"]["basis_version"] == "primary-entity-v2"
        assert "unstable_member_identity" in next(row["reasons"] for row in result["candidates"] if not row["eligible"])
        incoming.raw_event.clear()
        assert result == decide_membership(s, p)
        assert decide_membership(s, policy(incoming, *PROCESS, window_seconds=10))["action"] == "new_incident"
        fresh = alert(t, process("d", "p"))
        assert not (await preview(fresh, candidate_limit=1))["complete"]
        assert (await preview(fresh, blocked_incident_ids=[target]))["action"] == "new_incident"
        replay = await preview(
            first.model_copy(
                update={
                    "id": uuid4(),
                    "created_at": AT,
                    "field_metadata": {"retry_count": 1},
                }
            )
        )
        assert replay["action"] == "replay" and not replay["candidates"]
        old = replay["original"]
        assert old["first_material"]["revision"] == 1 and old["current_material"]["revision"] == 2
        assert old["first_decision"]["incident_id"] == str(target) == old["current_incident_id"]
        assert old["first_decision"]["correlation_basis"]["window_seconds"] == 90
        assert (await preview(revision))["action"] == "conflict"
        assert (await preview(legacy))["action"] == "unverifiable"
        assert (await preview(first.model_copy(update={"source": "lyc-other"})))["original"] is None
        for nested in (True, False):

            async def verify_scope(local):
                await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,$2)", str(t), local)
                with pytest.raises(ValueError, match="tenant_scope_mismatch"):
                    await preview(foreign)
                assert await conn.fetchval("SELECT current_setting('app.current_tenant_id')") == str(t)
                assert (await preview(fresh))["action"] == "join"

            if nested:
                async with conn.transaction(isolation="repeatable_read", readonly=True):
                    await verify_scope(True)
            else:
                await verify_scope(False)
        await conn.execute("RESET ROLE")
        assert before == await _state(conn, t)
    finally:
        await conn.close()


def platform_rules(tenant):
    from .test_platform_detection import detection

    connector = str(uuid4())
    first = detection(1)

    def make(same_trigger):
        payload = detection(1)
        payload.update(tenant_id=str(tenant), connector_id=connector, source="lyc-platform", connector_type="lyc-platform")
        if same_trigger:
            for key in ("event_time", "source_event_ids"):
                payload[key] = first[key]
            for key in ("trigger_event_id", "detection_sources", "window_start_at", "window_end_at"):
                payload["raw_event"][key] = first["raw_event"][key]
        raw = RawAlert.model_validate_json(json.dumps(payload))
        raw.id = raw.deterministic_id()
        return raw

    return make(True), make(True), make(False)


def platform_policy(raw):
    contract = policy(raw).sources[0].model_dump()
    contract["trusted_fields"] = ["event_time", "raw_event.trigger_event_id"]
    contract["extractor"] = "platform_detection"
    return policy(raw, sources=[contract])


def test_source_rule_selection_and_extractor_validation():
    first, _, _ = platform_rules(uuid4())
    contract = platform_policy(first).sources[0].model_dump()
    with pytest.raises(ValidationError, match="trigger_requires_platform_detection_contract"):
        policy(first, sources=[dict(contract, extractor="ocsf")])
    ocsf = policy(first, "device.uid", "process.uid").sources[0].model_dump()
    selected = policy(first, sources=[dict(ocsf, enabled_rules=["process"])])
    assert list(selected.sources[0].rules) == ["process"]
    with pytest.raises(ValidationError, match="membership_rule_requires_trusted_fields"):
        policy(first, sources=[dict(ocsf, enabled_rules=["group"])])


def test_platform_trigger_requires_verified_envelope_contract_and_clock():
    first, second, other = platform_rules(uuid4())
    site = platform_policy(first)
    assert first.rule_id != second.rule_id
    pair = snapshot(second, candidate(first), received=second.event_time)
    report = decide_membership(pair, site)
    assert report["action"] == "join"
    assert report["parameters"]["rules"] == {"platform_trigger": ["trigger_event_id"]}
    member = report["candidates"][0]["members"][0]
    assert member["matches"] == ["platform_trigger"]
    check = member["checks"]["platform_trigger"]
    assert check["incoming_paths"] == check["member_paths"] == ["raw_event.trigger_event_id"]
    assert decide_membership(pair, policy(first))["action"] == "new_incident"
    assert decide_membership(pair, policy(first, sources=[]))["action"] == "new_incident"
    late = replace(pair, received_at=second.event_time + timedelta(seconds=31))
    assert decide_membership(late, site)["action"] == "new_incident"
    vendor = second.model_copy(update={"field_metadata": {}})
    for incoming, members in [(other, [first]), (second, [first, other]), (vendor, [first])]:
        state = snapshot(incoming, candidate(*members), received=incoming.event_time)
        assert decide_membership(state, site)["action"] == "new_incident"
