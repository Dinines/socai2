from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.socai2.baseline_semantics import material_projection
from app.socai2.case_attack_chain import reconstruct


def auth(t):
    return {
        "class_uid": 3002,
        "time": t,
        "src_endpoint": {"ip": "192.0.2.5"},
        "metadata": {"uid": str(t)},
        "activity": {"action": "登录", "outcome": "成功"},
        "actor": {
            "user": {"name": "operator", "uid": "42", "domain": "corp"},
            "session": {"uid": "a", "created_time": 1000, "expiration_time": 5000},
        },
    }


def build(*records, namespaces=("lyc_a", "lyc_a"), conflict=None):
    ctx = SimpleNamespace(alerts={})
    materials, members = {}, {}
    for i, raw in enumerate(records):
        aid, mid = str(uuid4()), str(uuid4())
        ctx.alerts[aid] = SimpleNamespace(
            alert={
                "source_namespace": namespaces[i],
                "title": "登录告警",
                "event_time": None,
            },
            material={"id": mid, "revision": 1},
        )
        materials[mid] = {
            "id": mid,
            "alert_id": aid,
            "material_state": "complete",
            "ocsf_json": raw,
        }
        members[aid] = material_projection(materials[mid])
        if conflict and i == 1:
            for f in members[aid]["fields"]:
                if f["name"] == conflict:
                    f["conflict"] = True
    basis = {"id": uuid4(), "content_json": {"type": "materials", "members": members}}
    return reconstruct(ctx, uuid4(), [basis], materials)


def test_session_is_not_propagation_and_duplicates_retain_provenance():
    p = build(auth(2000), auth(3000))
    assert len(p.activities) == 2
    (edge,) = p.relations
    assert edge.kind == "same_session" and not edge.directed
    assert edge.review == "pending" and len(edge.evidence) == 2
    assert all(r.material_paths and r.fields for r in edge.evidence)
    duplicate = build(auth(2000), auth(2000))
    assert len(duplicate.activities) == 1 and len(duplicate.activities[0].evidence) == 2
    assert not duplicate.relations


@pytest.mark.parametrize("absent", ["uid", "expiration_time", "created_time"])
def test_only_shared_user_ip_and_time(absent):
    second = auth(3000)
    del second["actor"]["session"][absent]
    p = build(auth(2000), second)
    assert len(p.activities) == 2 and not p.relations


def test_signal_conflict_time_scope_and_process():
    assert not build(auth(2000), auth(5000)).relations
    assert not build(auth(2000), auth(2001), namespaces=("lyc_a", "lyc_b")).relations
    p = build(auth(2000), auth(3000), conflict="outcome")
    assert (
        not p.relations
        and p.activities[1].outcome is None
        and "conflicting_fields" in p.gaps
    )
    p = build({"class_uid": 3002, "actor": {"user": {"name": "operator"}}}, {})
    assert all(a.kind == "signal" and not a.at and not a.outcome for a in p.activities)
    one, two = auth(2000), auth(3000)
    for raw, uid in ((one, "p1"), (two, "p2")):
        del raw["actor"]
        raw.update(
            class_uid=1007,
            device={"uid": "d"},
            activity={"action": "启动"},
            process={"uid": uid, "name": "service"},
        )
    two["process"]["parent_process"] = {"uid": "p1"}
    (link,) = build(one, two).relations
    assert link.directed and link.kind == "parent_process"
    two["device"]["uid"] = "other"
    assert not build(one, two).relations


def test_query_observation_never_inherits_membership_or_label_role():
    fid = uuid4()
    query = {
        "type": "query_projection",
        "state": "completed",
        "receipt_id": uuid4(),
        "alert_ids": [str(uuid4())],
        "rows": [
            {
                "receipt_row": 0,
                "semantics": {
                    "fields": [
                        {"name": "action", "value": "认证"},
                        {"name": "user_name", "value": "a"},
                    ]
                },
            }
        ],
    }

    def project():
        return reconstruct(
            SimpleNamespace(alerts={}),
            uuid4(),
            [{"id": fid, "content_json": query}],
            {},
        )

    from app.socai2.case_attack_attck import attach_mappings

    result = project()
    attach_mappings(
        result, SimpleNamespace(alerts={query["alert_ids"][0]: object()}), {}
    )
    (item,) = result.activities
    assert not item.mappings
    assert item.evidence[0].alert_id is None and item.evidence[0].row == 0
    query["source_role"] = "source_label"
    assert not project().activities


