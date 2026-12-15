"""Prepare one private, offline history installation without modifying a station."""

import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
from contextlib import ExitStack
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import urlsplit

import tomllib

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / ".local/validation"


def require(ok, name):
    if not ok:
        raise SystemExit(name)


def docker(*args):
    proc = subprocess.run(["docker", *args], capture_output=True, check=False)
    require(proc.returncode == 0, "Docker metadata unavailable")
    return proc.stdout.decode().strip()


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write(path, value):
    with path.open("x") as handle:
        if isinstance(value, str):
            handle.write(value)
        else:
            json.dump(value, handle, indent=2)
            handle.write("\n")


def station(network):
    members = json.loads(docker("network", "inspect", network))[0]["Containers"]
    result = {}
    for entry in json.loads(docker("inspect", *members)):
        # No environment, business configuration or data is saved.
        shape = [
            entry["Id"],
            entry["State"]["StartedAt"],
            entry["HostConfig"]["PortBindings"],
            sorted(entry["Mounts"], key=lambda m: m["Destination"]),
            entry["NetworkSettings"]["Networks"],
        ]
        result[entry["Name"]] = hashlib.sha256(
            json.dumps(shape, sort_keys=True).encode()
        ).hexdigest()
    return result


def copy_model(cache, home, model):
    name, _, tag = model.partition(":")
    require(
        re.fullmatch(r"[\w.-]+", name) and re.fullmatch(r"[\w.-]+", tag or "latest"),
        "Expected a local model tag",
    )
    (src,) = (cache / "manifests").glob(f"*/*/{name}/{tag or 'latest'}")
    target = home / "models"
    dest = target / src.relative_to(cache)
    dest.parent.mkdir(parents=True)
    shutil.copyfile(src, dest)
    (target / "blobs").mkdir()
    manifest = json.loads(dest.read_bytes())
    for layer in [manifest["config"], *manifest["layers"]]:
        alg, expected = layer["digest"].split(":")
        require(
            alg == "sha256" and re.fullmatch("[a-f0-9]{64}", expected),
            "Invalid model digest",
        )
        f = target / "blobs" / f"{alg}-{expected}"
        if not f.exists():
            shutil.copyfile(cache / "blobs" / f.name, f)
        require(
            f.stat().st_size == layer["size"] and digest(f) == expected,
            "Model cache mismatch",
        )
    return digest(dest)


def reserve(stack, host, port):
    sock = stack.enter_context(socket.socket())
    sock.bind((host, port))
    return sock.getsockname()[1]


