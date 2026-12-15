"""Generic alias-grammar fix plus unmodified, completed live I answers."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from app.socai2 import incident_model_boundary, incident_output_adapter, runtime_policy
from app.socai2.answer_validation import Checks
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_followup_input import path_value

ROOT = Path(__file__).resolve().parents[3]
BATCH = ROOT / 'docs/operations/evidence/incident-integration-validation-20261108-01'


def frozen_names(source, source_map):
    """The literal-name exception may use only values visible in the old request."""
    materials = {m["material"]["id"]: m["material"] for m in source["members"] if m["material"]}
    for sid, binding in source_map.items():
        ref = binding["ref"]
        path = ref["source_path"]
        if not path.endswith((".name", ".hostname", ".username", ".user_name", ".host_name")):
            continue
        assert ref["type"] == "alert_material"
        value = path_value(materials[ref["id"]], path)
        assert digest(value) == binding["visible_value_sha256"]
        yield {"id": sid, "field": path, "role": ref["role"], "alert_ids": binding["alert_ids"], "value": value}


def recorded(key, monkeypatch, *, original=False):
    policy = runtime_policy.load_policy(ROOT / 'deploy/local-investigation/investigation-policy-incident-v1.toml')
    monkeypatch.setattr(runtime_policy, 'active_policy', lambda: policy)
    data = json.loads((BATCH / 'readback' / key / 'database.json').read_text())
    run = data['runs'][0]
    def body(row):
        assert row["run_id"] == run["id"]
        assert row["sha256"] == digest(row["content_json"])
        assert row["size_bytes"] == len(encoded(row["content_json"]))
        return row["content_json"]

    source = body(next(a for a in data["artifacts"] if a["id"] == run["input_artifact_id"]))
    request_row = next(a for a in data["artifacts"] if a["kind"] == "model_request")
    request = body(request_row)
    response = body(next(a for a in data["artifacts"] if a["kind"] == "model_response"))

    # A historical answer is bound to its sent request, never to today's renderer.
    intent = json.loads((BATCH / "calls" / key / "model-intent.json").read_text())
    messages = intent["body"]["messages"]
    assert intent["body"] == request["body"]
    api = json.loads((BATCH / "readback" / key / "api-responses.json").read_text())
    frozen, = [r["body"]["content_json"] for r in api if r["status"] == 200
               and isinstance(r["body"], dict) and r["body"].get("metadata", {}).get("id") == request_row["id"]]
    assert frozen == request
    raw = (BATCH / "frozen-incident-profile.json").read_bytes()
    boundary = frozen["incident_boundary"]
    assert hashlib.sha256(raw).hexdigest() == boundary["profile_sha256"]
    profile = json.loads(raw)
    aliases = {member["alert"]["id"]: profile["render"]["member_prefix"] + str(i)
               for i, member in enumerate(source["members"], 1)}
    assert set(aliases) == {m["alert_id"] for m in frozen["member_coverage"]}
    validation = (profile if original else policy.incident_io.config).get(
        "output_validation", {"prose_alias_format": "legacy_v1"})
    prepared = {
        "source_map": frozen["source_map"], "member_aliases": aliases,
        "boundary": {**boundary, "output_validation": validation},
        "data": {"members": frozen["member_coverage"], "omissions": frozen["input_omissions"],
                 "view_limitations": frozen["view_limitations"], "citations": "structured_v3",
                 "items": list(frozen_names(source, frozen["source_map"])), **validation},
    }
    assert messages == request['body']['messages']  # No prompt or input changes to make a replay pass.
    assert prepared['source_map'] == request['source_map']
    assert prepared['member_aliases'] == request['incident_boundary']['member_aliases']
    if not original:
        # Check the deployed alias policy separately from the immutable replay.
        _, _, _, current = incident_model_boundary.build(source, run["input_artifact_id"], policy.incident_io,
                                                         execution_time=run["started_at"])
        assert current["member_aliases"] == aliases
        assert current["boundary"]["output_validation"] == validation
    return prepared, response['raw']['choices'][0]['message']['content'], response['validation_error']


def test_real_cloud_answer_is_accepted_without_rewriting_any_text(monkeypatch):
    before = (BATCH / 'readback/E2/database.json').read_bytes()
    old, content, error = recorded('E2', monkeypatch, original=True)
    with pytest.raises(StoreError, match=error):
        incident_output_adapter.parse(content, old)
    new, same, _ = recorded('E2', monkeypatch)
    assert same == content
    output, members = incident_output_adapter.parse(content, new)
    answer = json.loads(content)
    assert output.summary == answer['diagnosis']['summary'] and output.conclusion == answer['diagnosis']['conclusion']
    assert len(members) == 2 and len(output.open_questions) == 3
    assert (BATCH / 'readback/E2/database.json').read_bytes() == before
    assert new['boundary']['output_validation'] == {'prose_alias_format': 'namespaced_v1'}


@pytest.mark.parametrize('key', ['E1', 'E3'])
def test_real_wrong_member_references_still_fail(key, monkeypatch):
    prepared, content, error = recorded(key, monkeypatch)
    with pytest.raises(StoreError, match=error):
        incident_output_adapter.parse(content, prepared)


def test_unprefixed_business_tokens_are_not_promoted_to_citations():
    mapping = {'N1_S1': {'ref': {'role': 'observation'}, 'alert_ids': ['a']}}
    data = {'items': [], 'citations': 'structured_v3', 'prose_alias_format': 'namespaced_v1'}
    checks = Checks()
    checks.prose('S3, S12 and S999 are ordinary business text.', '$', [], mapping, data, 'incident_answer')
    assert checks.entries == []
    checks.prose('N1_S1', '$', [], mapping, data, 'incident_answer')
    assert checks.entries[-1]['code'] == 'inline_source_not_structured_evidence' and checks.first_error is None
    checks.prose('N9_S1', '$', [], mapping, data, 'incident_answer')
    assert checks.first_error == 'incident_answer_prose_source_unbound'


def test_bare_alias_in_structured_array_and_cross_member_prose_are_still_rejected(monkeypatch):
    prepared, content, _ = recorded('E2', monkeypatch)
    answer = json.loads(content)
    answer['diagnosis']['source_ids'] = ['S3']
    with pytest.raises(StoreError, match='incident_answer_source_invalid'):
        incident_output_adapter.parse(json.dumps(answer), prepared)
    checks = Checks()
    mapping = {'N1_S1': {'ref': {'role': 'observation'}, 'alert_ids': ['other']}}
    checks.prose('N1_S1', '$', [], mapping, prepared['data'], 'incident_answer', owned=['own'])
    assert checks.first_error == 'incident_answer_prose_source_wrong_member'


def test_legacy_prose_grammar_and_invalid_profile_do_not_change(monkeypatch):
    checks = Checks()
    checks.prose('Source S3', '$', [], {}, {'items': [], 'citations': 'structured_v3'}, 'incident_answer')
    assert checks.first_error == 'incident_answer_prose_source_unbound'
    valid = json.loads((ROOT / 'services/api/app/socai2/incident-input-v1.json').read_text())
    invalid = copy.deepcopy(valid)
    invalid['output_validation'] = {'prose_alias_format': 'ignore_all_sources'}
    monkeypatch.setattr(Path, 'read_bytes', lambda _: json.dumps(invalid).encode())
    with pytest.raises(ValueError, match='incident_profile_output_validation_invalid'):
        runtime_policy.load_incident_profile({'profile': 'incident-input-v1.json'})
