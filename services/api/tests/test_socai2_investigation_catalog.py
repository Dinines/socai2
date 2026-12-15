"""Read one frozen investigation using generated C1 materials only."""

from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from app.socai2.baseline_context import PROJECTION, Context
from app.socai2.baseline_store import StoreError, digest
from app.socai2.case_service import CaseService
from app.socai2.investigation_catalog import build_catalog
from socai2_test_incident_scope import attach
from test_socai2_case_material_mirrors import context, material
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- expose the shared pytest fixture
)


@pytest.fixture
def frozen(profile):
    first, second = [
        context(profile, *material()).model_dump(mode="json") for _ in range(2)
    ]
    first["alerts"].update(second["alerts"])
    first["citation_roles"].update(second["citation_roles"])
    own, unread = first["alerts"]
    first["scope"]["alert_ids"] = [own, unread]
    for item in first["alerts"].values():
        item["material"].update(revision=2, has_raw=True)
    first["questions"] = [
        {
            "id": key,
            "text": uuid4().hex,
            "scope": {**first["scope"], "alert_ids": ids},
            "evidence_requirements": [uuid4().hex],
            "state": "open",
            "answer": None,
            "evidence_refs": [],
            "limitations": [],
        }
        for key, ids in [(uuid4().hex, [own]), ("coverage", [own, unread])]
    ]
    iid, outside = str(uuid4()), str(uuid4())
    incident = {
        "incident": {"id": iid},
        "linked_from_case": True,
        "member_ids": [own, unread, outside],
        "case_member_ids": [own, unread],
        "member_links": [],
        "limitations": [],
        "diagnosis": {
            "incident_id": iid,
            "source_run_id": str(uuid4()),
            "input_artifact_id": str(uuid4()),
            "diagnosis": {
                "conclusion": uuid4().hex,
                "findings": [
                    {"scope": {"alert_ids": ids}} for ids in ([own, outside], [outside])
                ],
            },
        },
    }
    attach(incident, first["alerts"], covered=[own, outside])
    first["incidents"][iid] = incident
    for field in ("conclusion", "findings.0", "findings.1"):
        first["citation_roles"][f"$.incidents.{iid}.diagnosis.diagnosis.{field}"] = (
            "prior_analysis"
        )
    return Context.model_validate(first)


def test_catalog_preserves_frozen_questions_and_exact_material_versions(frozen):
    original = frozen.model_dump(mode="json")
    run, artifact = uuid4(), uuid4()
    catalog = build_catalog(run, artifact, frozen)
    assert catalog == build_catalog(run, artifact, frozen)
    assert frozen.model_dump(mode="json") == original
    assert (catalog.case_id, catalog.run_id, catalog.context_artifact_id) == (
        frozen.case_id,
        run,
        artifact,
    )
    assert (catalog.captured_at, catalog.scope) == (frozen.captured_at, frozen.scope)
    assert [q.role for q in catalog.questions] == ["business", "program_coverage"]
    for index, (q, source) in enumerate(
        zip(catalog.questions, frozen.questions, strict=True)
    ):
        assert (q.question_id, q.text, q.scope) == (
            source.id,
            source.text,
            source.scope,
        )
        assert q.evidence_requirements == source.evidence_requirements
        assert q.source_path == f"$.questions[{index}]"
    assert [a.alert_id for a in catalog.alerts] == sorted(frozen.scope.alert_ids)
    for alert in catalog.alerts:
        item = frozen.alerts[str(alert.alert_id)]
        assert alert.available and alert.has_raw and alert.material_state == "complete"
        assert alert.material_id == UUID(item.material["id"])
        assert alert.revision == item.material["revision"]
        assert alert.source_path == f"$.alerts.{alert.alert_id}.material"


def test_incident_units_keep_partial_analysis_and_original_scope(frozen):
    (incident,) = build_catalog(uuid4(), uuid4(), frozen).incidents
    source = frozen.incidents[str(incident.incident_id)]
    own, unread, outside = source.member_ids
    assert incident.linked_from_case and incident.member_ids == source.member_ids
    assert set(incident.case_member_ids) == {own, unread}
    assert incident.source_run_id == UUID(source.diagnosis["source_run_id"])
    assert "incident_unit_outside_case" in incident.limitations
    assert len(incident.units) == 2
    assert all(
        u.role == "prior_analysis" and u.alert_ids == [own] for u in incident.units
    )
    units = {u.kind: u for u in incident.units}
    assert set(units["incident"].original_alert_ids) == {own, unread, outside}
    assert set(units["incident"].analyzed_alert_ids) == {own, outside}
    assert set(units["finding"].original_alert_ids) == {own, outside}
    assert units["finding"].analyzed_alert_ids is None


def test_unverified_paths_cannot_supply_material_or_diagnosis(frozen):
    aid = next(iter(frozen.alerts))
    iid = next(iter(frozen.incidents))
    del frozen.citation_roles[f"$.alerts.{aid}.material"]
    del frozen.citation_roles[f"$.incidents.{iid}.diagnosis.diagnosis.conclusion"]
    catalog = build_catalog(uuid4(), uuid4(), frozen)
    alert = next(a for a in catalog.alerts if str(a.alert_id) == aid)
    assert (
        not alert.available and "source_material_role_unavailable" in alert.limitations
    )
    (incident,) = catalog.incidents
    assert "incident_unit_role_unavailable" in incident.limitations
    assert [u.source_path for u in incident.units] == [
        f"$.incidents.{iid}.diagnosis.diagnosis.findings.0"
    ]


