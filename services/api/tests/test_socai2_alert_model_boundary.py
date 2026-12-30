"""A deployment boundary against frozen originals and structural edge cases."""
import copy
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.socai2 import (
    alert_attck,
    alert_model_boundary,
    alert_output_adapter,
    runtime_policy,
)
from app.socai2.baseline_model_view import blocked
from app.socai2.baseline_store import StoreError
from app.socai2.model_protocol import DEEPSEEK_PROTOCOL, prepare_request
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
SNAPSHOT = ROOT / 'docs/operations/evidence/production-multialert-20261108-01/exports/20261108T013952440775Z/database.json'


@pytest.fixture
def sample(monkeypatch):
    policy = runtime_policy.load_policy(ROOT / 'deploy/local-investigation/investigation-policy-ai-v1.toml')
    monkeypatch.setattr(runtime_policy, 'active_policy', lambda: policy)
    data = json.loads(SNAPSHOT.read_text())
    run = next(r for r in data['runs'] if r['kind'] == 'alert_basic')
    source = next(a['content_json'] for a in data['artifacts'] if a['id'] == run['input_artifact_id'])
    queries = [(a['id'], a['content_json']) for a in data['artifacts'] if a['run_id'] == run['id'] and a['kind'] == 'tool_response']
    return source, run['input_artifact_id'], queries, policy.alert_io


def build(sample):
    return alert_model_boundary.build(*sample)[-1]


@pytest.mark.parametrize(("provider", "profile"), [
    ("chat_completions", "standard"), ("chat_completions", "vllm_grammar_v1"), (DEEPSEEK_PROTOCOL, "standard"),
])
@pytest.mark.parametrize("has_behavior", [False, True])
def test_attck_wire_schema_uses_only_behavior_sources(provider, profile, has_behavior):
    roles = {"label": "source_label", "prior": "prior_analysis", "receipt": "execution_receipt"}
    if has_behavior:
        roles.update(observed="observation", human="human_statement")
    sources = {alias: {"ref": {"role": role}} for alias, role in roles.items()}
    wire = prepare_request(SimpleNamespace(provider=provider, schema_profile=profile), {
        "model": "fixture", "messages": [], "temperature": 0, "max_tokens": 100,
        "response_format": alert_output_adapter.schema(sources),
    })
    schema = wire["text"]["format"]["schema"] if "text" in wire else wire["response_format"]["json_schema"]["schema"]
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    if not has_behavior:
        assert all(branch["properties"]["attck_mappings"]["maxItems"] == 0 for branch in schema["anyOf"])
    review = {"verdict": "needs_review", "confidence": None, "rationale": "review",
              "evidence_ids": ["label"], "recommendations": [{"reason": "review", "source_ids": ["prior"]}]}
    assert validator.is_valid({**review, "attck_mappings": []})
    assert not validator.is_valid(review)
    for alias in (*roles, "unknown"):
        mapping = {"tactic_id": "TA0001", "technique_id": None, "evidence_ids": [alias]}
        assert validator.is_valid({**review, "attck_mappings": [mapping]}) == (alias == "observed")
    mapping = {"tactic_id": "TA0001", "technique_id": None, "evidence_ids": []}
    assert not validator.is_valid({**review, "attck_mappings": [mapping]})
    assert not validator.is_valid({**review, "attck_mappings": [{**mapping, "evidence_ids": ["observed"] * 31}]})
    decisive = {**review, "verdict": "benign", "attck_mappings": []}
    assert not validator.is_valid(decisive)
    assert not validator.is_valid({**decisive, "evidence_ids": ["human"]})
    assert validator.is_valid({**decisive, "evidence_ids": ["observed"]}) == has_behavior


