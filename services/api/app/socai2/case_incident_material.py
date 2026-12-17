"""Select a saved, locally terminal I delivery and freeze its Case business view.

No parser/model is run here. All mutable pointers and source bodies are read by
C1's one statement; the stored receipt is checked against its saved originals.
"""
import copy
from collections import Counter
from dataclasses import dataclass

from pydantic import ValidationError

from .incident_inputs import BATCH_STAGE, SELECTION_VERSION, frozen_priority_sql
from .stage_inputs import VERSION, incident_source_sql

MATERIAL_VERSION = "socai2.case-incident-material.v1"


def _selected_versions(body):
    # Compare the I selection, including selected members outside this Case.
    # Guard older/malformed snapshots before expanding the stored member array.
    return f"""(SELECT jsonb_agg(jsonb_build_array(
        member->'alert'->'id', member->'alert'->'latest_material_id',
        member->'material'->'id', member->'material'->'revision')
        ORDER BY member->'alert'->>'id')
      FROM jsonb_array_elements(CASE WHEN jsonb_typeof({body}->'members')='array'
        THEN {body}->'members' END) member)"""


def source_sql(*, check_material_versions=False):
    # Only manual reads may use the historical selection limit. The automatic
    # path binds the I executor's current policy and compares the resulting inputs.
    current = incident_source_sql(selection_limit="""COALESCE(CAST(:incident_limit AS bigint),
        CASE WHEN f.content_json->'input_selection'->>'limit' ~ '^[1-9][0-9]{0,17}$'
             THEN CAST(f.content_json->'input_selection'->>'limit' AS bigint) ELSE 0 END)""",
        priority_sql=frozen_priority_sql("f.content_json"))
    # SOURCE_SQL has its own `incidents i`; using i.id there would select every
    # tenant incident. Bind the outer task's subject through a distinct alias.
    current = current.replace(":kind", "'incident_diagnosis'").replace(":id", "case_material_task.subject_id").replace(":version", "'" + VERSION + "'")
    # A material replacement can leave both triage and feedback absent. Verify
    # versions for a synthesis even when an older Case policy is reading it.
    versions = f'{_selected_versions("f.content_json")}={_selected_versions("live.body")}'
    if not check_material_versions:
        versions = f"(ip.name IS DISTINCT FROM '{BATCH_STAGE}' OR {versions})"
    matches = f"""(WITH live(body) AS MATERIALIZED ({current})
        SELECT f.content_json->'change_view'=live.body->'change_view' AND {versions}
        FROM live)"""
    # Select only one immutable answer; never merge units from different Runs.
    return f"""(SELECT jsonb_build_object('task',to_jsonb(case_material_task),'attempt',to_jsonb(a),
      'run',to_jsonb(r),'input',to_jsonb(f),'receipt',to_jsonb(d),
      'diagnosis',to_jsonb(j),
      'stage_step',to_jsonb(ip),'model_step',to_jsonb(im),'response',to_jsonb(reply),
      'has_call',CASE WHEN d.content_json->'execution'->>'kind'='program' THEN
        EXISTS (SELECT 1 FROM socai2.run_steps ms WHERE ms.tenant_id=r.tenant_id AND ms.run_id=r.id AND ms.kind='model')
        OR EXISTS (SELECT 1 FROM socai2.artifacts mr WHERE mr.tenant_id=r.tenant_id AND mr.run_id=r.id AND mr.kind='model_response')
        END,
      'originals',(SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) FROM socai2.artifacts o
        WHERE o.tenant_id=r.tenant_id AND o.incident_id=i.id AND o.run_id=r.id
          AND o.id::text IN (SELECT x->>'artifact_id' FROM jsonb_array_elements(
            CASE WHEN jsonb_typeof(d.content_json->'originals')='array' THEN d.content_json->'originals' END) x)))
      FROM socai2.analysis_attempts a
      JOIN socai2.analysis_tasks case_material_task ON case_material_task.tenant_id=a.tenant_id AND case_material_task.id=a.task_id
        AND case_material_task.subject_type='incident' AND case_material_task.subject_id=i.id AND case_material_task.kind='incident_diagnosis'
      JOIN socai2.runs r ON r.tenant_id=a.tenant_id AND r.id=a.run_id
        AND r.incident_id=i.id AND r.kind='incident_diagnosis'
      JOIN socai2.artifacts f ON f.tenant_id=r.tenant_id AND f.id=r.input_artifact_id
        AND f.id=a.input_artifact_id AND f.run_id=r.id AND f.incident_id=i.id AND f.kind='input_snapshot'
      JOIN socai2.artifacts d ON d.tenant_id=r.tenant_id AND d.run_id=r.id AND d.incident_id=i.id
        AND d.schema_version='socai2.stage-delivery.v1' AND d.kind='source_snapshot'
        AND d.content_json->>'stage'='I'
      LEFT JOIN socai2.incident_diagnoses j ON j.tenant_id=r.tenant_id AND j.incident_id=i.id AND j.source_run_id=r.id
      LEFT JOIN socai2.run_steps ip ON ip.tenant_id=r.tenant_id AND ip.run_id=r.id AND ip.id=d.step_id
        AND ip.kind='stage' AND ip.stage_code='I'
      LEFT JOIN socai2.run_steps im ON im.tenant_id=r.tenant_id AND im.run_id=r.id AND im.parent_step_id=ip.id
        AND im.kind='model' AND im.stage_code='I'
        AND d.content_json->'originals' @> jsonb_build_array(jsonb_build_object('kind','request','artifact_id',im.input_artifact_id))
      LEFT JOIN socai2.artifacts reply ON reply.tenant_id=r.tenant_id AND reply.run_id=r.id AND reply.incident_id=i.id
        AND reply.id=im.output_artifact_id AND reply.step_id=im.id AND reply.kind='model_response'
      WHERE a.tenant_id=:tenant AND a.subject_type='incident' AND a.subject_id=i.id
        AND a.kind='incident_diagnosis' AND a.local_state='ended' AND a.local_ended_at IS NOT NULL
        AND case_material_task.state IN ('completed','failed') AND case_material_task.ended_at IS NOT NULL
        AND case_material_task.next_retry_at IS NULL
        AND r.state IN ('completed','failed','unknown')
        AND NOT EXISTS (SELECT 1 FROM socai2.analysis_attempts newer
          WHERE newer.tenant_id=a.tenant_id AND newer.task_id=a.task_id AND newer.attempt_no>a.attempt_no)
        AND NOT EXISTS (SELECT 1 FROM socai2.analysis_tasks active
          WHERE active.tenant_id=a.tenant_id AND active.subject_type='incident' AND active.subject_id=i.id
            AND active.kind='incident_diagnosis' AND (active.state='running' OR
              (active.state='waiting' AND active.started_at IS NOT NULL AND active.next_retry_at IS NOT NULL)))
        AND f.content_json->>'selection_version'='{SELECTION_VERSION}'
        AND (ip.name IS DISTINCT FROM '{BATCH_STAGE}' OR
             (r.state='completed' AND j.state='completed' AND j.id=i.latest_diagnosis_id))
        AND {matches}
      ORDER BY CASE
        WHEN d.content_json->'use'->>'conclusion_available'='true'
          AND r.state='completed' AND j.state='completed' AND j.input_artifact_id=f.id AND j.source_fingerprint=f.sha256
          AND j.diagnosis->>'validation_state'='accepted'
          AND j.diagnosis->'delivery_assessment'->'member_coverage'->'analyzed_ids'->>0 IS NOT NULL THEN 2
        WHEN EXISTS (SELECT 1 FROM jsonb_array_elements(CASE
          WHEN jsonb_typeof(d.content_json->'retained_units')='array' THEN d.content_json->'retained_units' END) u
          WHERE d.content_json->'use'->'material_paths' @> jsonb_build_array(u->>'path')
            AND (u->>'kind' IN ('findings','open_questions') OR
              (u->>'kind'='members' AND u->'value'->>'state' IN ('summarized','unresolved')))) THEN 1
        ELSE 0 END DESC,a.local_ended_at DESC,a.id DESC,d.id DESC LIMIT 1)"""


