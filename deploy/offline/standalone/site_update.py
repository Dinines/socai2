"""Local-only generation and explicit updates of standalone site files."""

import copy
import json
import os
import runpy
import secrets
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
from site_render import (
    POLICY,
    capture_runtime,
    encode,
    read_file,
    render,
    sync_model_policy,
)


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
    from site_knowledge import sync_runtime

    old_knowledge = baseline["connections"].get("knowledge")
    knowledge = desired["connections"].get("knowledge")
    if old_knowledge is not None and knowledge is not None and not knowledge["enabled"] and knowledge["profile"] is None:
        knowledge["profile"] = copy.deepcopy(old_knowledge["profile"])
    sync_runtime(desired)
    from site_graph import sync_runtime as sync_graph_runtime

    old_graph = baseline["connections"].get("graph")
    graph = desired["connections"].get("graph")
    if old_graph is not None and graph is not None and not graph["enabled"] and graph["profile"] is None:
        graph["profile"] = copy.deepcopy(old_graph["profile"])
    sync_graph_runtime(desired)
    sync_model_policy(desired)
    return baseline, desired


def validate_candidate_policy(scratch):
    """Use this media's native validator before any generated file is installed."""
    import configure

    source = configure.DEPLOY.parent / "services/api/app/socai2/runtime_policy.py"
    try:
        validator = runpy.run_path(str(source))["load_policy"]
    except (OSError, ImportError, SyntaxError, KeyError):
        raise SiteImportError("site_config_invalid: policy.native_source_unavailable") from None
    try:
        validator(scratch / POLICY)
    except OSError:
        # Profiles are resolved next to the fixed source, never from another install.
        raise SiteImportError("site_config_invalid: policy.native_source_unavailable") from None
    except (ValueError, TypeError, KeyError):
        raise SiteImportError("site_config_invalid: policy.native_validation_failed") from None