def test_link_review_only_covers_the_named_relation_and_requires_both_ends():
    from datetime import datetime, timezone

    from app.socai2.baseline_store import StoreError
    from app.socai2.case_attack_chain import ChainReviewRequest
    from app.socai2.case_attack_review import revise

    process = build(auth(2000), auth(3000))
    (edge,) = process.relations
    now = datetime.now(timezone.utc)
    request = ChainReviewRequest(
        operation_key=uuid4(),
        assessment_id=uuid4(),
        run_id=uuid4(),
        version_id=uuid4(),
        item_id=edge.id,
        evidence=[0],
        decision="confirm",
        reason="同会话",
    )
    with pytest.raises(StoreError):
        revise(process, request, "analyst", now)
    request.evidence = [0, 1]
    revise(process, request, "analyst", now)
    assert edge.review == "confirmed" and not edge.directed
    assert all(a.review == "pending" for a in process.activities)
    revise(
        process,
        request.model_copy(update={"decision": "correct", "annotation": "核对同会话"}),
        "analyst",
        now,
    )
    assert edge.annotation == "核对同会话"
    exclude = request.model_copy(
        update={
            "item_id": process.activities[0].id,
            "decision": "exclude",
            "evidence": [0],
        }
    )
    revise(process, exclude, "analyst", now)
    assert edge.review == "needs_evidence" and edge.annotation is None
    with pytest.raises(StoreError):
        revise(process, request, "analyst", now)


def test_priority_has_a_closed_menu_and_cannot_add_links():
    from app.socai2.case_attack_focus import choices, decode

    p = build(auth(1100), auth(2100))
    assert choices(SimpleNamespace(process=p)) is None
    del p
    chain = SimpleNamespace(
        process=build(auth(1100), auth(2100), auth(3100), namespaces=("lyc_a",) * 3),
        version_id=uuid4(),
    )
    messages, _schema, mapping = choices(chain)
    assert not any(
        key in str(messages)
        for key in ("192.0.2.5", "operator", "lyc_a", "session_id", "artifact_id")
    )

    def receive(content):
        return decode(chain, mapping, {"content": content, "execution": "returned"})

    assert receive('{"selection":"skip"}') is None
    assert (
        receive('{"selection":"R1_authorization"}').relation_id
        == chain.process.relations[0].id
    )
    with pytest.raises(ValueError):
        receive('{"selection":"R4_authorization"}')
    with pytest.raises(ValueError):
        receive('{"selection":"R1_authorization","direction":"unknown"}')
    with pytest.raises(ValueError):
        receive('{"selection":"skip","selection":"R1_authorization"}')


def test_device_is_not_the_destination_and_correction_cannot_reactivate_excluded_end():
    from datetime import datetime, timezone

    from app.socai2.baseline_store import StoreError
    from app.socai2.case_attack_chain import ChainReviewRequest
    from app.socai2.case_attack_review import revise

    p = build({**auth(1100), "device": {"hostname": "collector"}}, auth(2100))
    assert p.activities[0].target is None and p.activities[0].device == "collector"
    p.activities[0].review = "excluded"
    request = ChainReviewRequest(
        operation_key=uuid4(),
        assessment_id=uuid4(),
        run_id=uuid4(),
        version_id=uuid4(),
        item_id=p.relations[0].id,
        decision="correct",
        reason="排除",
        annotation="修正说明",
        evidence=[0, 1],
    )
    with pytest.raises(StoreError):
        revise(p, request, "analyst", datetime.now(timezone.utc))


def test_failed_old_graph_is_never_the_current_missing_graph():
    from app.socai2.baseline_graph_projection import CAPACITY_FAILURE
    from app.socai2.baseline_store import digest
    from app.socai2.case_attack_store import selected_draft

    fid, gid = uuid4(), uuid4()
    sources = [
        {"id": fid, "content_json": {"type": "materials"}},
        {
            "id": gid,
            "content_json": {
                "type": "graph_snapshot",
                "state": "failed",
                "graph_artifact_id": None,
                "input_artifact_ids": [str(fid)],
                "delivery_state": "none",
                "reason": CAPACITY_FAILURE,
                "captured_at": "2026-12-15T00:00:00Z",
                "evidence_set_key": "old",
            },
        },
    ]
    payload = {"evidence_key": "old", "graph_snapshot_id": str(gid), "graph_id": None}
    draft = {
        "content_json": payload,
        "sha256": digest(payload),
        "material_state": "complete",
        "blob_ref": None,
    }
    assert selected_draft(sources, [draft], None) == ("failed", draft)
    sources.append({"id": uuid4(), "content_json": {"type": "query_projection"}})
    assert selected_draft(sources, [draft], None) == ("stale", None)


def test_one_activity_preserves_the_label_owners_of_each_original_alert():
    from app.socai2.case_attack_attck import attach_mappings

    process = build(auth(2000), auth(2000))
    (activity,) = process.activities
    members = {}
    codes = ["TA0001", "TA0008"]
    for ref, code in zip(activity.evidence, codes, strict=True):
        mid, aid = str(ref.material_id), str(ref.alert_id)
        members[aid] = SimpleNamespace(
            alert={"id": aid, "latest_material_id": mid},
            triage=None,
            material={
                "material_state": "complete",
                "id": mid,
                "revision": 1,
                "detection": {"tactics": [code]},
            },
        )
    attach_mappings(process, SimpleNamespace(alerts=members), {})
    assert [(a.alert_id, a.tactic_id) for a in activity.mappings] == [
        (r.alert_id, c) for r, c in zip(activity.evidence, codes, strict=True)
    ]
    assert all(m.technique_id is None for m in activity.mappings)
    assert not process.relations and activity.stage is None


