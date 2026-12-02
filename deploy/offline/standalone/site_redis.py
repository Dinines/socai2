"""Prepare the Redis group without networking; the host runs the native PINGs."""

import json
import os
import secrets
from pathlib import Path

from site_config import require
from site_render import redis_url


def mode(config):
    r = config["connections"]["redis"]
    if "mode" not in r:
        return "bundled" if (r["host"], r["port"]) == ("redis", 6379) else "existing"
    require(r["mode"] in ("bundled", "existing"), "redis.mode")
    if r["mode"] == "bundled":
        require((r["host"], r["port"], r["scheme"], r["username"]) ==
                ("redis", 6379, "redis", ""), "redis.bundled_connection")
    return r["mode"]


def prepare_config(config, *, fresh):
    selected = mode(config)
    password = config["credentials"].get("redis_password")
    if fresh and password is None and selected == "bundled":
        password = secrets.token_urlsafe(32)
        config["credentials"]["redis_password"] = password
    require(isinstance(password, str) and bool(password), "redis.password_required")
    probe_document(config)


def probe_document(config):
    mode(config)
    databases = config["connections"]["redis"]["databases"]
    require(databases["fusion"] != databases["dispatcher"], "redis.separate_databases")
    return [{"name": "redis-" + caller, "url": redis_url(config, caller)}
            for caller in ("fusion", "dispatcher")]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    c = json.loads(args.draft.read_text())
    (args.receipt / "redis.json").write_text(json.dumps(probe_document(c)))
    (args.receipt / "redis-mode").write_text(mode(c))