def prepare(folder, source):
    require(
        folder.is_relative_to(BASE)
        and folder.stat().st_uid == os.getuid()
        and folder.stat().st_mode & 0o777 == 0o700
        and not any(folder.iterdir()),
        "New owner-only directory required",
    )
    cfg = tomllib.loads(source.read_text())
    local, embed, vec = (cfg[k] for k in ("local", "embedding", "vector"))
    site = tomllib.loads((ROOT / local["site"]).read_text())
    dispatch = tomllib.loads((ROOT / local["dispatcher"]).read_text())
    project = local["project"]
    host, gateway = local["listen"], local["container_host"]
    require(
        IPv4Address(host).is_loopback
        and gateway in {"host.docker.internal", "host.orb.internal"},
        "Local access required",
    )
    networks = docker("network", "ls", "--format", "{{.Name}}").splitlines()
    require(
        not docker(
            "ps", "-aq", "--filter", "label=com.docker.compose.project=" + project
        )
        and not {project + "_default", project + "_private"}.intersection(networks),
        "Existing history project must not be reused by preparation",
    )
    (service_id,) = docker(
        "ps",
        "-q",
        "--filter",
        "label=com.docker.compose.project=" + site["project"],
        "--filter",
        "label=com.docker.compose.service=" + dispatch["service"],
    ).splitlines()
    service = json.loads(docker("inspect", service_id))[0]
    agent, vector = json.loads(
        docker("image", "inspect", dispatch["image"], vec["image"])
    )
    require(
        agent["Id"] == service["Image"]
        and agent["Id"].startswith(dispatch["expected_image_id"])
        and service["Config"]["User"].split(":")[0] not in ("", "0", "root")
        and site["network"] in service["NetworkSettings"]["Networks"],
        "Unexpected dispatcher baseline",
    )
    ref = next(r for r in vector["RepoDigests"] if r.endswith("@" + vector["Id"]))
    require(
        vec["platform"] == vector["Os"] + "/" + vector["Architecture"],
        "Unexpected vector image",
    )
    profile = json.loads((ROOT / local["source_profile"]).read_bytes())
    e = profile["embedding"]
    path = urlsplit(e["url"]).path
    require(
        e["protocol"] == "ollama"
        and path == "/api/embed"
        and not profile["history"]["sync_after_adopted_triage"]
        and "historical_case_reference" in profile["purposes"],
        "Incompatible dedicated template",
    )
    with ExitStack() as stack:
        ep = reserve(stack, host, local["embedding_port"])
        vp = reserve(stack, host, local["vector_port"])
    for item in ("storage", "snapshots", "logs", "home", "tmp"):
        (folder / item).mkdir()
    home = folder / "home"
    binary = Path(embed["executable"]).resolve(strict=True)
    model_hash = copy_model(Path(embed["model_cache"]).expanduser(), home, e["model"])
    write(folder / "station-canonical.json", station(site["network"]))
    write(folder / "local.toml", source.read_text())
    write(
        folder / "runtime.json",
        {
            "network": site["network"],
            "probe_image": agent["Id"],
            "probe_platform": agent["Os"] + "/" + agent["Architecture"],
            "user": service["Config"]["User"],
            "vector_image": vector["Id"],
            "executable": str(binary),
            "executable_sha256": digest(binary),
            "model_manifest_sha256": model_hash,
        },
    )
    write(
        folder / "service.env",
        "".join(
            f"HISTORY_{k}={v}\n"
            for k, v in {
                "PROJECT": project,
                "PRIVATE": folder,
                "LISTEN": host,
                "PORT": vp,
                "HTTP_PORT": vec["http_port"],
                "IMAGE": ref,
                "PLATFORM": vec["platform"],
                "RESTART": vec["restart"],
                "USER": service["Config"]["User"],
            }.items()
        ),
    )
    key = secrets.token_hex(32)
    write(folder / vec["key_file"], key + "\n")
    write(
        folder / "vector.yaml",
        {
            "telemetry_disabled": True,
            "storage": {
                "storage_path": "/qdrant/storage",
                "snapshots_path": "/qdrant/snapshots",
            },
            "service": {
                "api_key": key,
                "http_port": vec["http_port"],
                "max_workers": vec["max_workers"],
                "max_request_size_mb": vec["max_request_size_mb"],
            },
        },
    )
    selector = (ROOT / local["selector"]).read_text()
    selector += f'\n[vector_key]\nsource = "{vec["key_file"]}"\ntarget = "{vec["key_target"]}"\n'
    choices = tomllib.loads(selector)
    write(folder / "history.toml", selector)
    memory = json.loads((ROOT / dispatch["profile"]).read_bytes())
    require(memory["use_history"] is False, "Unexpected memory baseline")
    write(folder / choices["memory"]["source"], {**memory, "use_history": True})
    profile["history"]["source"] = "alert_reference"
    write(
        folder / "reference.toml",
        "[manifest]\n"
        + "".join(
            f"{key} = {json.dumps(value)}\n" for key, value in cfg["manifest"].items()
        ),
    )
    profile["vector"]["collection"] = vec["collection_prefix"] + secrets.token_hex(12)
    for fname, hostname, key_path in [
        (choices["history"]["source"], gateway, vec["key_target"]),
        ("history.host.json", host, str(folder / vec["key_file"])),
    ]:
        e["url"] = f"http://{hostname}:{ep}{path}"
        profile["vector"].update(url=f"http://{hostname}:{vp}", api_key_file=key_path)
        write(folder / fname, profile)
    write(
        folder / "history.sha256", digest(folder / choices["history"]["source"]) + "\n"
    )
    environment = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(home),
        "TMPDIR": str(folder / "tmp"),
        "LANG": "en_US.UTF-8",
        "OLLAMA_HOST": f"{host}:{ep}",
        "OLLAMA_MODELS": str(home / "models"),
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_NOPRUNE": "1",
        "OLLAMA_NOHISTORY": "1",
        "OLLAMA_KEEP_ALIVE": embed["keep_alive"],
        "OLLAMA_NUM_PARALLEL": str(embed["parallel"]),
        "OLLAMA_MAX_QUEUE": str(embed["queue"]),
        "OLLAMA_DEBUG": embed["log_level"],
        "NO_PROXY": "localhost," + host,
        "DO_NOT_TRACK": "1",
    }
    write(folder / "embedding.json", environment)
    print("Offline cache copied and verified. Dedicated service profiles prepared.")


if __name__ == "__main__":
    os.umask(0o077)
    prepare(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]))
