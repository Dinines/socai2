"""Local-only generation and explicit updates of standalone site files."""

import copy
import json
import os
import shutil
import tempfile
from pathlib import Path

from site_config import (
    APPLIED,
    SCHEMA_VERSION,
    SiteImportError,
    collect,
    read_json,
    require,
    same,
)
from site_render import FILES, capture_runtime, encode, read_file, render


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def private_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("wb") as stream:
        os.chmod(path, 0o600)
        stream.write(content)


def baseline_and_desired(site, desired=None):
    desired = copy.deepcopy(
        desired if desired is not None else read_json(site, "site.json")
    )
    same("schema_version", desired.get("schema_version"), SCHEMA_VERSION)
    if (site / APPLIED).exists():
        baseline = read_json(site, APPLIED)
    else:
        # Earlier U1 sites did not freeze a baseline. Accept their first upgrade
        # only while the unedited U1 master still matches the actual callers.
        legacy = read_json(site, "receipts/site-before-unified-config.json")
        baseline = collect(site, legacy)
        if "runtime" not in desired:
            same("first_update.requires_consistent_import", desired, baseline)
        baseline["runtime"] = capture_runtime(site, baseline)
        if "runtime" in desired:
            same("first_update.requires_consistent_import", desired, baseline)
        else:
            desired = copy.deepcopy(baseline)
    desired.setdefault("runtime", copy.deepcopy(baseline["runtime"]))
    desired["model"].setdefault(
        "extra_allowed_hosts", baseline["model"].get("extra_allowed_hosts", [])
    )
    same("project.requires_new_site", desired["project"], baseline["project"])
    same(
        "credentials.rotation_not_supported",
        desired["credentials"],
        baseline["credentials"],
    )
    return baseline, desired


def prepare_files(site, config, outputs, scratch):
    """Serialize and parse all candidate files before changing any installed file."""
    for name, values in outputs.items():
        private_write(scratch / name, encode(name, values))
        same("candidate.readback: " + name, read_file(scratch, name), values)
    checked = collect(scratch, config, expected_site=site)
    same("candidate.common_settings", checked, config)


def check_derived(site, baseline):
    for name, expected in render(baseline, site).items():
        if name.startswith("clickhouse-access/") and not (site / name).exists():
            continue
        same("derived_file_changed: " + name, read_file(site, name), expected)


def apply_configuration(site, desired=None):
    site = Path(site).resolve()
    try:
        baseline, config = baseline_and_desired(site, desired)
        check_derived(site, baseline)
        output = render(config, site)
        changed = [
            name
            for name in FILES
            if not (site / name).exists() or read_file(site, name) != output[name]
        ]
        documents = {"site.json": config, APPLIED: config}
        for name, document in documents.items():
            if not (site / name).exists() or read_json(site, name) != document:
                changed.append(name)
        if not changed:
            return []
        with tempfile.TemporaryDirectory(dir=site) as temp:
            scratch = Path(temp)
            prepare_files(site, config, output, scratch)
            for name, document in documents.items():
                private_write(scratch / name, json_bytes(document))
            # This is a simple before-image, not an automatic rollback/retry flow.
            backup = Path(
                tempfile.mkdtemp(prefix="configuration-update-", dir=site / "receipts")
            )
            private_write(backup / "applied-site-before.json", json_bytes(baseline))
            for name in changed:
                if (site / name).exists():
                    private_write(backup / name, (site / name).read_bytes())
            private_write(backup / "changed-files.json", json_bytes(changed))
            for name in changed:
                target = site / name
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                (scratch / name).replace(target)
        return changed
    except SiteImportError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        raise SiteImportError("site_config_invalid: configuration_structure") from None


def prepare_site(source, site, stage):
    """Fresh install only: create the initial secrets once, then use the same renderer."""
    import configure

    unified = source.get("schema_version") is not None
    if unified:
        same("schema_version", source["schema_version"], SCHEMA_VERSION)
        postgres = source["connections"]["postgres"]
        if (postgres["host"], postgres["port"]) == ("postgres", 5432):
            same("fresh_site.postgres.sslmode", postgres["options"]["sslmode"], "disable")
            require(
                not any(postgres["tls_environment"].values()),
                "fresh_site.postgres.tls_environment",
            )
        legacy = {
            k: copy.deepcopy(v)
            for k, v in source.items()
            if k not in {"schema_version", "connections", "credentials", "runtime"}
        }
        legacy["model"]["upstream_key_file"] = None
    else:
        legacy = copy.deepcopy(source)
    configure.prepare(
        legacy,
        site,
        stage,
        credentials=source.get("credentials") if unified else None,
        topics=source["connections"]["kafka"]["topics"] if unified else None,
    )
    config = collect(stage, configure.load(stage / "site.json"), expected_site=site)
    config["runtime"] = capture_runtime(stage, config)
    if unified:
        config["connections"] = copy.deepcopy(source["connections"])
        config["credentials"]["kafka"] = copy.deepcopy(source["credentials"]["kafka"])
        if "runtime" in source:
            config["runtime"] = copy.deepcopy(source["runtime"])
        config["model"]["extra_allowed_hosts"] = source["model"].get(
            "extra_allowed_hosts", []
        )
        # A freshly generated external TLS profile does not need the bundled
        # cleartext opt-in. Existing sites retain their own runtime unchanged.
        for name in ("http.env", "dispatcher.env"):
            config["runtime"][name]["AISOC_ALLOW_CLEARTEXT_DB"] = str(
                source["connections"]["postgres"]["options"]["sslmode"] == "disable"
            ).lower()
    output = render(config, site)
    with tempfile.TemporaryDirectory(dir=stage.parent) as temp:
        rendered = Path(temp)
        prepare_files(site, config, output, rendered)
        for name in FILES:
            # Do not reserialize unchanged templates (including comments).
            if not (stage / name).exists() or read_file(stage, name) != output[name]:
                (stage / name).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copyfile(rendered / name, stage / name)
                (stage / name).chmod(0o600)
    private_write(stage / "site.json", json_bytes(config))
    private_write(stage / APPLIED, json_bytes(config))


def require_bundled_initialization(site):
    """The existing initializer provisions Compose-owned dependencies only."""
    c = read_json(site, "site.json")
    if c.get("schema_version") is None:
        c = collect(site, c)
    else:
        baseline, c = baseline_and_desired(site)
        same("initialization.unapplied_configuration", c, baseline)
        check_derived(site, baseline)
    endpoints = c["connections"]
    same(
        "initialization.postgres_target",
        (endpoints["postgres"]["host"], endpoints["postgres"]["port"]),
        ("postgres", 5432),
    )
    same(
        "initialization.clickhouse_target",
        (endpoints["clickhouse"]["host"], endpoints["clickhouse"]["port"]),
        ("clickhouse", 9000),
    )
    same(
        "initialization.kafka_target",
        endpoints["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"],
        "kafka:9092",
    )
    return c
