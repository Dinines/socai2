"""File-only Kafka group and ordered Compose selection for the host entry points."""

import ipaddress
import json
import os
import re
import shlex
from pathlib import Path
from urllib.parse import urlsplit

from site_config import KAFKA_AUTH, KAFKA_TRANSPORT, read_env, require, same
from site_render import _port

PUBLIC_ENV = ("KAFKA_PUBLIC_BIND_ADDRESS", "KAFKA_PUBLIC_PORT", "KAFKA_PUBLIC_ADVERTISED_HOST")
TOPICS = {
    "alerts.raw": "KAFKA_TOPIC_ALERTS_RAW",
    "alerts.fused": "KAFKA_TOPIC_ALERTS_FUSED",
    "raw_events": "KAFKA_TOPIC_RAW_EVENTS",
    "ueba.anomalies": "KAFKA_TOPIC_UEBA_ANOMALIES",
}


def mode(config):
    kafka = config["connections"]["kafka"]
    if "mode" not in kafka:
        return "bundled" if kafka["transport"]["KAFKA_BOOTSTRAP_SERVERS"] == "kafka:9092" else "existing"
    require(kafka["mode"] in ("bundled", "existing"), "kafka.mode")
    if kafka["mode"] == "bundled":
        require(kafka["transport"]["KAFKA_BOOTSTRAP_SERVERS"] == "kafka:9092", "kafka.bundled_endpoint")
    return kafka["mode"]


def public_listener(config):
    kafka = config["connections"]["kafka"]
    listener = kafka.get("public_listener")
    if listener is None:
        return None
    require(kafka.get("mode") == "bundled", "kafka.public_listener_requires_bundled")
    require(isinstance(listener, dict) and set(listener) == {"bind_address", "port", "advertised_host"},
            "kafka.public_listener_fields")
    ipaddress.ip_address(listener["bind_address"])
    _port(listener["port"])
    require(listener["port"] not in (config["http_port"], config["workbench_port"]), "kafka.public_port_conflict")
    host = listener["advertised_host"]
    require(isinstance(host, str) and bool(host), "kafka.advertised_host_required")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        require(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?", host) is not None
                and host.lower() != "kafka", "kafka.advertised_host_invalid")
    else:
        require(not address.is_unspecified and not address.is_multicast, "kafka.advertised_host_invalid")
    return listener


def public_environment(config):
    listener = public_listener(config)
    if listener is None:
        return {}
    host = listener["advertised_host"]
    return dict(zip(PUBLIC_ENV, (listener["bind_address"], str(listener["port"]),
                                 "[" + host + "]" if ":" in host else host)))


def prepare_config(config, *, fresh):
    kafka = config["connections"]["kafka"]
    selected = mode(config)
    transport = kafka["transport"]
    credentials = config["credentials"]["kafka"]
    require(set(transport) <= set(KAFKA_TRANSPORT) and set(credentials) <= set(KAFKA_AUTH), "kafka.fields")
    protocol = transport["KAFKA_SECURITY_PROTOCOL"]
    require(protocol in ("PLAINTEXT", "SSL", "SASL_PLAINTEXT", "SASL_SSL"), "kafka.protocol")
    if fresh:
        require(protocol == "PLAINTEXT" and not credentials, "kafka.new_site_no_auth")
    bootstrap = transport["KAFKA_BOOTSTRAP_SERVERS"]
    require(isinstance(bootstrap, str) and bool(bootstrap), "kafka.bootstrap_required")
    for endpoint in bootstrap.split(","):
        parsed = urlsplit("//" + endpoint.strip())
        require(bool(parsed.hostname) and not parsed.username and not parsed.password
                and not parsed.path and not parsed.query and not parsed.fragment, "kafka.bootstrap_invalid")
        _port(parsed.port)
    if protocol.startswith("SASL"):
        require(all(isinstance(credentials.get(key), str) and credentials[key] for key in KAFKA_AUTH),
                "kafka.authentication_required")
        require(bool(transport.get("KAFKA_SASL_MECHANISM")), "kafka.sasl_mechanism_required")
    if selected == "bundled":
        if fresh or "mode" in kafka or kafka.get("public_listener") is not None:
            require(protocol == "PLAINTEXT" and not credentials, "kafka.bundled_transport")
        if fresh and "mode" in kafka:
            require(public_listener(config) is not None, "kafka.public_listener_required")
    public_listener(config)
    require(set(kafka["topics"]) == set(TOPICS), "kafka.topics")
    names = list(kafka["topics"].values())
    require(all(isinstance(v, str) and v not in (".", "..")
                and re.fullmatch(r"[a-zA-Z0-9._-]{1,249}", v) for v in names)
            and len(set(names)) == len(names), "kafka.topic_names")
    require(set(kafka["groups"]) == {"fusion", "ueba"}
            and all(isinstance(v, str) and bool(v.strip()) for v in kafka["groups"].values()), "kafka.groups")


def probe_document(config):
    prepare_config(config, fresh=False)
    kafka = config["connections"]["kafka"]
    return {**kafka["transport"], **config["credentials"]["kafka"],
            **{variable: kafka["topics"][key] for key, variable in TOPICS.items()}}


def compose_files(config, here):
    here = Path(here).resolve()
    files = [here / "compose.yaml"]
    if public_listener(config) is not None:
        files.append(here / "compose.kafka-public.yaml")
    require(all(path.is_file() for path in files), "kafka.compose_file_missing")
    return files


def compose_environment(config, site, here):
    env = read_env(Path(site), "compose.env")
    expected = public_environment(config)
    same("kafka.public_compose_values", {key: env[key] for key in PUBLIC_ENV if key in env}, expected)
    files = compose_files(config, here)
    keys = set().union(*(set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", path.read_text())) for path in files))
    require(keys <= env.keys(), "kafka.compose_inputs")
    return {**{key: env[key] for key in keys},
            "SOCAI2_KAFKA_COMPOSE_OVERRIDE": str(files[1]) if len(files) == 2 else ""}


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--draft", type=Path)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--site", type=Path)
    p.add_argument("--compose-environment", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    if args.compose_environment:
        from site_update import baseline_and_desired, check_derived

        require(args.site is not None, "kafka.site_required")
        baseline, c = baseline_and_desired(args.site)
        same("kafka.unapplied_configuration", baseline, c)
        check_derived(args.site, baseline)
        for key, value in sorted(compose_environment(c, args.site, Path(__file__).parent).items()):
            print(f"export {key}={shlex.quote(value)}")
    else:
        require(args.draft is not None and args.receipt is not None, "kafka.draft_receipt_required")
        c = json.loads(args.draft.read_text())
        (args.receipt / "kafka.json").write_text(json.dumps(probe_document(c)))
        (args.receipt / "kafka-mode").write_text(mode(c))