def prepare_files(site, config, outputs, scratch):
    """Serialize and parse all candidate files before changing any installed file."""
    for name, values in outputs.items():
        private_write(scratch / name, encode(name, values))
        same("candidate.readback: " + name, read_file(scratch, name), values)
    validate_candidate_policy(scratch)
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
            for name in output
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

    credentials = copy.deepcopy(source.get("credentials", {}))
    if source.get("schema_version") is not None:
        from site_redis import prepare_config

        redis_source = copy.deepcopy(source)
        redis_source["credentials"] = credentials
        prepare_config(redis_source, fresh=True)
    passwords = credentials.setdefault("database_roles", {})
    shared_password = passwords.get("owner")
    require(
        isinstance(shared_password, str) and bool(shared_password),
        "fresh_site.credentials.database_roles.owner_required",
    )
    # New sites have one PG password input; saved sites keep their original
    # per-role values through import/apply, which do not call this function.
    passwords.update(
        {role: shared_password for role in ("owner", "reader", "writer", "ueba_owner", "ueba")}
    )
    unified = source.get("schema_version") is not None
    if unified:
        from site_clickhouse import prepare_config as prepare_clickhouse
        from site_kafka import prepare_config as prepare_kafka
        from site_models import prepare_config as prepare_models

        prepare_kafka(source, fresh=True)
        lake_source = copy.deepcopy(source)
        lake_source["credentials"] = credentials
        prepare_clickhouse(lake_source, fresh=True)
        model_source = copy.deepcopy(source)
        model_source["credentials"] = credentials
        prepare_models(model_source, fresh=True)
    else:
        lake_password = passwords.get("lake_admin")
        if lake_password is None:
            lake_password = "Ch" + secrets.token_urlsafe(32)
        require(isinstance(lake_password, str) and bool(lake_password),
                "fresh_site.credentials.database_roles.lake_admin_required")
        passwords.update({role: lake_password for role in ("lake_admin", "lake_reader", "lake_writer")})
    if unified:
        same("schema_version", source["schema_version"], SCHEMA_VERSION)
        from site_postgres import mode

        postgres = source["connections"]["postgres"]
        if mode(source) == "bundled":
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
        legacy.pop("credentials", None)
    configure.prepare(
        legacy,
        site,
        stage,
        credentials=credentials,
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
    from site_knowledge import sync_runtime

    sync_runtime(config)
    from site_graph import sync_runtime as sync_graph_runtime

    sync_graph_runtime(config)
    sync_model_policy(config)
    output = render(config, site)
    with tempfile.TemporaryDirectory(dir=stage.parent) as temp:
        rendered = Path(temp)
        prepare_files(site, config, output, rendered)
        for name in output:
            # Do not reserialize unchanged templates (including comments).
            if not (stage / name).exists() or read_file(stage, name) != output[name]:
                (stage / name).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copyfile(rendered / name, stage / name)
                (stage / name).chmod(0o600)
    private_write(stage / "site.json", json_bytes(config))
    private_write(stage / APPLIED, json_bytes(config))


POSTGRES_START = "receipts/postgres-initialization-start.json"
POSTGRES_COMPLETE = "receipts/postgres-initialized.json"
CLICKHOUSE_START = "receipts/clickhouse-initialization-start.json"
CLICKHOUSE_COMPLETE = "receipts/clickhouse-initialized.json"
KAFKA_START = "receipts/kafka-initialization-start.json"
KAFKA_COMPLETE = "receipts/kafka-initialized.json"


def postgres_initialization_target(site, config):
    return {
        "project": config["project"],
        "site": str(site.resolve()),
        "database": config["database"],
        "ueba_database": config["ueba_database"],
    }


def postgres_initialization_state(site, config):
    """A component receipt can certify only the exact PostgreSQL target."""
    start, complete = site / POSTGRES_START, site / POSTGRES_COMPLETE
    if not start.exists() and not complete.exists():
        return "absent"
    require(start.is_file(), "initialization.postgres_start_missing")
    expected = postgres_initialization_target(site, config)
    same("initialization.postgres_target_changed", read_json(site, POSTGRES_START), expected)
    if not complete.exists():
        return "started"
    same("initialization.postgres_target_changed", read_json(site, POSTGRES_COMPLETE), expected)
    return "complete"


def clickhouse_initialization_target(site, config):
    return {
        "project": config["project"],
        "site": str(site.resolve()),
        "lake_database": config["lake_database"],
        "lake_reader": config["roles"]["lake_reader"],
        "lake_writer": config["roles"]["lake_writer"],
    }


def clickhouse_initialization_state(site, config):
    """Only the selected lake and its original application names are covered."""
    start, complete = site / CLICKHOUSE_START, site / CLICKHOUSE_COMPLETE
    if not start.exists() and not complete.exists():
        return "absent"
    require(start.is_file(), "initialization.clickhouse_start_missing")
    expected = clickhouse_initialization_target(site, config)
    same("initialization.clickhouse_target_changed", read_json(site, CLICKHOUSE_START), expected)
    if not complete.exists():
        return "started"
    same("initialization.clickhouse_target_changed", read_json(site, CLICKHOUSE_COMPLETE), expected)
    return "complete"


def kafka_initialization_target(site, config):
    kafka = config["connections"]["kafka"]
    return {
        "project": config["project"],
        "site": str(site.resolve()),
        "broker": kafka["transport"]["KAFKA_BOOTSTRAP_SERVERS"],
        "topics": dict(kafka["topics"]),
    }


def kafka_initialization_state(site, config):
    """Creation receipts cover these names, not broker health or connectivity."""
    start, complete = site / KAFKA_START, site / KAFKA_COMPLETE
    if not start.exists() and not complete.exists():
        return "absent"
    require(start.is_file(), "initialization.kafka_start_missing")
    expected = kafka_initialization_target(site, config)
    same("initialization.kafka_target_changed", read_json(site, KAFKA_START), expected)
    if not complete.exists():
        return "started"
    same("initialization.kafka_target_changed", read_json(site, KAFKA_COMPLETE), expected)
    return "complete"


def require_bundled_initialization(site, *, component="all"):
    """The existing initializer provisions Compose-owned dependencies only."""
    c = read_json(site, "site.json")
    if c.get("schema_version") is None:
        c = collect(site, c)
    else:
        baseline, c = baseline_and_desired(site)
        same("initialization.unapplied_configuration", c, baseline)
        check_derived(site, baseline)
    require(component in ("all", "postgres", "clickhouse", "kafka"), "initialization.component")
    from site_clickhouse import mode as clickhouse_mode
    from site_kafka import mode as kafka_mode
    from site_postgres import mode

    selections = (
        ("postgres", mode, POSTGRES_START, POSTGRES_COMPLETE, postgres_initialization_state),
        ("clickhouse", clickhouse_mode, CLICKHOUSE_START, CLICKHOUSE_COMPLETE, clickhouse_initialization_state),
        ("kafka", kafka_mode, KAFKA_START, KAFKA_COMPLETE, kafka_initialization_state),
    )
    endpoints = c["connections"]
    if component != "all":
        for name, _mode, _start, _complete, state in selections:
            if name == component:
                # prepare rejects repeat starts; profile/finish need their own start.
                continue
            status = state(site, c)
            require(status != "started", "initialization." + name + "_component_exists")
            if status == "complete":
                require(endpoints[name].get("mode") == "bundled",
                        "initialization." + name + "_component_exists")
        for name, selected_mode, _start, _complete, _state in selections:
            require(endpoints[name].get("mode") in ("bundled", "existing"),
                    "initialization." + name + "_explicit_mode")
            # Native mode validation checks every bundled internal endpoint.
            selected_mode(c)
        same("initialization." + component + "_mode", endpoints[component]["mode"], "bundled")
        require(any(endpoints[name]["mode"] == "existing" for name, *_ in selections),
                "initialization.component_requires_mixed_site")
        return c

    # The original all-internal entry never resumes per-component installations.
    for name, _mode, start, complete, _state in selections:
        require(not (site / start).exists() and not (site / complete).exists(),
                "initialization." + name + "_component_exists")
    same("initialization.postgres_mode", mode(c), "bundled")
    same("initialization.clickhouse_mode", clickhouse_mode(c), "bundled")
    same("initialization.kafka_mode", kafka_mode(c), "bundled")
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
