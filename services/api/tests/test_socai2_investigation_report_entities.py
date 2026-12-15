"""Entity attributes retain individual citations, not a combined object verdict."""

from ipaddress import IPv6Address
from uuid import uuid4

from app.socai2.investigation_report_entities import report_entities
from app.socai2.investigation_report_evidence import report_evidence
from test_socai2_investigation_memory import answer
from test_socai2_investigation_recheck import linked as linked  # noqa: PLC0414
from test_socai2_investigation_report_evidence import reader as reader  # noqa: PLC0414
from test_socai2_investigation_report_evidence import (
    two_runs as two_runs,  # noqa: PLC0414
)
from test_socai2_investigation_stage_report import (
    draft,
)
from test_socai2_investigation_stage_report import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_stage_report import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_stage_report import (
    run as run,  # noqa: PLC0414
)


async def test_same_pid_different_materials_and_independent_uses_per_attribute(
    run, reader
):
    for i in range(3):
        await run.submit(run.question(i))
    whole, selected, open_question = run.state.questions
    await run.submit(answer(whole, support=[run.field(), run.field(row=1)]))
    await run.submit(
        answer(
            selected,
            verdict="unresolved",
            support=[run.field("/ocsf_json/process/name")],
            counter=[run.field()],
            gaps=[uuid4().hex],
            next_step=uuid4().hex,
        )
    )
    saved = draft(run)
    result = await report_entities(reader, saved)
    assert (result.case_id, result.report_id, result.sequence) == (
        saved.case_id,
        saved.report_id,
        saved.sequence,
    )
    assert result.unanswered == [open_question.question_id] and not result.unavailable
    for source, q in zip(result.questions, saved.questions[:2], strict=True):
        assert source.question_id == q.question_id and source.version == q.version
        assert (
            source.answer_sequence == q.answer.sequence
            and source.verdict == q.answer.verdict
        )
        assert source.scope == q.origin.scope and source.run_id == q.origin.run_id
        assert source.context_artifact_id == q.origin.context_artifact_id
        assert source.source_question_id == q.origin.question_key
        assert source.source_question_path == q.origin.source_path

    first, second = result.entities
    for item, row in zip(result.entities, run.rows, strict=True):
        assert item.kind == "process" and item.object_path == "/ocsf_json/process"
        assert (item.alert_id, item.material_id, item.revision) == (
            row["alert_id"],
            row["id"],
            row["revision"],
        )
    attrs = {a.name: a for a in first.attributes}
    (other,) = second.attributes
    assert set(attrs) == {"pid", "name"} and other.name == "pid"
    assert all(type(a.value) is int and a.value == 0 for a in (attrs["pid"], other))
    assert [u.direction for u in attrs["pid"].uses] == ["support", "counter"]
    assert [u.question_id for u in attrs["name"].uses] == [selected.question_id]
    assert [u.question_id for u in other.uses] == [whole.question_id]
    evidence = report_evidence(saved)
    for attr in [*first.attributes, other]:
        (citation,) = (c for c in evidence.observations if c.field == attr.field)
        assert attr.uses == citation.uses
    reader.read_context_record.assert_awaited_once()
    assert reader.read_material.await_count == 2


