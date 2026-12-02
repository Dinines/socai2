"""File-only PostgreSQL group preparation; the host executes the native probe."""

import copy
import json
from pathlib import Path

from site_config import require
from site_render import TLS_ENV, pg_dsn


def mode(config):
    pg = config["connections"]["postgres"]
    selected = pg.get("mode")
    if "mode" not in pg:
        return "bundled" if (pg["host"], pg["port"]) == ("postgres", 5432) else "existing"
    require(selected in ("bundled", "existing"), "postgres.mode")
    if selected == "bundled":
        require((pg["host"], pg["port"]) == ("postgres", 5432), "postgres.bundled_endpoint")
    return selected


def probe_document(config, *, fresh):
    c = copy.deepcopy(config)
    mode(c)
    passwords = c["credentials"]["database_roles"]
    if fresh:
        password = passwords.get("owner")
        require(isinstance(password, str) and bool(password), "postgres.shared_password_required")
        passwords.update({key: password for key in ("owner", "reader", "writer", "ueba", "ueba_owner")})
    pg = c["connections"]["postgres"]
    if fresh:
        require(not any(pg.get("tls_environment", {}).values()),
                "postgres.fresh_client_certificates_require_prepared_site")
    rows = []
    for name, caller, roles in (
        ("pg-http", "http", (("DATABASE_URL", "reader", "database"), ("SOCAI2_CASE_DATABASE_URL", "writer", "database"))),
        ("pg-ueba", "ueba", (("DATABASE_URL", "ueba", "ueba_database"), ("UEBA_DATABASE_MIGRATION_URL", "ueba_owner", "ueba_database"))),
    ):
        env = dict(pg.get("tls_environment", {}).get(caller, {}))
        require(set(env) <= set(TLS_ENV), "postgres.tls_environment")
        env["PGSSLMODE"] = pg["options"]["sslmode"]
        for key, role, database in roles:
            env[key] = pg_dsn(c, role, c[database])
        rows.append({"name": name, "environment": env})
    return rows


def prepare(draft, directory, *, fresh):
    c = json.loads(Path(draft).read_text())
    directory = Path(directory)
    directory.mkdir(mode=0o700, exist_ok=True)
    rows = probe_document(c, fresh=fresh)
    path = directory / "postgres.json"
    path.write_text(json.dumps(rows))
    path.chmod(0o600)
    (directory / "mode").write_text(mode(c))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    prepare(args.draft, args.receipt, fresh=args.fresh)