@pytest.mark.parametrize("stage", ["A", "I"])
def test_material_ownership_reaches_model_messages_and_citation_values(sample, stage):
    from app.socai2 import (
        incident_model_boundary,
        incident_output_adapter,
        material_json,
    )
    from app.socai2.baseline_store import digest
    from test_socai2_incident_model_boundary import frozen_sample

    source, input_id = sample[:2] if stage == "A" else frozen_sample()
    member = source["members"][0]
    material = member["material"]
    hidden = "backend-only-projection-marker"
    vendor = "vendor-source-observation"
    # The connector stores an array. Only its first element is a typed transport.
    array = [{"schema_version": "v1", "tenant_id": hidden, "connector_type": hidden,
              "ocsf_event": {"tenant_uid": hidden, "event_id": vendor}},
             {"source": vendor, "tenant_id": vendor, "values": [0, False, []]}]
    native = {"tenant_uid": hidden, "source": vendor}
    envelope = {"raw_event": {"schema_version": "v1", "tenant_id": hidden, "connector_type": hidden,
                              "ocsf_event": native, "source_ocsf_json": json.dumps(native)},
                "tenant_id": hidden, "field_metadata": {"lake_ingress": {"receipt": hidden},
                                                        "dotted.observation": vendor}}
    version = sample[3].config["render"]["enrichment_schema"]
    exact = Decimal("1720000000.123456789")
    precise_record = {"schema_version": "v1", "tenant_id": hidden, "connector_type": hidden,
                      "ocsf_event": {"timestamp": exact}}
    material.update(raw_json=envelope, raw_text=material_json.dumps([native, precise_record]),
                    ocsf_json={**native, "raw_data": json.dumps(array)})
    if stage == "A":
        material.update(source_version=version, enrichment={})
    else:
        material.update(source_version=None, enrichment={"schema_version": version, "items": []})
        other = source["members"][1]["material"]
        other.update(source_version=None, enrichment={}, raw_json={"id": vendor, "source": vendor})
    original = digest(source)
    if stage == "A":
        messages, mapping, _, prepared = alert_model_boundary.build(source, input_id, *sample[2:])
        schema = alert_output_adapter.schema(mapping)
        values = prepared["selected_values"]
    else:
        profile = runtime_policy.load_incident_profile({"profile": "incident-input-v1.json"})
        messages, mapping, _, prepared = incident_model_boundary.build(source, input_id, profile)
        schema = incident_output_adapter.candidate_schema(prepared)
        values = {sid: record["value"] for record in prepared["records"] for sid in record["source_ids"]}
        assert any(ref["ref"]["source_path"] == "$.raw_json.id" and ref["ref"]["id"] == other["id"]
                   and ref["alert_ids"] == [source["members"][1]["alert"]["id"]] for ref in mapping.values())
    assert digest(source) == original and messages[1]["content"] == prepared["user"]
    assert hidden not in messages[1]["content"] and vendor in messages[1]["content"]
    assert hidden not in json.dumps(values)
    citations = [(sid, src) for sid, src in mapping.items() if src["ref"]["id"] == material["id"]]
    assert citations and all(src["visible_value_sha256"] == digest(values[sid]) for sid, src in citations)
    assert all(sid in messages[1]["content"] and sid in json.dumps(schema) for sid, _ in citations)
    assert all(src["ref"]["source_path"] != "$.ocsf_json.tenant_uid" for _, src in citations)
    selected_text = next(values[sid] for sid, src in citations if src["ref"]["source_path"] == "$.raw_text")
    assert material_json.loads(selected_text)[1] == {"ocsf_event": {"timestamp": exact}}
    assert str(exact) in messages[1]["content"]
    # The dotted vendor key keeps this entire original source address.
    parent = next(values[sid] for sid, src in citations if src["ref"]["source_path"] == "$.raw_json.field_metadata")
    assert parent == {"dotted.observation": vendor}
    visible = next(values[sid] for sid, src in citations if src["ref"]["source_path"] == "$.ocsf_json.raw_data")
    assert visible["0.ocsf_event.event_id"] == vendor and visible["1.tenant_id"] == vendor
    assert type(visible["1.values.0"]) is int and visible["1.values.0"] == 0
    assert visible["1.values.1"] is False and visible["1.values.2"] == []


def answer(prepared):
    sid = next(s for s, ref in prepared['source_map'].items() if ref['ref']['role'] == 'observation')
    return {'verdict': 'needs_review', 'confidence': None, 'rationale': 'S3 业务记录尚待核实。',
            'evidence_ids': [sid], 'recommendations': []}


def test_frozen_input_and_selected_prompt_are_preserved(sample):
    original = copy.deepcopy(sample)
    messages, mapping, data, prepared = alert_model_boundary.build(*sample)
    assert sample == original and mapping == prepared['source_map']
    assert messages[0]['content'] == sample[3].config['system_prompt'] + alert_attck.PROMPT
    assert prepared['boundary']['profile_sha256'] == sample[3].sha256
    raw = sample[0]['members'][0]['material']['raw_text']
    if blocked(raw):
        assert any(o['source']['source_path'] == '$.raw_text' and o['reason'] == 'input_guard'
                   for o in data['omission_details'])
    else:
        assert raw in messages[1]['content']
    assert data['program_facts']['query_statuses']
    assert prepared['boundary']['output_validation'] == {'prose_alias_format': 'namespaced_v1'}


