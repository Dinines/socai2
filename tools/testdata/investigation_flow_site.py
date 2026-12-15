"""Disposable infrastructure only for test_investigation_flow. No external DSNs."""

from __future__ import annotations

import base64
import json
import os
import secrets
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy/local-investigation"
LABEL = "org.socai2.isolated-investigation"


def save(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, default=str)


def docker(*args, data=None, env=None):
    return (
        subprocess.run(
            ["docker", *args],
            input=data,
            capture_output=True,
            check=True,
            timeout=100,
            env=dict(os.environ, **(env or {})),
        )
        .stdout.decode()
        .strip()
    )


def inventory():
    return {
        kind: sorted(docker(kind, "ls", "--no-trunc", "-q", *flags).splitlines())
        for kind, flags in (("container", ["-a"]), ("network", []))
    }


def port(host):
    with socket.socket() as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def broker(c, forward, host):
    internal, control = c["internal"], c["controller"]
    return {
        "CLUSTER_ID": base64.urlsafe_b64encode(uuid4().bytes).decode().rstrip("="),
        "KAFKA_NODE_ID": "1",
        "KAFKA_PROCESS_ROLES": "broker,controller",
        "KAFKA_CONTROLLER_QUORUM_VOTERS": f"1@localhost:{control}",
        "KAFKA_CONTROLLER_LISTENER_NAMES": "CONTROLLER",
        "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": "CONTROLLER:PLAINTEXT,OUTSIDE:PLAINTEXT,INSIDE:PLAINTEXT",
        "KAFKA_LISTENERS": f"CONTROLLER://:{control},INSIDE://:{internal},OUTSIDE://:{c['port']}",
        "KAFKA_ADVERTISED_LISTENERS": f"INSIDE://localhost:{internal},OUTSIDE://{host}:{forward}",
        "KAFKA_INTER_BROKER_LISTENER_NAME": "INSIDE",
        "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": "1",
        "KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR": "1",
        "KAFKA_TRANSACTION_STATE_LOG_MIN_ISR": "1",
        "KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS": "0",
        "KAFKA_NUM_PARTITIONS": "1",
        "KAFKA_AUTO_CREATE_TOPICS_ENABLE": "false",
        "KAFKA_CONFLUENT_SUPPORT_METRICS_ENABLE": "false",
        "KAFKA_CONFLUENT_TELEMETRY_ENABLED": "false",
        "KAFKA_HEAP_OPTS": c["heap"],
        "KAFKA_LOG_DIRS": "/tmp/logs",
    }


def provision(cid, db, timeout):
    """Fresh PG only. V1 includes 123–126. Use the same database guards as upgrades."""

    def psql(script):
        return docker(
            "exec",
            "-i",
            cid,
            "psql",
            "-X",
            "-w",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            db,
            "-d",
            db,
            data=script,
        )

    deadline = time.monotonic() + timeout
    while True:
        try:
            docker(
                "exec", cid, "pg_isready", "-q", "-h", "127.0.0.1", "-U", db, "-d", db
            )
            break
        except subprocess.CalledProcessError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)
    assert (
        psql(
            f"SELECT current_database()='{db}' AND to_regnamespace('socai2') IS NULL;".encode()
        )
        == "t"
    )
    psql((ROOT / "deploy/database/init_socai2_v1.sql").read_bytes())
    for n in range(127, 138):
        (target,) = (ROOT / "services/api/migrations").glob(f"{n}_socai2_*.sql")
        guards = f"BEGIN; SET LOCAL socai2.cleanup.expected_database='{db}'; SET LOCAL socai2.migration.expected_database='{db}';\n"
        psql(guards.encode() + target.read_bytes() + b"\nCOMMIT;\n")
    assert (
        psql(
            b"SELECT count(*) FROM public.aisoc_schema_migrations WHERE name ~ '^1(2[3-9]|3[0-7])_socai2_';"
        )
        == "15"
    )


