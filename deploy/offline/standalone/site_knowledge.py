"""One optional native knowledge profile; application code validates its full schema."""

import copy
import json
import os
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import configure
from site_config import read_json, require, same

PROFILE = "config/knowledge-profile.json"
CONTAINER_PROFILE = "/app/" + PROFILE
ENV_KEYS = ("SOCAI2_SOURCE_KNOWLEDGE_ENABLED", "SOCAI2_KNOWLEDGE_PROFILE")


def selection(config):
    connections = config.get("connections", {})
    require(isinstance(connections, dict), "knowledge.connections")
    if "knowledge" not in connections:
        return None
    group = connections["knowledge"]
    require(isinstance(group, dict) and set(group) == {"enabled", "profile"}, "knowledge.group")
    require(type(group["enabled"]) is bool, "knowledge.enabled")
    profile = group["profile"]
    require(profile is None or isinstance(profile, dict), "knowledge.profile")
    require(not group["enabled"] or profile is not None, "knowledge.profile_required")
    if group["enabled"]:
        for component in ("embedding", "vector"):
            require(isinstance(profile.get(component), dict), "knowledge." + component)
            url = urlsplit(profile[component].get("url", ""))
            require(url.scheme in ("http", "https") and url.hostname and not url.username
                    and not url.password and not url.fragment and not url.query, "knowledge.endpoint")
        key = profile["vector"].get("api_key_file")
        if key is not None:
            require(isinstance(key, str), "knowledge.key_file")
            path = PurePosixPath(key)
            require(path.is_absolute() and path.is_relative_to("/app/config")
                    and ".." not in path.parts and path != PurePosixPath("/app/config"),
                    "knowledge.key_file_requires_app_config_mount")
    return group


def default_profile():
    """Reuse native retrieval defaults without inheriting a sample's service identity."""
    profile = configure.load(configure.LOCAL / "knowledge-profile.json")
    profile["embedding"].update(protocol="openai", url="", model="", dimension=0, options={})
    profile["vector"].update(url="", collection="", api_key_file=None)
    if profile.get("history") is not None:
        profile["history"]["sync_after_adopted_triage"] = False
    return profile


def sync_runtime(config):
    if selection(config) is not None and "runtime" in config:
        for key in ENV_KEYS:
            config["runtime"]["dispatcher.env"].pop(key, None)


def collect_group(site, original, environment):
    group = selection(original)
    if group is None:
        return None
    same("knowledge.enabled_environment", environment.get(ENV_KEYS[0]), str(group["enabled"]).lower())
    same("knowledge.profile_environment", environment.get(ENV_KEYS[1]),
         CONTAINER_PROFILE if group["enabled"] else None)
    if group["profile"] is not None:
        same("knowledge.profile_file", read_json(site, PROFILE), group["profile"])
    return copy.deepcopy(group)


def probe_document(config):
    group = selection(config)
    require(group is not None and group["enabled"], "knowledge.not_enabled")
    from site_render import required_hosts

    runtime = config.get("runtime", {}).get("dispatcher.env", {})
    return {
        "profile_path": "/probe/knowledge-profile.json",
        "environment": {
            "AISOC_AIRGAPPED": runtime.get("AISOC_AIRGAPPED", "true"),
            "AISOC_AIRGAP_ALLOWLIST": ",".join(dict.fromkeys([
                *required_hosts(config), *config["model"].get("extra_allowed_hosts", []),
            ])),
        },
    }


def write_probe(config, receipt):
    group = selection(config)
    state = "unmanaged" if group is None else "enabled" if group["enabled"] else "disabled"
    (receipt / "knowledge-mode").write_text(state)
    if state == "enabled":
        (receipt / "knowledge.json").write_text(json.dumps(probe_document(config)))
        (receipt / "knowledge-profile.json").write_text(json.dumps(group["profile"]))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    write_probe(configure.load(args.draft), args.receipt)