async def test_entity_roles_follow_the_cited_object_and_original_material_root(
    run, reader
):
    for i in (0, 1):
        await run.submit(run.question(i))
    whole, selected = run.state.questions
    row = run.rows[0]
    expected = {
        "/ocsf_json/device": ("device", ["hostname", "ip"]),
        "/ocsf_json/process": ("process", ["pid"]),
        "/ocsf_json/process/parent_process": ("process", ["pid"]),
        "/ocsf_json/process/file": ("file", ["path"]),
        "/raw_json/ocsf_event/file": ("file", ["path", "name"]),
        "/raw_json/ocsf_event/src_endpoint": ("endpoint", ["ip"]),
        "/raw_json/ocsf_event/dst_endpoint": ("endpoint", ["ip"]),
        "/raw_json/raw_event/user": ("user", ["name"]),
        "/raw_json/raw_event/actor/user": ("user", ["name"]),
        "/raw_json/raw_event/actor/process": ("process", ["pid"]),
    }
    # Equal identifiers on opposite sides still refer to separate source paths.
    identifiers = {"pid": 0, "ip": str(IPv6Address(uuid4().int))}
    fields = []
    for path, (_, names) in expected.items():
        node = row
        for token in path.split("/")[1:]:
            node = node.setdefault(token, {})
        for name in names:
            node[name] = identifiers.setdefault(name, uuid4().hex)
            fields.append(run.field(f"{path}/{name}"))

    # None of the second question's citations is an entity identifier.
    row["ocsf_json"]["time"] = 0
    row["ocsf_json"]["process"]["cmd_line"] = uuid4().hex
    row["raw_json"]["ocsf_event"]["src_endpoint"]["port"] = 0
    row["raw_json"]["device"] = {"name": uuid4().hex}
    await run.submit(
        answer(
            selected,
            support=[
                run.field(p)
                for p in (
                    "/ocsf_json/time",
                    "/ocsf_json/process/cmd_line",
                    "/raw_json/ocsf_event/src_endpoint/port",
                    "/raw_json/device/name",
                )
            ],
        )
    )
    empty = await report_entities(run, draft(run))
    assert not empty.questions and not empty.entities and not empty.unavailable

    await run.submit(answer(whole, support=fields))
    result = await report_entities(reader, draft(run))
    assert [q.question_id for q in result.questions] == [whole.question_id]
    assert [item.object_path for item in result.entities] == list(expected)
    for item in result.entities:
        kind, names = expected[item.object_path]
        assert item.kind == kind and {a.name for a in item.attributes} == set(names)
        for attr in item.attributes:
            assert attr.field.path == f"{item.object_path}/{attr.name}"
            assert attr.field.role == "observation"
            assert attr.value == identifiers[attr.name]
    reader.read_material.assert_awaited_once()


async def test_each_question_keeps_its_source_and_conflicting_values_stay_unavailable(
    linked, two_runs
):
    shared = linked.original.field()
    index = report_evidence(two_runs)
    source = next(
        e
        for e in index.observations
        if e.field.material_id == shared.material_id and e.field.path == shared.path
    )
    result = await report_entities(linked, two_runs)
    assert [q.run_id for q in result.questions] == [
        linked.target.run_id,
        linked.original.run_id,
    ]
    assert [q.scope.kind for q in result.questions] == ["whole_case", "selected_alerts"]
    attrs = [a for entity in result.entities for a in entity.attributes]
    item = next(a for a in attrs if a.field == source.field)
    assert item.uses == source.uses and [u.direction for u in item.uses] == [
        "support",
        "counter",
    ]
    assert all(a.field.material_id != linked.checks[2].field.material_id for a in attrs)
    linked.original.rows[0]["ocsf_json"]["process"]["pid"] += 1
    changed = await report_entities(linked, two_runs)
    (missing,) = changed.unavailable
    assert missing.field == source.field and missing.uses == source.uses
    assert (
        missing.reason == "report_evidence_source_mismatch"
        and "value" not in missing.model_dump()
    )
    assert changed.questions == result.questions
    remaining = [a for entity in changed.entities for a in entity.attributes]
    assert remaining and remaining == [a for a in attrs if a.field != source.field]


async def test_missing_leaf_does_not_discard_sibling_or_fetch_it_twice(run, reader):
    await run.submit(run.question())
    pid, name = run.field(), run.field("/ocsf_json/process/name")
    await run.submit(answer(run.state.questions[0], support=[pid, name]))
    saved = draft(run)
    del run.rows[0]["ocsf_json"]["process"]["pid"]
    result = await report_entities(reader, saved)
    (entity,) = result.entities
    (attr,) = entity.attributes
    (missing,) = result.unavailable
    assert attr.field.path == name.path and missing.field.path == pid.path
    assert attr.value == run.rows[0]["ocsf_json"]["process"]["name"]
    assert attr.uses == missing.uses
    assert reader.read_material.await_count == 1