def test_unknown_nested_ids_zero_false_empty_and_prose_survive(sample):
    sample[0]['members'][0]['material']['raw_text'] = '这份原始描述必须完整保留。'
    sample[0]['members'][0]['material']['raw_json']['custom'] = {
        'id': 'business-id', 'schema_version': 'business-v2', 'size': 0, 'authorized': False,
        'permissions_after': [], 'details': {'id': 'nested-id'}, 'text': '原文不得改写。'}
    p = build(sample)
    for value in ('business-id', 'business-v2', 'nested-id', 'false', 'permissions_after', '[]', '原文不得改写。'):
        assert value in p['user']
    assert '"size"' in p['user'] or '$.raw_json.custom.size' in p['user']
    assert sample[0]['members'][0]['alert']['id'] not in p['user']
    assert sample[0]['members'][0]['material']['raw_text'] in p['user']


def test_configured_input_checks_actual_messages_not_unused_legacy_prompt(sample, monkeypatch):

    from app.socai2 import alert_basic_contract as legacy

    original = build(sample)
    monkeypatch.setattr(legacy, 'PROMPT', 'x' * 60001)
    with pytest.raises(StoreError, match='alert_model_view_unavailable'):
        legacy.build(*sample[:3], complete_material=True)
    assert build(sample) == original
    # Actual sent messages retain the original guard; no size or safety bypass.
    profile = SimpleNamespace(config={**sample[3].config, 'system_prompt': 'x' * 60001})
    with pytest.raises(StoreError, match='alert_model_view_unavailable'):
        build((*sample[:3], profile))


def test_five_fields_restore_original_contract_without_rejudging(sample):
    prepared = build(sample); body = answer(prepared)
    Draft202012Validator(alert_output_adapter.schema(prepared['source_map'])['json_schema']['schema']).validate(
        {**body, 'attck_mappings': []})
    result = alert_output_adapter.parse(json.dumps(body), prepared)
    assert result.verdict == body['verdict'] and result.rationale == body['rationale']
    assert result.confidence is None and result.score_state == 'not_computed'
    assert result.generation_method == 'template' and result.explanation.endswith(body['rationale'])


@pytest.mark.parametrize('changes', [{'evidence_ids': []}, {'evidence_ids': ['N999_S999']},
                                    {'confidence': 2}, {'tenant_id': 'extra'}])
def test_invalid_core_is_failed_not_unknown_or_rewritten(sample, changes):
    prepared = build(sample)
    with pytest.raises(StoreError):
        alert_output_adapter.parse(json.dumps(answer(prepared) | changes), prepared)
    result, _ = alert_output_adapter.review(json.dumps(answer(prepared) | changes), prepared)
    assert result is None


def test_invalid_advice_does_not_discard_valid_core(sample):
    prepared = build(sample); body = answer(prepared)
    body['recommendations'] = [{'reason': '需核实授权。', 'source_ids': body['evidence_ids']},
                               {'reason': '错误引用。', 'source_ids': ['N999_S999']}]
    result, review = alert_output_adapter.review(json.dumps(body), prepared)
    assert result.rationale == body['rationale'] and len(result.recommendations) == 1
    assert review['conclusion_adoptable'] and len(review['diagnostics']) == 1
    assert result.generation_method == 'template'


def test_labels_cannot_be_used_as_definitive_basis_and_old_mode_is_opt_in(sample):
    prepared = build(sample); body = answer(prepared)
    body.update(verdict='benign', evidence_ids=[next(s for s, ref in prepared['source_map'].items()
                                                 if ref['ref']['role'] == 'source_label')])
    with pytest.raises(StoreError, match='direct'):
        alert_output_adapter.parse(json.dumps(body), prepared)
    assert runtime_policy.load_policy(ROOT / 'deploy/local-investigation/investigation-policy.toml').alert_io is None


