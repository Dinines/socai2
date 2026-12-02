"""Read native configuration and write a non-secret, fixed probe plan. No networking."""

import argparse
import json
import os
import shlex
from pathlib import Path
from urllib.parse import urlsplit

import configure
from site_config import require
from site_render import POLICY
from site_update import (
    baseline_and_desired,
    check_derived,
    clickhouse_initialization_state,
    kafka_initialization_state,
    postgres_initialization_state,
    private_write,
)


def plan(site, stage):
    baseline, c = baseline_and_desired(site)
    require(baseline == c, "check.unapplied_configuration")
    check_derived(site, baseline)
    timeout = c["runtime"][POLICY]["query_transport"]["query_timeout_seconds"]
    require(type(timeout) in (int, float) and timeout > 0, "check.timeout")
    conns = c["connections"]

    from site_postgres import mode

    pg = "postgres" if mode(c) == "bundled" else "-"
    from site_redis import mode as redis_mode

    redis = "redis" if redis_mode(c) == "bundled" else "-"
    from site_clickhouse import mode as clickhouse_mode

    lake = "clickhouse" if clickhouse_mode(c) == "bundled" else "-"
    from site_kafka import mode as kafka_mode

    kafka = "kafka" if kafka_mode(c) == "bundled" else "-"
    from site_models import mode as gateway_mode

    gateway = "litellm" if gateway_mode(c) == "bundled" else "-"
    rows = [("policy", "dispatcher", "-", "no", timeout, "-")]
    if stage in ("configured", "storage", "services"):
        require(
            not (site / "receipts/initialization-start.json").exists()
            or (site / "receipts/initialized.json").is_file(),
            "check.initialization_incomplete",
        )
        pg_state = postgres_initialization_state(site, c)
        require(pg_state != "started", "check.postgres_initialization_incomplete")
        lake_state = clickhouse_initialization_state(site, c)
        require(lake_state != "started", "check.clickhouse_initialization_incomplete")
        kafka_state = kafka_initialization_state(site, c)
        require(kafka_state != "started", "check.kafka_initialization_incomplete")
        # A mixed site cannot obtain the all-bundled initializer's receipt.
        # Explicit checks use its real clients; first-install checks still wait.
        needs_initialization = "yes" if stage == "configured" or all(
            dependency != "-" for dependency in (pg, lake, kafka)
        ) else "no"
        pg_initialization = "no" if pg_state == "complete" else needs_initialization
        lake_initialization = "no" if lake_state == "complete" else needs_initialization
        kafka_initialization = "no" if kafka_state == "complete" else needs_initialization
        rows.extend((name, service, dep, initialization, timeout, "-") for name, service, dep, initialization in (
            ("pg-http", "investigation-http", pg, pg_initialization),
            ("pg-ueba", "ueba", pg, pg_initialization),
            ("redis-fusion", "fusion", redis, "no"),
            ("redis-dispatcher", "dispatcher", redis, "no"),
            ("lake-reader", "investigation-http", lake, lake_initialization),
            ("lake-writer", "fusion", lake, lake_initialization),
            ("kafka", "fusion", kafka, kafka_initialization),
        ))
    if stage in ("configured", "model", "services"):
        rows.extend((
            ("provider", "litellm", "-", "no", timeout, "-"),
            ("tokenizer", "dispatcher", "-", "no", timeout, "-"),
            ("gateway", "dispatcher", gateway, "no", timeout, "-"),
        ))
    from site_knowledge import selection

    knowledge = selection(c)
    if knowledge is not None and knowledge["enabled"] and stage in ("configured", "knowledge", "services"):
        rows.append(("knowledge", "dispatcher", "-", "no", timeout, "-"))
    from site_graph import selection as graph_selection

    graph = graph_selection(c)
    if graph is not None and graph["enabled"] and stage in ("configured", "graph", "services"):
        rows.append(("graph", "dispatcher", "-", "no", timeout, "-"))
    if stage == "services":
        rows.extend((
            ("http", "investigation-http", "investigation-http", "no", timeout, conns["investigation_http"]["base_url"].rstrip("/") + "/readyz"),
            ("workbench", "workbench", "workbench", "no", timeout, f"http://workbench:{conns['workbench']['port']}/viewer/"),
        ))
    for value in (c["model"]["api_base"], c["model"]["tokenizer_url"], conns["llm_gateway"]["OPENAI_BASE_URL"]):
        parsed = urlsplit(value)
        require(parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password, "check.model_url")
    require(all("\t" not in str(item) and "\n" not in str(item) for row in rows for item in row), "check.plan_fields")
    return c, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--stage", required=True, choices=("configured", "storage", "model", "knowledge", "graph", "services"))
    parser.add_argument("--check-compose", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    c, rows = plan(args.site, args.stage)
    if args.check_compose:
        composition = json.loads((args.receipt / "compose.json").read_bytes())
        expected = configure.load(configure.HERE.parent / "manifest.json")["images"]
        names = {row[1] for row in rows}
        for name in names:
            service = composition["services"][name]
            require(service["pull_policy"] == "never", "check.no_pull")
            require(service["image"] == expected[name]["tag"], "check.probe_image")
        require(composition["name"] == c["project"], "check.project")
    else:
        from site_kafka import compose_environment

        env = compose_environment(c, args.site, configure.HERE)
        private_write(args.receipt / "environment.sh", ("".join(f"export {key}={shlex.quote(env[key])}\n" for key in sorted(env))).encode())
        private_write(args.receipt / "checks-plan.tsv", ("".join("\t".join(map(str, row)) + "\n" for row in rows)).encode())


if __name__ == "__main__":
    main()
