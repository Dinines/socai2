"""Verify the offline token meter contract without shipping a private model snapshot."""

import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import investigation_tokenizer as meter
import pytest
from fastapi.testclient import TestClient

TEMPLATE = Path(__file__).with_name("investigation-tokenizer.example.toml")


@pytest.fixture
def config(tmp_path, monkeypatch):
    folder = tmp_path / "tokenizer"
    folder.mkdir()
    revision = "a" * 40
    files = dict.fromkeys(meter.ASSETS, "{}")
    files["source.toml"] = f'model="approved"\nrevision="{revision}"\n'
    files["REVISION"] = revision
    files["chat_template.jinja"] = "reviewed template"
    profile = TEMPLATE.read_text().replace("REPLACE_WITH_APPROVED_40_HEX_REVISION", revision)
    for name, content in files.items():
        (folder / name).write_text(content)
        sha = hashlib.sha256(content.encode()).hexdigest()
        profile = profile.replace(f'"{name}" = "REPLACE_WITH_SHA256"', f'"{name}" = "{sha}"')
    (tmp_path / "investigation-policy.toml").write_text(
        '[model]\ncontext_tokens=65536\ncase_context_tokens=81920\n'
        '[model.tokenizer]\nserved_model="approved"\nauthentication="none"\n'
        'endpoint="http://investigation-tokenizer:7999/tokenize"\n'
    )
    path = tmp_path / "meter.toml"
    path.write_text(profile)
    tokenizer = SimpleNamespace(
        chat_template=files["chat_template.jinja"], model_max_length=81920,
        encode=Mock(return_value=[1]), apply_chat_template=Mock(return_value=[1, 2]),
    )
    monkeypatch.setattr(meter, "load_tokenizer", lambda _: tokenizer)
    return path, tokenizer


def test_meter_counts_chat_and_envelope_separately(config):
    path, tokenizer = config
    common = {"model": "approved", "return_token_strs": False, "add_special_tokens": False}
    chat = dict(common, messages=[{"role": "user", "content": "question"}], add_generation_prompt=True)
    with TestClient(meter.make_app(*meter.read_config(path))) as client:
        assert client.post("/tokenize", json=chat).json() == {"count": 2, "max_model_len": 81920}
        tokenizer.apply_chat_template.assert_called_once_with(
            chat["messages"], tokenize=True, add_generation_prompt=True,
            return_dict=False, enable_thinking=False,
        )
        assert client.post("/tokenize", json=dict(common, prompt="{}")).json() == {
            "count": 1, "max_model_len": 81920,
        }
        tokenizer.encode.assert_called_once_with("{}", add_special_tokens=False)
        for update in ({"model": "other"}, {"prompt": "x"}, {"add_special_tokens": True},
                       {"max_model_len": 65536}, {"add_generation_prompt": False}):
            assert client.post("/tokenize", json={**chat, **update}).status_code == 422
        assert client.get("/openapi.json").status_code == 404


@pytest.mark.parametrize("wrong", ["asset", "extra", "missing", "symlink", "revision", "model",
                                   "endpoint", "capacity", "loaded_capacity", "template"])
def test_wrong_snapshot_or_config_refused(config, wrong):
    path, tokenizer = config
    asset = path.parent / "tokenizer" / "config.json"
    policy = path.parent / "investigation-policy.toml"
    if wrong == "asset":
        asset.write_text("unexpected")
    elif wrong == "extra":
        (asset.parent / "other.json").write_text("{}")
    elif wrong == "missing":
        asset.unlink()
    elif wrong == "symlink":
        asset.unlink()
        asset.symlink_to(asset.parent / "tokenizer.json")
    elif wrong == "revision":
        path.write_text(path.read_text().replace("a" * 40, "b" * 40))
    elif wrong == "model":
        policy.write_text(policy.read_text().replace("approved", "other"))
    elif wrong == "endpoint":
        policy.write_text(policy.read_text().replace("investigation-tokenizer", "other"))
    elif wrong == "capacity":
        path.write_text(path.read_text().replace("81920", "65536"))
    elif wrong == "loaded_capacity":
        tokenizer.model_max_length = 65536
    elif wrong == "template":
        tokenizer.chat_template = "unapproved"
    with pytest.raises(ValueError):
        meter.make_app(*meter.read_config(path))
