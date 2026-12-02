"""Prepare one model group; native application clients perform its checks."""

import copy
import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit

import configure
import tomllib
from site_config import require
from site_render import POLICY, required_hosts


def mode(config):
    gateway = config["connections"]["llm_gateway"]
    default = configure.load(configure.HERE / "site.example.json")["connections"]["llm_gateway"]["OPENAI_BASE_URL"]
    if "mode" not in gateway:
        return "bundled" if gateway["OPENAI_BASE_URL"] == default else "existing"
    require(gateway["mode"] in ("bundled", "existing"), "model.gateway_mode")
    if gateway["mode"] == "bundled":
        require(gateway["OPENAI_BASE_URL"] == default, "model.bundled_gateway_endpoint")
    return gateway["mode"]


def prepare_config(config, *, fresh):
    selected = mode(config)
    gateway, model = config["connections"]["llm_gateway"], config["model"]
    required_hosts(config)
    for value in (model["api_base"], model["tokenizer_url"], gateway["OPENAI_BASE_URL"]):
        require(not urlsplit(value).query, "model.endpoint_query")
    require(model["api_base"].rstrip("/").endswith("/v1"), "model.upstream_api_base")
    require(all(isinstance(value, str) and bool(value.strip()) for value in (
        model["served_model"], gateway["OPENAI_MODEL"], gateway["SOCAI2_MODEL_PROTOCOL"],
        gateway["SOCAI2_MODEL_SCHEMA_PROFILE"],
    )), "model.identity_required")
    require(type(model["context_tokens"]) is int and model["context_tokens"] > 0, "model.context_tokens")
    require(type(gateway["request_timeout_seconds"]) is int and gateway["request_timeout_seconds"] > 0,
            "model.request_timeout_seconds")
    if selected == "bundled" and (fresh or "mode" in gateway):
        aliases = re.findall(r"^\s*- model_name:\s*(\S+)\s*$",
                             (configure.DEPLOY / "aisoc21/litellm.config.yaml").read_text(), re.MULTILINE)
        require(gateway["OPENAI_MODEL"] in aliases, "model.unregistered_bundled_alias")
    credentials = config["credentials"]
    if fresh:
        if credentials.get("upstream_api_key") is None:
            credentials["upstream_api_key"] = "no-upstream-auth"
        if credentials.get("gateway_master_key") is None and selected == "bundled":
            credentials["gateway_master_key"] = "sk-" + secrets.token_urlsafe(32)
        elif credentials.get("gateway_master_key") is None:
            # The existing client requires a nonempty API-key slot, including
            # when the external service does not require authentication.
            credentials["gateway_master_key"] = "no-upstream-auth"
    require(isinstance(credentials.get("upstream_api_key"), str) and bool(credentials["upstream_api_key"]),
            "model.upstream_key_required")
    require(isinstance(credentials.get("gateway_master_key"), str) and bool(credentials["gateway_master_key"]),
            "model.gateway_key_required")


def probe_document(config):
    prepare_config(config, fresh=False)
    gateway, model = config["connections"]["llm_gateway"], config["model"]
    if "runtime" in config:
        policy = copy.deepcopy(config["runtime"][POLICY]["model"])
    else:
        policy = tomllib.loads(configure.model_policy(model))["model"]
    policy.update(alias=gateway["OPENAI_MODEL"], protocol=gateway["SOCAI2_MODEL_PROTOCOL"],
                  schema_profile=gateway["SOCAI2_MODEL_SCHEMA_PROFILE"], context_tokens=model["context_tokens"])
    policy["tokenizer"].update(endpoint=model["tokenizer_url"], served_model=model["served_model"])
    return {
        "model": policy,
        "provider_environment": {
            "AISOC_LLM_API_BASE": model["api_base"],
            "AISOC_LLM_MODEL_DEEP": "openai/" + model["served_model"],
            "OPENAI_API_KEY": config["credentials"]["upstream_api_key"],
        },
        "gateway_environment": {
            "OPENAI_BASE_URL": gateway["OPENAI_BASE_URL"],
            "OPENAI_MODEL": gateway["OPENAI_MODEL"],
            "OPENAI_API_KEY": config["credentials"]["gateway_master_key"],
        },
        "request_timeout_seconds": gateway["request_timeout_seconds"],
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    c = json.loads(args.draft.read_text())
    (args.receipt / "model.json").write_text(json.dumps(probe_document(c)))
    (args.receipt / "model-mode").write_text(mode(c))