def checked_artifact(row, tenant, incident, run):
    from .baseline_store import digest, encoded
    if (not row or str(row['tenant_id']) != tenant or str(row['incident_id']) != incident or str(row['run_id']) != run
            or row['material_state'] != 'complete' or row.get('blob_ref') is not None
            or row['sha256'] != digest(row['content_json']) or row['size_bytes'] != len(encoded(row['content_json']))):
        raise ValueError('incident_material_source_invalid')
    return row['content_json']


def identity(row):
    return {key: copy.deepcopy(row[key]) for key in ('id', 'sha256', 'size_bytes', 'kind', 'schema_version')}


def semantic_ref(resolved, source, input_id, source_map):
    from .baseline_store import digest
    ref = resolved['ref']
    path = ref.get('source_path')
    body = None
    if ref['type'] == 'artifact' and str(ref['id']) == input_id:
        body = source
    elif ref['type'] == 'alert_material':
        body = next((m['material'] for m in source['members'] if m.get('material')
                     and m['material']['id'] == str(ref['id'])), None)
    elif ref['type'] == 'artifact':
        body = next((q['content_json'] for rows in source.get('triage_queries', {}).values()
                     for q in rows if q['id'] == str(ref['id'])), None)
    value_hash = None
    if body is not None and path:
        value = body
        try:
            for part in path[2:].split('.'):
                value = value[int(part)] if isinstance(value, list) else value[part]
            if body is source and path == '$.parent':
                value = {k: value.get(k) for k in ('title', 'description', 'category', 'severity')}
            elif body is source and path.endswith('.alert'):
                value = {k: value.get(k) for k in ('title', 'description', 'category', 'severity', 'event_time')}
            elif body is source and path.endswith(('.triage', '.feedback')):
                from .case_update_inputs import assessment
                value = assessment(value)
                for recommendation in value['recommendations']:
                    recommendation.pop('source_refs', None)
            value_hash = digest(value)
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    if value_hash is None:
        # The request already saved the exact projected business value's hash.
        # Do not use the referenced artifact's hash (which includes its ledger).
        value_hash = source_map.get(resolved['source_id'], {}).get('visible_value_sha256')
    if body is source and path:
        parts = path.split('.')
        if len(parts) > 3 and parts[1] == 'members' and parts[2].isdigit():
            parts[2] = source['members'][int(parts[2])]['alert']['id']
            path = '.'.join(parts)
    return {'type': ref['type'], 'role': ref['role'], 'alert_ids': sorted(resolved['alert_ids']),
            'source_path': path, 'row_keys': ref.get('row_keys', []), 'external': ref.get('external'),
            'business_value_sha256': value_hash}