def test_missing_material_preserves_case_scope_across_two_incidents(frozen):
    raw = frozen.model_dump(mode="json")
    aid = next(iter(raw["alerts"]))
    second, outside = str(uuid4()), str(uuid4())
    raw["incidents"][second] = {
        "incident": {"id": second},
        "linked_from_case": True,
        "member_ids": [aid, outside],
        "case_member_ids": [aid],
        "member_links": [],
        "diagnosis": None,
        "diagnosis_usable": False,
        "limitations": ["incident_terminal_material_invalid"],
    }
    reason = "source_material_not_available"
    raw["alerts"][aid].update(material=None, limitations=[reason])
    del raw["citation_roles"][f"$.alerts.{aid}.material"]
    raw["omissions"].append({"section": "alerts", "source_id": aid, "reason": reason})
    snapshot = Context.model_validate(raw)
    catalog = build_catalog(uuid4(), uuid4(), snapshot)
    assert catalog.omissions == snapshot.omissions
    by_id = {str(i.incident_id): i for i in catalog.incidents}
    assert by_id.keys() == raw["incidents"].keys()
    assert by_id[second].case_member_ids == [UUID(aid)]
    assert not by_id[second].units
    assert by_id[second].limitations == raw["incidents"][second]["limitations"]
    assert sorted(str(a.alert_id) for a in catalog.alerts) == sorted(raw["alerts"])
    assert UUID(outside) not in catalog.scope.alert_ids
    alert = next(a for a in catalog.alerts if str(a.alert_id) == aid)
    assert not alert.available and alert.limitations == [reason]
    assert (
        alert.source_path
        is alert.material_id
        is alert.has_raw
        is alert.revision
        is None
    )


@pytest.mark.parametrize("fault", ["revision", "material_state", "has_raw", "id"])
def test_material_requires_complete_frozen_version(frozen, fault):
    aid, item = next(iter(frozen.alerts.items()))
    item.material[fault] = {
        "revision": 0,
        "material_state": "partial",
        "has_raw": False,
        "id": str(uuid4()),
    }[fault]
    alerts = build_catalog(uuid4(), uuid4(), frozen).alerts
    assert [str(a.alert_id) for a in alerts if not a.available and a.limitations] == [
        aid
    ]


def test_ambiguous_question_fails_closed(frozen):
    frozen.questions.append(frozen.questions[0])
    with pytest.raises(StoreError, match="case_question_ambiguous"):
        build_catalog(uuid4(), uuid4(), frozen)


@pytest.mark.parametrize("fault", ["scope", "intersection"])
def test_inconsistent_membership_is_invalid(frozen, fault):
    if fault == "scope":
        frozen.scope.alert_ids.pop()
    else:
        incident = next(iter(frozen.incidents.values()))
        incident.case_member_ids.append(incident.member_ids[-1])
    with pytest.raises(StoreError, match="frozen_c1_context_invalid"):
        build_catalog(uuid4(), uuid4(), frozen)


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        (None, None),
        ("missing_run", "baseline_not_found"),
        ("not_frozen", "frozen_c1_context_not_available"),
        ("wrong_case", "frozen_c1_context_invalid"),
        ("checksum", "frozen_c1_context_invalid"),
        ("duplicate", "frozen_c1_context_invalid"),
    ],
)
async def test_readonly_service_resolves_only_requested_snapshot(frozen, fault, code):
    tenant, run, artifact = uuid4(), uuid4(), uuid4()
    manifest = {
        "projection_version": PROJECTION,
        "source_materials": [{"type": "artifact", "id": str(artifact)}],
    }
    body = frozen.model_dump(mode="json")
    if fault == "wrong_case":
        body["case_id"] = str(uuid4())
    row = {
        "id": artifact,
        "material_state": "complete",
        "blob_ref": None,
        "content_json": body,
        "sha256": digest(body) if fault != "checksum" else digest({}),
    }

    def single(value):
        reply = MagicMock()
        reply.mappings.return_value.one_or_none.return_value = value
        return reply

    sessions = MagicMock()
    db = sessions.return_value.__aenter__.return_value
    db.begin = MagicMock()
    rows = MagicMock()
    rows.mappings.return_value.all.return_value = [row] * (
        2 if fault == "duplicate" else 1
    )
    db.execute.side_effect = [
        None,
        None,
        single({"id": frozen.case_id}),
        single(None if fault == "missing_run" else {"input_artifact_id": uuid4()}),
        single(
            None
            if fault == "not_frozen"
            else {"content_json": manifest, "sha256": digest(manifest)}
        ),
        rows,
    ]
    read = CaseService(sessions).read_investigation_catalog(tenant, frozen.case_id, run)
    if code:
        with pytest.raises(StoreError, match=code):
            await read
    else:
        assert await read == build_catalog(run, artifact, frozen)
    setup, scope, case_query, run_query, *rest = db.execute.await_args_list
    assert "READ ONLY" in str(setup.args[0])
    assert scope.args[1] == {"tenant": str(tenant)}
    assert all(call.args[0].is_select for call in (case_query, run_query, *rest))
    assert {tenant, frozen.case_id, run} <= set(
        run_query.args[0].compile().params.values()
    )
    assert len(rest) == {"missing_run": 0, "not_frozen": 1}.get(fault, 2)