def owned(kind, name, token):
    info = json.loads(docker(kind, "inspect", name))[0]
    data = info["Config"] if kind == "container" else info
    assert data["Labels"][LABEL] == token
    return info


@contextmanager
def local_site(output, cfg):
    if not __debug__ or os.environ.get("DOCKER_HOST") or cfg["host"] != "127.0.0.1":
        raise RuntimeError(
            "Only a local Docker context, active assertions and IPv4 loopback are allowed"
        )
    assert docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).startswith("unix:")
    token = uuid4().hex
    db = "flow_" + token[:12]
    label = f"{LABEL}={token}"
    host = cfg["host"]
    password = secrets.token_hex(24)
    before = inventory()
    save(output / "before.json", before)
    images = {
        k: docker("image", "inspect", "--format", "{{.Id}}", cfg[k]["image"])
        for k in ("kafka", "redis", "postgres")
    }
    ports = {k: port(host) for k in images}
    assert len(set(ports.values())) == len(ports)
    names = {k: db + "-" + k for k in images}
    nets = {"pg": db + "-pg", "transport": db + "-ingress"}
    save(
        output / "ownership.json",
        {
            "label": label,
            "images": images,
            "names": names,
            "ports": ports,
            "networks": nets,
        },
    )
    netids, cids = {}, {}
    try:
        for key, name in nets.items():
            netids[key] = docker("network", "create", "--label", label, name)
            save(output / f"network-{key}.json", netids[key])
        for key, image in images.items():
            net = nets["pg" if key == "postgres" else "transport"]
            args, env, cmd = [], {}, []
            if key == "postgres":
                env.update(POSTGRES_USER=db, POSTGRES_DB=db, POSTGRES_PASSWORD=password)
                args.extend(["--tmpfs", "/var/lib/postgresql/data"])
            elif key == "redis":
                cmd = [
                    "redis-server",
                    "--port",
                    str(cfg[key]["port"]),
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                ]
            else:
                env = broker(cfg[key], ports[key], host)
            for var in env:
                args.extend(["--env", var])
            publish = f"{host}:{ports[key]}:{cfg[key]['port']}"
            cid = docker(
                "run",
                "--pull",
                "never",
                "--detach",
                "--rm",
                "--name",
                names[key],
                "--network",
                net,
                "--label",
                label,
                "--publish",
                publish,
                *args,
                image,
                *cmd,
                env=env,
            )
            cids[key] = cid
            save(output / f"container-{key}.json", cid)
            info = owned("container", cid, token)
            assert info["Image"] == image and info["HostConfig"]["AutoRemove"]
            assert (
                info["HostConfig"]["NetworkMode"] == net
                and not info["HostConfig"]["Binds"]
            )
            assert (
                docker("port", cid, str(cfg[key]["port"]) + "/tcp")
                == f"{host}:{ports[key]}"
            )
        provision(cids["postgres"], db, cfg["ready_seconds"])
        deadline = time.monotonic() + cfg["ready_seconds"]
        for key in ("redis", "kafka"):
            while True:
                try:
                    with socket.create_connection((host, ports[key]), timeout=1):
                        break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.5)
        yield {
            "pg": {
                "username": db,
                "database": db,
                "host": host,
                "port": ports["postgres"],
                "password": password,
            },
            "ports": ports,
            "run": token,
            "cfg": cfg,
            "output": str(output),
        }
    finally:
        # Check label, exact identity and current membership. Never remove unrelated objects.
        for key, cid in cids.items():
            if cid in inventory()["container"]:
                assert owned("container", cid, token)["Image"] == images[key]
                docker("stop", cid)
        for nid in netids.values():
            if nid in inventory()["network"]:
                assert not owned("network", nid, token)["Containers"]
                docker("network", "rm", nid)
        after = inventory()
        save(output / "after.json", after)
        for kind, ids in (("container", cids), ("network", netids)):
            assert not set(ids.values()).intersection(after[kind])
            assert not docker(kind, "ls", "-q", "--filter", "label=" + label)
        print("P07 CLEANUP", len(cids), len(netids), int(before == after), flush=True)