def test_human_roles_cannot_be_guessed_from_session_or_restored_by_confirmation():
    from datetime import datetime, timezone

    from app.socai2.baseline_store import StoreError
    from app.socai2.case_attack_chain import ChainReviewRequest
    from app.socai2.case_attack_review import revise

    process = build(auth(1100), auth(2200))
    first = process.activities[0]
    relation = process.relations[0]
    now = datetime.now(timezone.utc)
    mark = ChainReviewRequest(
        operation_key=uuid4(),
        assessment_id=uuid4(),
        run_id=uuid4(),
        version_id=uuid4(),
        item_id=first.id,
        decision="correct",
        reason="核对原件",
        annotation="待确认远程访问授权",
        stage="access",
        marks=["possible_entry"],
        evidence=[0],
    )
    with pytest.raises(StoreError):
        revise(
            process,
            mark.model_copy(update={"item_id": relation.id, "evidence": [0, 1]}),
            "analyst",
            now,
        )
    for state in ("excluded", "needs_evidence"):
        first.review = state
        with pytest.raises(StoreError):
            revise(process, mark, "analyst", now)
    first.review = "pending"
    first.conflicts = ["outcome"]
    with pytest.raises(StoreError):
        revise(process, mark, "analyst", now)
    first.conflicts = []
    revise(process, mark, "analyst", now)
    assert first.marks == ["possible_entry"] and relation.review == "needs_evidence"
    assert not process.activities[1].marks and not relation.directed
    clear = mark.model_copy(update={"marks": [], "stage": None})
    revise(process, clear, "analyst", now)
    assert not first.marks and first.stage is None
    revise(process, mark, "analyst", now)
    revise(
        process,
        clear.model_copy(update={"decision": "needs_evidence", "annotation": None}),
        "analyst",
        now,
    )
    revise(
        process,
        clear.model_copy(update={"decision": "confirm", "annotation": None}),
        "analyst",
        now,
    )
    assert not first.marks and first.stage is None and first.annotation is None
    revise(
        process,
        clear.model_copy(update={"decision": "supplement", "annotation": "新线索"}),
        "analyst",
        now,
    )
    assert first.review == "needs_evidence" and first.annotation == "新线索"
    revise(
        process,
        clear.model_copy(update={"decision": "confirm", "annotation": None}),
        "analyst",
        now,
    )
    assert first.review == "confirmed" and first.annotation is None


def test_report_uses_verifiable_endpoints_only_and_cannot_rewrite_history():
    from app.socai2.case_attack_store import report_reference

    def reference(process, revision=1):
        original = uuid4()
        return report_reference(
            SimpleNamespace(
                version_id=original if revision == 1 else uuid4(),
                original_id=original,
                revision=revision,
                run_id=uuid4(),
                result_id=uuid4(),
                evidence_key="basis",
                process=process,
            )
        )

    three = build(auth(2000), auth(3000), auth(4000), namespaces=("lyc_a",) * 3)
    summary = reference(three)
    assert [r["ordinal"] for r in summary["highlights"]] == [1, 3]
    assert summary["relation_counts"] == {"same_session": 2, "parent_process": 0}
    assert "operator" not in str(summary)
    assert summary["undated_or_conflicting"] == 0
    with pytest.raises(ValueError, match="original version"):
        reference(three, 2)
    conflicted = reference(build(auth(2000), auth(3000), conflict="outcome"))
    assert [r["ordinal"] for r in conflicted["highlights"]] == [1]
    assert conflicted["undated_or_conflicting"] == 1
    unspecified = auth(3000)
    del unspecified["class_uid"]
    assert not reference(build(unspecified))["highlights"]
    undated = auth(3000)
    del undated["time"]
    summary = reference(build(undated, {}))
    assert summary["signals"] == summary["undated_or_conflicting"] == 1
    assert not summary["highlights"]


def test_carry_exact_endpoints_only_and_never_adjacent_decisions():
    from datetime import datetime, timezone

    from app.socai2.case_attack_carry import carry
    from app.socai2.case_attack_chain import ChainReviewRequest
    from app.socai2.case_attack_review import revise

    process = build(auth(2000), auth(3000), auth(4000), namespaces=("lyc_a",) * 3)
    fresh = process.model_copy(deep=True)
    old = SimpleNamespace(version_id=uuid4(), process=process)
    for item in (process.activities[0], process.relations[0]):
        request = ChainReviewRequest(
            operation_key=uuid4(),
            assessment_id=uuid4(),
            run_id=uuid4(),
            version_id=old.version_id,
            item_id=item.id,
            decision="confirm",
            reason="逐项核实",
        )
        revise(process, request, "analyst", datetime.now(timezone.utc))

    same = fresh.model_copy(deep=True)
    carry(old, same)
    assert same.activities[0].carried_from == old.version_id
    assert [edge.review for edge in same.relations] == ["confirmed", "pending"]
    for field, value in (("revision", 2), ("material_id", uuid4())):
        changed = fresh.model_copy(deep=True)
        setattr(changed.activities[0].evidence[0], field, value)
        carry(old, changed)
        assert changed.activities[0].review == "pending"
        assert all(edge.review == "pending" for edge in changed.relations)
