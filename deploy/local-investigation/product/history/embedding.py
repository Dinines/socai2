"""Run a dedicated cached Ollama service under a local user process supervisor."""

import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import urlsplit

import tomllib


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def healthy(env, timeout):
    try:
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with client.open(
            "http://" + env["OLLAMA_HOST"] + "/api/version", timeout=timeout
        ) as r:
            return bool(json.load(r).get("version"))
    except (OSError, ValueError):
        return False


def supervise(folder, cfg, runtime, env):
    service = cfg["embedding"]
    binary = Path(service["executable"]).resolve(strict=True)
    with binary.open("rb") as handle:
        require(
            str(binary) == runtime["executable"]
            and hashlib.file_digest(handle, "sha256").hexdigest()
            == runtime["executable_sha256"],
            "Offline binary changed",
        )
    with (folder / "embedding.pid").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock.seek(0)
        lock.truncate()
        print(os.getpid(), file=lock, flush=True)
        stop = False
        child = None

        def shutdown(*_):
            nonlocal stop
            stop = True
            if child and child.poll() is None:
                child.terminate()

        signal.signal(signal.SIGTERM, shutdown)
        while not stop:
            child = subprocess.Popen([str(binary), "serve"], cwd="/", env=env)
            (folder / "embedding-child.pid").write_text(str(child.pid) + "\n")
            child.wait()
            if stop or not service["restart"]:
                return
            time.sleep(service["restart_delay_seconds"])


def main(folder, mode):
    os.umask(0o077)
    cfg = tomllib.loads((folder / "local.toml").read_text())
    environment = json.loads((folder / "embedding.json").read_bytes())
    runtime = json.loads((folder / "runtime.json").read_bytes())
    url = urlsplit("http://" + environment["OLLAMA_HOST"])
    require(
        IPv4Address(url.hostname).is_loopback
        and environment["OLLAMA_NO_CLOUD"] == "1"
        and environment["OLLAMA_MODELS"] == str(folder / "home/models")
        and environment["HOME"] == str(folder / "home"),
        "Nonlocal configuration",
    )
    if mode == "supervise":
        supervise(folder, cfg, runtime, environment)
        return
    require(mode == "start", "Expected start")
    with (folder / "embedding.pid").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    require(
        not healthy(environment, cfg["local"]["request_timeout_seconds"]),
        "Port occupied",
    )
    with (folder / "logs/embedding-standalone.log").open("ab") as log:
        runner = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                str(folder),
                "supervise",
            ],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd="/",
            env={"HOME": environment["HOME"], "PATH": environment["PATH"]},
        )
    until = time.monotonic() + cfg["local"]["startup_timeout_seconds"]
    while time.monotonic() < until and runner.poll() is None:
        if healthy(environment, cfg["local"]["request_timeout_seconds"]):
            print("Dedicated embedding service ready")
            return
        time.sleep(cfg["local"]["retry_interval_seconds"])
    if runner.poll() is None:
        runner.terminate()
    raise SystemExit("Embedding startup failed. Check only the private service log.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True), sys.argv[2])
