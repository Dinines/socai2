"""Use the dispatcher image/user/network only, never its command or environment."""

import json
import os
import secrets
import subprocess
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import tomllib
from prepare import ROOT, digest, docker, require, station, write


def container(folder, runtime, cfg, mode, receipt):
    selection = tomllib.loads((folder / "history.toml").read_text())
    label = cfg["local"]["project"] + "-probe-" + secrets.token_hex(5)
    cmd = [
        "docker",
        "run",
        "--rm",
        "--name",
        label,
        "--pull=never",
        "--read-only",
        "--security-opt=no-new-privileges",
        "--cap-drop=ALL",
        "--log-driver=none",
        "--network",
        runtime["network"],
        "--platform",
        runtime["probe_platform"],
        "--user",
        runtime["user"],
        "--entrypoint=python",
        "-e",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE=" + selection["memory"]["target"],
        "-e",
        "SOCAI2_INVESTIGATION_HISTORY_PROFILE=" + selection["history"]["target"],
        "-e",
        "HISTORY_HOST=" + cfg["local"]["container_host"],
        "-e",
        "AISOC_AIRGAPPED=true",
        "-e",
        "PYTHONPATH=/app",
        "-e",
        "NO_PROXY=*",
    ]
    paths = [
        (ROOT / "services/api/app", "/app/app"),
        (Path(__file__).with_name("probe.py").resolve(), "/app/probe.py"),
    ]
    for item in selection.values():
        source = folder / item["source"]
        require(
            source.resolve().parent == folder
            and not source.is_symlink()
            and source.stat().st_mode & 0o777 == 0o600,
            "Unsafe file",
        )
        paths.append((source, item["target"]))
    for source, target in paths:
        cmd.extend(["--mount", f"type=bind,src={source},dst={target},readonly"])
    cmd.extend([runtime["probe_image"], "-B", "/app/probe.py", mode])
    try:
        with receipt.open("xb") as output:
            rc = subprocess.run(
                cmd,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=cfg["local"]["probe_timeout_seconds"],
                check=False,
            ).returncode
    finally:
        if docker("ps", "-aq", "--filter", "name=^/" + label + "$"):
            docker("rm", "-f", label)
    require(rc == 0, "Service probe failed, check private receipt")
    return json.loads(receipt.read_bytes().splitlines()[-1])


def verify(folder, mode):
    cfg = tomllib.loads((folder / "local.toml").read_text())
    runtime = json.loads((folder / "runtime.json").read_text())
    private = json.loads((folder / "history.host.json").read_text())
    local = cfg["local"]
    (vid,) = docker(
        "ps",
        "-q",
        "--filter",
        "label=com.docker.compose.project=" + local["project"],
        "--filter",
        "label=com.docker.compose.service=history-vector",
    ).splitlines()
    vector = json.loads(docker("inspect", vid))[0]
    host = urlsplit(private["vector"]["url"])
    ports = vector["HostConfig"]["PortBindings"]
    mounts = {m["Destination"]: (m["Source"], m["RW"]) for m in vector["Mounts"]}
    require(
        vector["Image"] == runtime["vector_image"]
        and set(vector["NetworkSettings"]["Networks"])
        == {local["project"] + "_private"}
        and ports
        == {
            str(cfg["vector"]["http_port"]) + "/tcp": [
                {"HostIp": local["listen"], "HostPort": str(host.port)}
            ]
        }
        and vector["HostConfig"]["RestartPolicy"]["Name"] == cfg["vector"]["restart"]
        and mounts["/qdrant/storage"] == (str(folder / "storage"), True)
        and mounts["/qdrant/snapshots"] == (str(folder / "snapshots"), True)
        and mounts["/run/history/vector.yaml"] == (str(folder / "vector.yaml"), False),
        "Vector service drift",
    )
    fp = digest(folder / "history.json")
    require(fp == (folder / "history.sha256").read_text().strip(), "Profile drift")
    versions = {}
    for name, route in (("embedding", "/api/version"), ("vector", "/")):
        endpoint = urlsplit(private[name]["url"])
        require(endpoint.hostname == local["listen"], "Host endpoint mismatch")
        url = "http://" + endpoint.netloc + route
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            url, timeout=local["request_timeout_seconds"]
        ) as response:
            versions[name + "_version"] = json.load(response)["version"]
    require(
        cfg["vector"]["image"].endswith(":v" + versions["vector_version"]),
        "Unexpected Qdrant release",
    )
    require(
        Path(runtime["executable"]).parent.parent.name == versions["embedding_version"],
        "Unexpected local embedding release",
    )
    if mode == "create":
        require(
            (folder / "absent.ok").read_text().strip() == fp, "Run absence check first"
        )
        write(folder / "create.attempt", fp)
    if mode == "empty":
        require(
            (folder / "created.ok").read_text().strip() == fp, "No confirmed creation"
        )
    receipt = folder / "logs" / (mode + "-" + secrets.token_hex(6) + ".log")
    result = container(folder, runtime, cfg, mode, receipt)
    require(
        result["fingerprint"] == fp
        and result["digest"] == runtime["model_manifest_sha256"]
        and all(result[name] == v for name, v in versions.items()),
        "Service or model identity mismatch",
    )
    if mode != "check":
        original = json.loads((folder / "station-canonical.json").read_text())
        require(station(runtime["network"]) == original, "Original network drift")
        marker = {"absent": "absent.ok", "create": "created.ok", "empty": "ready"}[mode]
        write(folder / marker, fp + "\n")
    print("Verified service setup and dedicated profile:", result["state"])


if __name__ == "__main__":
    os.umask(0o077)
    require(sys.argv[2] in ("absent", "create", "empty", "check"), "Invalid probe mode")
    verify(Path(sys.argv[1]).resolve(strict=True), sys.argv[2])