def _projection_rows(receipt, analysis, selected, member_index):
    """An I group can cover non-contiguous members. Only their signed path is shared."""
    if member_index and ([m["alert_id"] for m in analysis["members"]] != selected
                         or set(selected) != set(member_index) or len(selected) != len(member_index)):
        raise ValueError("incident_analysis_index_invalid")
    inserted = False
    for raw in receipt["retained_units"]:
        if member_index is None or raw["kind"] != "members":
            yield raw
        elif not inserted:
            inserted = True
            for aid in selected:
                path, refs = member_index[aid]
                # These are projection inputs, not additional signed units.
                yield {"kind": "members", "path": path, "resolved_refs": refs}
    if member_index and not inserted:
        raise ValueError("incident_analysis_index_invalid")


def project(receipt, analysis, source, input_id, source_map, *, member_index=None):
    """Project only the already saved normalized units; keep prose unchanged."""
    from . import business_verdict, severity_opinion
    from .baseline_store import encoded
    counters, units, semantic = Counter(), [], []
    selected = source['input_selection']['selected_alert_ids']
    selected_ids = set(selected)
    allowed = set(receipt['use']['material_paths'])
    for raw in _projection_rows(receipt, analysis, selected, member_index):
        path = raw['path']
        if path not in allowed:
            continue
        if raw['kind'] == 'empty_array':
            semantic.append({'kind': path[2:], 'value': []})
            continue
        field = path[2:].split('[', 1)[0]
        if field.startswith('diagnosis.'):
            name = field.split('.')[1]
            value = copy.deepcopy(analysis['diagnosis'][name])
            if name == 'source_ids':
                continue
            owners = selected if receipt['use']['conclusion_available'] else []
            kind = 'incident'
        elif path == business_verdict.PATH:
            owners = [member['alert_id'] for member in analysis.get('members', [])
                      if member['state'] in {'summarized', 'unresolved'}]
            value = {field: raw['value']}
            kind = 'incident'
        elif path == severity_opinion.PATH:
            owners = selected
            # I's aliases belong to its original request. Carry the resolved refs below.
            value = {field: {key: copy.deepcopy(item) for key, item in raw['value'].items()
                             if key != 'source_refs'}}
            kind = 'incident'
        else:
            value = copy.deepcopy(analysis[field][counters[field]])
            counters[field] += 1
            owners = [value['alert_id']] if field == 'members' else value['alert_ids']
            counter_ids = set(value.get("counterevidence_ids", ()))
            value = {k: v for k, v in value.items() if k not in {
                'alert_id', 'alert_ids', 'source_ids', 'id', 'counterevidence_ids', 'check_ids'}}
            if field == "findings" and "counterevidence_ids" in raw["value"]:
                # Keep polarity aligned to the immutable resolved references.
                # Local model numbers have no meaning in a Case request.
                value["source_directions"] = [
                    "counterevidence" if ref["source_id"] in counter_ids else "support"
                    for ref in raw["resolved_refs"]]
            kind = 'question' if field == 'open_questions' else 'finding'
        if not selected_ids.issuperset(owners):
            raise ValueError('incident_material_unit_scope_invalid')
        scope = {'alert_ids': sorted(owners)}
        refs = [r['ref'] for r in raw['resolved_refs']]
        units.append({'path': path, 'kind': kind, 'value': value, 'scope': scope, 'source_refs': refs})
        evidence = [semantic_ref(r, source, input_id, source_map) for r in raw["resolved_refs"]]
        if member_index is not None and field == "findings":
            # Keep the original order for the reader. Pair polarity with each source
            # before sorting the comparison view so a polarity reversal is visible.
            value = dict(value)
            directions = value.pop("source_directions")
            evidence = [dict(ref, direction=direction)
                        for ref, direction in zip(evidence, directions, strict=True)]
        semantic.append({'kind': field, 'value': value, 'scope': scope, 'sources': sorted(evidence, key=encoded)})
    return units, sorted(semantic, key=encoded)


