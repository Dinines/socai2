"""One isolated local Kafka listener check. Execute only after source review.

No messages, consumer groups, business services, remote hosts, or downloads.
All runtime output stays in the new private batch. Failure retains the project.
"""

import argparse
import asyncio
import contextlib
import hashlib
import importlib.util
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

import tomllib

REPOSITORY = Path(__file__).resolve().parents[4]
STANDALONE = Path("deploy/offline/standalone")
SOURCE_FILES = (
    "deploy/offline/images-socai2.toml",
    "deploy/local-investigation/analysis-aic-dispatch.example.json",
    "deploy/local-investigation/analysis-aic-executors.example.json",
    "deploy/local-investigation/investigation-policy-case-v1.toml",
    "deploy/local-investigation/case-allocation.json",
    "deploy/local-investigation/analysis-tasks.json",
    "deploy/local-investigation/subject-risk.json",
    "deploy/local-investigation/operational-logging.example.json",
    "deploy/local-investigation/clickhouse-local.xml",
    "deploy/http-service/run-records.json",
    "deploy/aisoc21/litellm.config.yaml",
    "deploy/aisoc21/lake-storage-3b/storage.example.json",
    "deploy/aisoc21/lake-query-3f/query.example.json",
    "deploy/investigation-test/read-only.example.json",
    "deploy/investigation-test/upstream.example.json",
    "deploy/investigation-test/viewer.example.json",
    # Only copied by the site renderer; no HTTP/workbench service is started.
    "deploy/aisoc21/c173-release-20261121-04/contract/openapi.json",
    "services/api/app/__init__.py",
    "services/api/app/core/__init__.py",
    "services/api/app/core/kafka_security.py",
)


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


