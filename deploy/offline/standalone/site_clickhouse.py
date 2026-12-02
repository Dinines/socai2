"""Prepare one ClickHouse group; the host performs the native identity checks."""

import json
import os
import secrets
from pathlib import Path

from site_config import require
from site_render import lake_environment


def mode(config):
    lake = config["connections"]["clickhouse"]
    if "mode" not in lake:
        return "bundled" if (lake["host"], lake["port"]) == ("clickhouse", 9000) else "existing"
    require(lake["mode"] in ("bundled", "existing"), "clickhouse.mode")
    if lake["mode"] == "bundled":
        require((lake["host"], lake["port"]) == ("clickhouse", 9000), "clickhouse.bundled_endpoint")
    return lake["mode"]


def prepare_config(config, *, fresh):
    selected = mode(config)
    passwords = config["credentials"]["database_roles"]
    if fresh:
        # The native installer already requires distinct role names. Reject
        # an invalid fresh group before authenticating it, not at final save.
        require(len(set(config["roles"].values())) == len(config["roles"]),
                "clickhouse.distinct_role_names")
        password = passwords.get("lake_admin")
        if password is None and selected == "bundled":
            password = "Ch" + secrets.token_urlsafe(32)
        require(isinstance(password, str) and bool(password),
                "fresh_site.credentials.database_roles.lake_admin_required")
        passwords.update({role: password for role in ("lake_admin", "lake_reader", "lake_writer")})
    probe_document(config)


def probe_document(config):
    mode(config)
    rows = []
    for role in ("lake_reader", "lake_writer"):
        environment = lake_environment(config, role)
        require(all(isinstance(value, str) and bool(value) for key, value in environment.items()
                    if key != "CLICKHOUSE_PORT"),
                "clickhouse.connection_required")
        rows.append({"name": role.replace("_", "-"), "environment": environment})
    return rows


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    c = json.loads(args.draft.read_text())
    (args.receipt / "clickhouse.json").write_text(json.dumps(probe_document(c)))
    (args.receipt / "clickhouse-mode").write_text(mode(c))
