"""File-only checks over host Docker inventory; no Docker or network dispatch."""

import argparse
import json
import os
import re
from pathlib import Path

import configure
import tomllib
from site_config import read_json, require
from site_update import private_write


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def verify(site, source, receipt, fresh):
    project = read_json(source, "site.json")["project"]
    containers = rows(receipt / "containers.jsonl")
    volumes = rows(receipt / "volumes.jsonl")
    networks = rows(receipt / "networks.jsonl")
    declarations = (configure.HERE / "compose.yaml").read_text().split("\nvolumes:\n", 1)
    require(len(declarations) == 2, "ownership.compose_volumes")
    names = {project + "_" + name for name in re.findall(r"^  ([a-zA-Z0-9_-]+):", declarations[1], re.MULTILINE)}
    require(bool(names), "ownership.compose_volumes")
    resources = [r for r in volumes if r["Name"] in names or "com.docker.compose.project=" + project in (r.get("Labels") or "").split(",")]
    resources += [r for r in networks if r["Name"] == project + "_default" or "com.docker.compose.project=" + project in (r.get("Labels") or "").split(",")]
    if fresh:
        require(not containers and not resources, "ownership.project_already_exists")
        return
    owned = False
    marker = site / "receipts/site-ownership.json"
    if marker.exists():
        owner = json.loads(marker.read_bytes())
        require(owner == {"project": project, "site": str(site)}, "ownership.site_record_mismatch")
        owned = True
    # Legacy sites are bound by their original installer container identity and
    # caller bind mounts, not by a coincidentally equal Compose project name.
    profile = site / "database-install.toml"
    pg_ids = set()
    if profile.exists():
        saved = tomllib.loads(profile.read_text()).get("psql_argv", [])
        pg_ids = {str(value) for value in saved}
    for container in containers:
        labels = container["Config"].get("Labels") or {}
        require(labels.get("com.docker.compose.project") == project, "ownership.project_mismatch")
        origin = labels.get("org.socai2.site-directory")
        if origin is not None:
            require(origin == str(site), "ownership.container_site_mismatch")
            owned = True
        service = labels.get("com.docker.compose.service")
        if service == "postgres" and container["Id"] in pg_ids:
            owned = True
        for mount in container.get("Mounts", []):
            if mount.get("Type") != "bind":
                continue
            path = Path(mount["Source"])
            if path.is_relative_to(site):
                owned = True
            if mount.get("Destination") in ("/app/config", "/run/secrets/analysis-database-url", "/run/secrets/analysis-redis-url", "/ledger"):
                require(path.is_relative_to(site), "ownership.caller_mount_mismatch")
    require(owned or (not containers and not resources), "ownership.existing_project_unproven")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site", type=Path, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--project-only", action="store_true")
    p.add_argument("--place", action="store_true")
    a = p.parse_args()
    os.umask(0o077)
    if a.project_only:
        print(read_json(a.source, "site.json")["project"])
        return
    verify(a.site, a.source, a.receipt, a.fresh)
    if a.place:
        require(a.fresh and not a.site.exists(), "ownership.new_target_required")
        private_write(a.source / "receipts/site-ownership.json", (json.dumps({"project": read_json(a.source, "site.json")["project"], "site": str(a.site)}) + "\n").encode())
        a.source.rename(a.site)


if __name__ == "__main__":
    main()