class Check:
    def __init__(self, batch, context, timeout):
        self.batch, self.timeout = batch, timeout
        self.context = context
        self.docker = ["docker", "--context", context]
        self.environment = dict(os.environ)
        for key in (
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "COMPOSE_FILE",
            "COMPOSE_PROFILES",
        ):
            self.environment.pop(key, None)
        self.rows = []
        self.stage = "preflight"
        self.cleaned = False

    def command(self, args, *, timeout=None):
        number = len(list(self.batch.glob("command-*.stdout"))) + 1
        target = self.batch / f"command-{number:03d}"
        save(target.with_suffix(".argv.json"), [str(v) for v in args])
        with (
            target.with_suffix(".stdout").open("wb") as out,
            target.with_suffix(".stderr").open("wb") as err,
        ):
            result = subprocess.run(
                args,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                env=self.environment,
                timeout=timeout or self.timeout,
                check=False,
            )
        if result.returncode:
            raise subprocess.CalledProcessError(result.returncode, args)
        return target.with_suffix(".stdout").read_text()

    def step(self, name, action):
        self.stage = name
        action()
        self.rows.append(
            {"stage": name, "passed": True, "reason_code": "passed", "error_type": None}
        )

    def inventory(self):
        return {
            kind: self.command(
                [
                    *self.docker,
                    kind,
                    "ls",
                    "--filter",
                    "label=com.docker.compose.project=" + self.project,
                    "-q",
                    *(["-a"] if kind == "container" else []),
                ]
            ).split()
            for kind in ("container", "volume", "network")
        }

    def freeze_and_configure(self):
        if (
            shutil.which("docker") is None
            or importlib.util.find_spec("aiokafka") is None
        ):
            raise RuntimeError("local_tools_missing")
        source = self.batch / "source"
        paths = [Path(value) for value in SOURCE_FILES]
        paths += [
            p.relative_to(REPOSITORY)
            for p in (REPOSITORY / STANDALONE).iterdir()
            if p.is_file() and p.suffix in (".py", ".json", ".yaml", ".sh", ".env")
        ]
        paths.append(Path(__file__).resolve().relative_to(REPOSITORY))
        hashes = {}
        for relative in paths:
            data = (REPOSITORY / relative).read_bytes()
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            hashes[relative.as_posix()] = hashlib.sha256(data).hexdigest()
        save(self.batch / "source.sha256.json", hashes)
        save(
            self.batch / "source-baseline.json",
            {
                "git_head": self.command(
                    ["git", "-C", str(REPOSITORY), "rev-parse", "HEAD"]
                ).strip(),
                "selection": "working-tree bytes frozen by source.sha256.json",
            },
        )
        self.media = self.batch / "media/deployment"
        self.media.mkdir(parents=True)
        for path in (source / STANDALONE).iterdir():
            shutil.copyfile(path, self.media / path.name)
        shutil.copytree(
            source / "deploy",
            self.media / "source/deploy",
            ignore=shutil.ignore_patterns("offline"),
        )
        shutil.copyfile(source / SOURCE_FILES[-4], self.media / "openapi.json")
        sys.path[:0] = [str(self.media), str(source / "services/api")]
        import configure
        from site_kafka import compose_environment, compose_files, probe_document
        from site_update import prepare_site

        definitions = tomllib.loads((source / SOURCE_FILES[0]).read_text())
        self.images = {
            key: definitions["infrastructure"][key] for key in ("zookeeper", "kafka")
        }
        images = {**definitions["infrastructure"], **definitions["vendor"]}
        # These unstarted services need syntactically valid Compose references.
        # They deliberately select unavailable names and must never be started.
        for role in ("investigation-http", "dispatcher", "fusion", "ueba", "workbench"):
            images[role] = "socai2-validation-not-started/" + role + ":never"
        save(
            self.media.parent / "manifest.json",
            {
                "platform": definitions["platform"],
                "images": {role: {"tag": value} for role, value in images.items()},
            },
        )
        self.site = self.batch / "site"
        self.site.mkdir()
        config = configure.load(self.media / "site.example.json")
        self.project = "lyc-kafka-" + secrets.token_hex(6)
        config["project"] = self.project
        config["credentials"]["database_roles"]["owner"] = secrets.token_urlsafe(24)
        kafka = config["connections"]["kafka"]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        kafka["public_listener"] = {
            "bind_address": "127.0.0.1",
            "advertised_host": "127.0.0.1",
            "port": self.port,
        }
        kafka["topics"] = {key: self.project + "." + key for key in kafka["topics"]}
        kafka["groups"] = {key: self.project + "-" + key for key in kafka["groups"]}
        prepare_site(config, self.site, self.site)
        current = configure.load(self.site / "site.json")
        self.environment.update(compose_environment(current, self.site, self.media))
        self.compose = [
            *self.docker,
            "compose",
            "--env-file",
            str(self.site / "compose.env"),
            *(
                value
                for path in compose_files(current, self.media)
                for value in ("-f", str(path))
            ),
        ]
        self.topics = list(current["connections"]["kafka"]["topics"].values())
        probe = probe_document(current)
        probe["KAFKA_BOOTSTRAP_SERVERS"] = f"127.0.0.1:{self.port}"
        self.probe = self.batch / "publisher-probe.json"
        save(self.probe, probe)
        save(
            self.batch / "project.json",
            {"project": self.project, "site": str(self.site), "port": self.port},
        )

    def preflight(self):
        context = json.loads(
            self.command([*self.docker, "context", "inspect", self.context])
        )
        if len(context) != 1 or not context[0]["Endpoints"]["docker"][
            "Host"
        ].startswith("unix://"):
            raise RuntimeError("local_unix_docker_required")
        self.command([*self.docker, "compose", "version"])
        for reference in self.images.values():
            actual = json.loads(
                self.command(
                    [
                        *self.docker,
                        "image",
                        "inspect",
                        reference,
                        "--format",
                        "{{json .Architecture}}",
                    ]
                )
            )
            if actual != "amd64":
                raise RuntimeError("cached_amd64_image_required")
        if any(self.inventory().values()):
            raise RuntimeError("project_already_exists")
        self.command([*self.compose, "config", "--quiet"])

    def ready(self):
        deadline = time.monotonic() + self.timeout
        while True:
            states = []
            for service in ("zookeeper", "kafka"):
                ids = self.command([*self.compose, "ps", "-a", "-q", service]).split()
                if len(ids) != 1:
                    raise RuntimeError("single_container_required")
                state = json.loads(
                    self.command(
                        [*self.docker, "inspect", ids[0], "--format", "{{json .State}}"]
                    )
                )
                if (
                    state["Status"] != "running"
                    or state.get("Health", {}).get("Status") == "unhealthy"
                ):
                    raise RuntimeError("container_start_failed")
                states.append(state.get("Health", {}).get("Status"))
            if states == ["healthy", "healthy"]:
                return
            if time.monotonic() >= deadline:
                raise TimeoutError("startup_readiness_timeout")
            time.sleep(2)  # Startup readiness only; no retry of a failed probe.

    def native_probe(self):
        from site_probe import run

        run("kafka-group", self.timeout, str(self.probe), "storage")

        async def advertised():
            from aiokafka.admin import AIOKafkaAdminClient
            from app.core.kafka_security import kafka_client_kwargs

            client = AIOKafkaAdminClient(
                bootstrap_servers=f"127.0.0.1:{self.port}",
                request_timeout_ms=int(self.timeout * 1000),
                **kafka_client_kwargs(),
            )
            try:
                await client.start()
                metadata = await client.describe_cluster()
                save(self.batch / "broker-metadata.private.json", metadata)
                brokers = metadata["brokers"]
                if len(brokers) != 1 or (brokers[0]["host"], brokers[0]["port"]) != (
                    "127.0.0.1",
                    self.port,
                ):
                    raise RuntimeError("advertised_endpoint_mismatch")
            finally:
                await client.close()

        asyncio.run(asyncio.wait_for(advertised(), timeout=self.timeout))

    def clean(self):
        ids = self.command([*self.compose, "ps", "-a", "-q"]).split()
        if len(ids) != 2:
            raise RuntimeError("cleanup_scope_mismatch")
        for identifier in ids:
            labels = json.loads(
                self.command(
                    [
                        *self.docker,
                        "inspect",
                        identifier,
                        "--format",
                        "{{json .Config.Labels}}",
                    ]
                )
            )
            if labels.get("com.docker.compose.project") != self.project or labels.get(
                "org.socai2.site-directory"
            ) != str(self.site):
                raise RuntimeError("cleanup_owner_mismatch")
        self.command([*self.compose, "down", "--volumes"])
        if any(self.inventory().values()):
            raise RuntimeError("cleanup_incomplete")
        self.cleaned = True

    def execute(self):
        self.step("freeze-and-configure", self.freeze_and_configure)
        self.step("preflight", self.preflight)
        self.step(
            "start-kafka-dependencies",
            lambda: self.command(
                [
                    *self.compose,
                    "up",
                    "-d",
                    "--no-build",
                    "--pull",
                    "never",
                    "zookeeper",
                    "kafka",
                ]
            ),
        )
        self.step("startup-readiness", self.ready)
        for index, topic in enumerate(self.topics, 1):
            self.step(
                f"prepare-topic-{index}",
                lambda topic=topic: self.command(
                    [
                        *self.compose,
                        "exec",
                        "-T",
                        "kafka",
                        "kafka-topics",
                        "--bootstrap-server",
                        "kafka:9092",
                        "--create",
                        "--topic",
                        topic,
                        "--partitions",
                        "1",
                        "--replication-factor",
                        "1",
                    ]
                ),
            )
        self.step("host-native-metadata-and-advertised-endpoint", self.native_probe)
        self.step("cleanup-own-project", self.clean)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--batch", required=True, type=Path, help="new absolute private batch directory"
    )
    parser.add_argument(
        "--docker-context", required=True, help="explicit local Unix-socket context"
    )
    parser.add_argument("--timeout-seconds", type=float, default=180)
    args = parser.parse_args()
    if not args.batch.is_absolute() or args.timeout_seconds <= 0:
        parser.error("an absolute new batch and positive timeout are required")
    os.umask(0o077)
    args.batch.mkdir(mode=0o700, parents=False, exist_ok=False)
    check = Check(args.batch.resolve(), args.docker_context, args.timeout_seconds)
    passed = False
    with (
        (check.batch / "driver.stdout").open("w") as out,
        (check.batch / "driver.stderr").open("w") as err,
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
    ):
        try:
            check.execute()
            passed = True
        except Exception as error:  # noqa: BLE001 - retain the first failure without cleanup or retries.
            traceback.print_exc()
            check.rows.append(
                {
                    "stage": check.stage,
                    "passed": False,
                    "reason_code": check.stage + ".failed",
                    "error_type": type(error).__name__,
                }
            )
        finally:
            save(
                check.batch / "minimal-review.private.json",
                {
                    "stage": check.stage,
                    "passed": passed,
                    "checks": check.rows,
                    "isolated_resources_removed": check.cleaned,
                },
            )
    print(str(check.batch / "minimal-review.private.json"))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