def business_signal(candidate, receipt, selected, content):
    """Rank the I result before intersecting it with this Case's members."""
    from .case_incident_scope import verified_analyzed

    diagnosis = candidate.get("diagnosis") or {}
    body = diagnosis.get("diagnosis") or {}
    run, frozen = candidate["run"], candidate["input"]
    available = bool(receipt["use"]["conclusion_available"] and run["state"] == "completed"
        and diagnosis.get("state") == "completed" and diagnosis.get("source_run_id") == run["id"]
        and diagnosis.get("incident_id") == run["incident_id"] and diagnosis.get("tenant_id") == run["tenant_id"]
        and diagnosis.get("input_artifact_id") == frozen["id"] and diagnosis.get("source_fingerprint") == frozen["sha256"]
        and isinstance(body, dict) and body.get("validation_state") == "accepted"
        and verified_analyzed(frozen["content_json"]["input_selection"], body))
    if not available:
        # Preserve the actual receipt and unit offsets. A summary without a
        # judgment, an empty array or an unread placeholder is not new analysis.
        content = [item for item in content if isinstance(item["value"], dict)
                   and (item["kind"] in {"findings", "open_questions"} or
                        item["kind"] == "members" and item["value"]["state"] in {"summarized", "unresolved"})]
    return {"input_digest": candidate["attempt"]["input_digest"], "conclusion_available": available,
            "content": content, "member_ids": sorted(selected)}