def test_history_selection_keeps_business_judgments_and_human_text_without_envelopes(sample):
    history = next(body for _, body in sample[2] if body['tool_name'] == 'history')
    record = {'id': 'historical-record', 'material_id': 'historical-material',
              'title': '历史目录标题', 'severity': 'medium', 'event_time': '2026-11-01T00:00:00Z',
              'original_vendor': 'historical-vendor'}
    thin = {'record_id': record['id'], 'object_key': 'match-key-only', 'namespace': 'match-namespace-only',
            'match_basis': 'exact_typed_namespaced_object', 'record': record}
    rich = copy.deepcopy(thin)
    rich['record_id'] = rich['record']['id'] = 'record-with-business-context'
    rich['record'].update(title='有业务内容的历史', observed_count=0, authorized=False, permissions_after=[])
    rich['record']['triage'] = {'id': 'private-triage-id', 'source_run_id': 'private-run-id',
        'verdict': 'true_positive', 'rationale': '历史判断正文逐字保留。'}
    rich['record']['feedback'] = {'id': 'private-feedback-id', 'producer': 'private-producer',
        'verdict': 'benign', 'rationale': '人工反对原判断的正文也必须保留。'}
    duplicate = copy.deepcopy(rich)
    duplicate['object_key'] = 'another-match-key'
    history.update(rows=[thin, rich, duplicate], returned_rows=3)
    original = copy.deepcopy(sample)
    prepared = build(sample)
    assert sample == original
    for text in ('历史目录标题', 'match-key-only', 'match-namespace-only', 'private-triage-id',
                 'private-run-id', 'private-feedback-id', 'private-producer', 'matched_by'):
        assert text not in prepared['user']
    for text in ('有业务内容的历史', '历史判断正文逐字保留。', '人工反对原判断的正文也必须保留。',
                 '"observed_count":0', '"authorized":false', '"permissions_after":[]'):
        assert text in prepared['user']
    assert prepared['user'].count('历史判断正文逐字保留。') == 1
    roles = {entry['ref']['role'] for entry in prepared['source_map'].values()}
    assert {'prior_analysis', 'human_statement'} <= roles
    assert any(row['reason'] == 'history_catalog_only' for row in prepared['omissions'])
    retained = next(sid for sid, entry in prepared['source_map'].items() if entry['ref']['role'] == 'prior_analysis')
    body = answer(prepared)
    from uuid import uuid4

    from app.socai2 import ai_stage_delivery

    assert prepared["fact_refs"]
    for role in ("prior_analysis", "human_statement"):
        sid = next(s for s, src in prepared["source_map"].items() if src["ref"]["role"] == role)
        wire = json.dumps({**body, "verdict": "benign", "evidence_ids": [sid]})
        received = ai_stage_delivery.receive("A", wire, prepared, uuid4())
        assert received["result"] is None and not received["use"]["conclusion_available"]
        assert "$.verdict" not in received["use"]["material_paths"]
        assert any(item["reason_code"] == "alert_answer_requires_direct_source"
                   for item in received["invalid_units"])
    body['evidence_ids'].append(retained)
    result = alert_output_adapter.parse(json.dumps(body), prepared)
    assert any(ref.source_path.endswith('.record.triage') for ref in result.source_refs)


def test_structured_text_selects_unique_fields_without_dropping_zero_false_or_empty(sample):
    material = sample[0]['members'][0]['material']
    material['ocsf_json']['business_size'] = 0
    material['raw_text'] = '{"business_size":0,"additional_allowed":false,"additional_permissions":[]}'
    original = copy.deepcopy(sample)
    prepared = build(sample)
    assert sample == original and material['raw_text'] not in prepared['user']
    sid = next(sid for sid, row in prepared['source_map'].items() if row['ref']['source_path'] == '$.raw_text')
    assert prepared['selected_values'][sid] == {'additional_allowed': False, 'additional_permissions': []}
    assert '"additional_allowed":false' in prepared['user'] and '"additional_permissions":[]' in prepared['user']
    assert any(row['reason'] == 'serialized_material_business_fields' for row in prepared['omissions'])


def test_activity_paths_and_array_hashes_survive_publication(sample):
    from app.socai2.stage_results import validate_refs

    material = sample[0]["members"][0]["material"]
    material["ocsf_json"].update(traffic={"bytes": 0, "packets_out": 1}, start_time=1, end_time=2,
        hash_sha256="a" * 64, file={"hashes": [{"algorithm": "SHA-256", "value": "a" * 64}]})
    request = build(sample)
    paths = {entry["ref"]["source_path"] for entry in request["source_map"].values()
             if entry["ref"]["role"] == "observation"}
    assert {"$.ocsf_json." + key for key in ("traffic.bytes", "traffic.packets_out", "start_time",
            "end_time", "hash_sha256", "file.hashes.0.value")} <= paths
    result = alert_output_adapter.parse(json.dumps(answer(request)), request)
    payload = result.model_dump(mode="json")
    validate_refs(payload, sample[0], sample[1])
