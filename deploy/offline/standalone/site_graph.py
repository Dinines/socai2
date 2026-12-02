"""Optional identity-graph profile; the application owns URI and driver validation."""

import copy
import math
import os
from pathlib import Path

import configure
import tomllib
from site_config import read_json, require, same

PROFILE = "dispatch-secrets/identity-graph.json"
CONTAINER_PROFILE = "/run/secrets/identity-graph.json"
ENV_KEYS = ("SOCAI2_SOURCE_GRAPH_ENABLED", "AISOC_IDENTITY_GRAPH_CONFIG_FILE")


def selection(config):
    connections = config.get("connections", {})
    require(isinstance(connections, dict), "graph.connections")
    if "graph" not in connections:
        return None
    group = connections["graph"]
    require(isinstance(group, dict) and set(group) == {"enabled", "profile"}, "graph.group")
    require(type(group["enabled"]) is bool, "graph.enabled")
    profile = group["profile"]
    require(profile is None or isinstance(profile, dict), "graph.profile")
    require(not group["enabled"] or profile is not None, "graph.profile_required")
    if profile is not None:
        fields = {"uri", "username", "password", "database"}
        require(set(profile) == fields, "graph.profile_fields")
        require(all(isinstance(profile[key], str) and bool(profile[key].strip()) for key in fields),
                "graph.profile_values")
    return group


def sync_runtime(config):
    if selection(config) is not None and "runtime" in config:
        for key in ENV_KEYS:
            config["runtime"]["dispatcher.env"].pop(key, None)


def collect_group(site, original, environment):
    group = selection(original)
    if group is None:
        return None
    same("graph.enabled_environment", environment.get(ENV_KEYS[0]), str(group["enabled"]).lower())
    same("graph.profile_environment", environment.get(ENV_KEYS[1]),
         CONTAINER_PROFILE if group["enabled"] else None)
    if group["profile"] is not None:
        require((site / PROFILE).stat().st_mode & 0o077 == 0, "graph.profile_private_file")
        same("graph.profile_file", read_json(site, PROFILE), group["profile"])
    return copy.deepcopy(group)


def write_probe(config, receipt):
    from site_update import json_bytes, private_write

    group = selection(config)
    state = "unmanaged" if group is None else "enabled" if group["enabled"] else "disabled"
    private_write(receipt / "graph-mode", state.encode())
    if state == "enabled":
        private_write(receipt / "graph.json", json_bytes({"profile_path": "/probe/identity-graph.json"}))
        private_write(receipt / "identity-graph.json", json_bytes(group["profile"]))
        from site_render import POLICY

        policy = config["runtime"][POLICY] if "runtime" in config else tomllib.loads(configure.model_policy(config["model"]))
        timeout = policy["query_transport"]["query_timeout_seconds"]
        require(type(timeout) in (int, float) and math.isfinite(timeout) and timeout > 0, "graph.query_timeout")
        private_write(receipt / "graph-timeout", str(timeout).encode())


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    write_probe(configure.load(args.draft), args.receipt)