def freeze(incident_id, candidate, case_members):
    """Invalid/missing sources are gaps, never a fallback to a mutable pointer."""
    from .baseline_store import digest
    from .case_incident_receipt import checked_delivery
    from .stage_delivery import validate_sources
    if not candidate:
        return None, ['incident_terminal_material_unavailable']
    try:
        a, t, r = (candidate[k] for k in ('attempt', 'task', 'run'))
        tenant, iid, rid = str(r['tenant_id']), str(incident_id), str(r['id'])
        if (a['local_state'] != 'ended' or not a['local_ended_at'] or t['state'] not in {'completed', 'failed'}
                or not t['ended_at'] or t.get('next_retry_at') is not None
                or r['state'] not in {'completed', 'failed', 'unknown'}
                or r['kind'] != 'incident_diagnosis' or str(r['incident_id']) != iid
                or a['outcome'] != r['state'] or (t['state'] == 'completed') != (r['state'] == 'completed')
                or str(a['tenant_id']) != tenant or str(t['tenant_id']) != tenant
                or str(a['run_id']) != rid or str(a['task_id']) != str(t['id'])
                or a['subject_type'] != 'incident' or t['subject_type'] != 'incident'
                or str(a['subject_id']) != iid or str(t['subject_id']) != iid
                or a['kind'] != 'incident_diagnosis' or t['kind'] != 'incident_diagnosis'):
            raise ValueError('incident_material_not_terminal')
        source = checked_artifact(candidate['input'], tenant, iid, rid)
        rec = checked_artifact(candidate['receipt'], tenant, iid, rid)
        if candidate['response'] is not None:
            checked_artifact(candidate['response'], tenant, iid, rid)
        originals = {str(o['id']): checked_artifact(o, tenant, iid, rid) for o in candidate['originals']}
        receipt = validate_sources(rec, originals).model_dump(mode='json')
        input_id = str(candidate['input']['id'])
        if (receipt['stage'] != 'I' or receipt['run_id'] != rid or receipt['input_artifact_id'] != input_id
                or str(a['input_artifact_id']) != input_id or str(r['input_artifact_id']) != input_id
                or source['kind'] != 'incident_diagnosis' or source['version'] != VERSION
                or source['parent']['id'] != iid or source['selection_version'] != SELECTION_VERSION
                or a['input_digest'] != digest(source['change_view'])):
            raise ValueError('incident_material_identity_invalid')
        selected = source['input_selection']['selected_alert_ids']
        if (not isinstance(selected, list) or not selected or len(set(selected)) != len(selected)
                or sorted(selected) != sorted(m['alert']['id'] for m in source['members'])
                or sorted(selected) != sorted(m['alert_id'] for m in source['change_view']['members'])):
            raise ValueError('incident_material_selection_invalid')
        call = checked_delivery(candidate, receipt)
        if call is None:
            units, content = [], []
        else:
            analysis, source_map, member_index = call
            units, content = project(receipt, analysis, source, input_id, source_map, member_index=member_index)
        signal = business_signal(candidate, receipt, selected, content)
        # The full immutable input stays on its original I Run; C1 freezes an
        # exact source identity, not a copy of raw alert records for the model.
        value = {'version': MATERIAL_VERSION, 'tenant_id': tenant, 'incident_id': iid, 'source_run_id': rid,
            'task_id': str(t['id']), 'attempt_id': str(a['id']), 'input': identity(candidate['input']),
            'response': identity(candidate['response']) if candidate['response'] is not None else None,
            'receipt_source': identity(candidate['receipt']),
            'originals': [identity(o) for o in candidate['originals']], 'receipt': receipt,
            'input_selection': copy.deepcopy(source['input_selection']), 'units': units,
            'case_selected_alert_ids': sorted(set(selected) & set(map(str, case_members))),
            'business_view': signal}
        return value, [] if receipt['delivery']['state'] == 'complete' else ['incident_analysis_incomplete']
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, ValidationError):
        return None, ['incident_terminal_material_invalid']


@dataclass(frozen=True)
class UnitBinding:
    unit: dict
    alert_ids: list[str]
    analyzed_alert_ids: list[str] | None = None
    reason: str | None = None

    def metadata(self):
        result = {"original_scope": self.unit["scope"], "alert_ids": self.alert_ids}
        if self.analyzed_alert_ids is not None:
            result["analyzed_alert_ids"] = self.analyzed_alert_ids
        return result


def _legacy_units(iid, judgment, selected):
    """Read pre-ledger C1 fields at their original paths, without generating a new I."""
    base = f"$.incidents.{iid}.diagnosis"
    body = judgment["diagnosis"]
    for field, parent in (("summary", judgment), ("conclusion", body), ("limitations", body)):
        if field in parent:
            path = f"{base}.summary" if field == "summary" else f"{base}.diagnosis.{field}"
            yield path, {"kind": "incident", "value": parent[field], "scope": {"alert_ids": selected},
                         "source_refs": body.get("source_refs", [])}
    for kind, values, path in (("finding", body.get("findings", []), base + ".diagnosis.findings"),
                               ("question", judgment.get("open_questions", []), base + ".open_questions")):
        for index, value in enumerate(values):
            yield f"{path}.{index}", {"kind": kind, "value": value, "scope": value.get("scope")}


def _unread(unit):
    if unit["kind"] != "finding":
        return False
    value = unit["value"]
    if "path" in unit:
        return unit["path"].startswith("$.members[") and value.get("state") == "not_reviewed"
    # In older diagnoses unresolved also represented an unread member.
    return (value.get("id", "").startswith("member:")
            and "member_coverage:not_reviewed" in value.get("limitations", []))


def bindings(iid, incident, case_members):
    """Use immutable I unit offsets. Only individual items may be outside dependencies."""
    from .case_incident_scope import analyzed

    item = incident if isinstance(incident, dict) else vars(incident)
    material = item.get("analysis_material")
    frozen = material or item.get("diagnosis_scope")
    if not frozen or not (material or item.get("diagnosis_usable") and item.get("diagnosis")):
        return {}
    members = set(map(str, case_members))
    selection = frozen["input_selection"]["selected_alert_ids"]
    selected = set(selection)
    covered = analyzed(iid, item, members)
    if material:
        units = ((f"$.incidents.{iid}.analysis_material.units.{index}.value", unit)
                 for index, unit in enumerate(material["units"]))
    else:
        units = _legacy_units(iid, item["diagnosis"], selection)
    result = {}
    for path, unit in units:
        declared = set((unit.get("scope") or {}).get("alert_ids", []))
        if not declared or not declared <= selected:
            binding = UnitBinding(unit, [], reason="incident_unit_scope_unavailable")
        elif unit["kind"] == "incident":
            actual = declared & (covered or set())
            owners = sorted(actual & members)
            binding = (UnitBinding(unit, owners, sorted(actual)) if owners else
                       UnitBinding(unit, [], reason="incident_judgment_not_applicable"))
        elif _unread(unit):
            binding = UnitBinding(unit, [], reason="incident_member_not_reviewed")
        else:
            binding = UnitBinding(unit, sorted(declared & members))
        result[path] = binding
    return result


def source_members(incident, path, case_members):
    parts = path.split(".")
    if len(parts) < 4:
        return []
    if parts[3:] == ["diagnosis"]:
        from .case_incident_scope import analyzed
        return sorted((analyzed(parts[2], incident, case_members) or set()) & set(case_members))
    binding = bindings(parts[2], incident, case_members).get(path)
    return binding.alert_ids if binding else []
