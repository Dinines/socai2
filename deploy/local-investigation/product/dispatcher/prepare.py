"""Check a dispatcher-only Compose overlay. No rollout or service management."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SITE = tomllib.loads((HERE.parent / "service/local-sf.toml").read_text())
CFG = tomllib.loads((HERE / "local-sf.toml").read_text())
SERVICE = CFG["service"]
MEMORY = "SOCAI2_INVESTIGATION_MEMORY_PROFILE"
HISTORY = "SOCAI2_INVESTIGATION_HISTORY_PROFILE"
MANIFEST = "SOCAI2_INVESTIGATION_HISTORY_MANIFEST"
SHARED = "SOCAI2_KNOWLEDGE_PROFILE"
PRIVATE = ROOT / ".local/validation"


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def docker(*args, document=None):
    # Fully rendered Compose and inspect results can contain credentials.
    proc = subprocess.run(
        ["docker", *args],
        input=json.dumps(document).encode() if document else b"",
        capture_output=True,
        timeout=SITE["command_timeout_seconds"],
        check=False,
    )
    require(proc.returncode == 0, "Docker check failed at " + args[0])
    return proc.stdout.strip()


def bind(source, target):
    require(
        source.exists() and source.resolve() == source,
        "Missing or indirect module path",
    )
    return {
        "type": "bind",
        "source": str(source),
        "target": target,
        "read_only": True,
        "bind": {"create_host_path": False},
    }


def private_file(path):
    require(
        path.is_relative_to(PRIVATE)
        and path.resolve() == path
        and path.is_file()
        and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        and stat.S_IMODE(path.stat().st_mode) == 0o600,
        "Private input file required",
    )
    return path


def history_bindings(path):
    """Read private host paths only here. The dispatcher receives container paths."""
    path = private_file(path.absolute())
    choices = tomllib.loads(path.read_text())
    require(
        {"memory", "history"}
        <= choices.keys()
        <= {"memory", "history", "vector_key", "manifest"},
        "Invalid history selection",
    )
    mounts = {}
    for key, choice in choices.items():
        require(set(choice) == {"source", "target"}, "Invalid history binding")
        source = private_file(path.parent / choice["source"])
        target = Path(choice["target"])
        require(
            target.is_absolute()
            and target.anchor == "/"
            and target != Path("/")
            and str(target) == choice["target"]
            and ".." not in target.parts
            and source != path
            and all(
                m["source"] != str(source) and m["target"] != str(target)
                for m in mounts.values()
            ),
            "Invalid or conflicting history binding",
        )
        mounts[key] = bind(source, str(target))
    memory, history = (
        Path(mounts[k]["source"]).read_bytes() for k in ("memory", "history")
    )
    baseline = json.loads((ROOT / CFG["profile"]).read_bytes())
    require(
        baseline["use_history"] is False
        and mounts["memory"]["target"] == CFG["environment"][MEMORY]
        and json.loads(memory) == {**baseline, "use_history": True},
        "Only history may change in the memory profile",
    )
    native = json.loads(history)
    key_path = native["vector"]["api_key_file"]
    require(
        "historical_case_reference" in native["purposes"]
        and native["history"].get("sync_after_adopted_triage", False) is False
        and key_path == mounts.get("vector_key", {}).get("target"),
        "History purpose, synchronization or key binding invalid",
    )
    mode = native["history"].get("source", "document")
    require(
        mode in ("alert_reference", "document")
        and ("manifest" in mounts) == (mode == "alert_reference"),
        "History source and manifest binding mismatch",
    )
    fingerprints = [hashlib.sha256(raw).hexdigest() for raw in (memory, history)]
    if "manifest" in mounts:
        raw = Path(mounts["manifest"]["source"]).read_bytes()
        fingerprints.append(hashlib.sha256(raw).hexdigest())
    return mounts, fingerprints


def overlay(kit, history=None):
    adapter = Path("agents/app/investigation_v2")
    env = CFG["environment"].copy()
    if history:
        env[HISTORY] = history["history"]["target"]
        if "manifest" in history:
            env[MANIFEST] = history["manifest"]["target"]
    mounts = [
        bind(ROOT / "services/api/app", "/app/app"),
        bind(ROOT / "deploy/local-investigation/asset-local-policy.json", env["SOCAI2_ASSET_LOCAL_PROFILE"]),
        *(history.values() if history else [bind(ROOT / CFG["profile"], env[MEMORY])]),
        *(
            bind(ROOT / "services" / adapter / name, str(Path("/app") / adapter / name))
            for name in ("__init__.py", "memory_graph.py")
        ),
        *(
            bind(
                kit / "source/services/api/app/socai2" / name, "/app/app/socai2/" + name
            )
            for name in CFG["policy_assets"]
        ),
    ]
    return {
        "services": {
            SERVICE: {"image": CFG["image"], "environment": env, "volumes": mounts}
        }
    }


def probe_policy(service, site, profile, environment, fingerprints):
    # Preserve input mounts only. No live log, receipt or lock directory.
    mounts = [v for v in service["volumes"] if v.get("read_only")]
    probe = {
        "image": service["image"],
        "platform": service["platform"],
        "user": service["user"],
        "working_dir": "/app",
        "pull_policy": "never",
        "restart": "no",
        "network_mode": "none",
        "read_only": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "logging": {"driver": "none"},
        "env_file": [str(site / "dispatcher.env")],
        "environment": environment,
        "entrypoint": ["python", "-B"],
        "command": ["/app/dispatch_check.py", profile, *fingerprints],
        "volumes": [*mounts, bind(HERE / "probe.py", "/app/dispatch_check.py")],
    }
    command = ["compose", "--project-directory", str(ROOT), "-f", "-"]
    document = {"name": "socai2-memory-offline", "services": {"probe": probe}}
    rendered = json.loads(
        docker(*command, "config", "--format", "json", document=document)
    )
    actual = rendered["services"]["probe"]
    require(
        actual["environment"] == service["environment"]
        and actual["user"] == service["user"]
        and actual["network_mode"] == "none"
        and actual["read_only"]
        and all(m.get("read_only") for m in actual["volumes"])
        and sorted(actual["volumes"], key=lambda v: v["target"])
        == sorted(probe["volumes"], key=lambda v: v["target"]),
        "Isolation or profile mismatch",
    )
    return docker(
        *command,
        "run",
        "--rm",
        "--no-deps",
        "--pull",
        "never",
        "-T",
        "probe",
        document=document,
    )


def offline(service, site, profile, current, environment, fingerprints):
    sample = probe_policy(service, site, profile, environment, fingerprints)
    digest = docker(
        "exec",
        current,
        "python",
        "-B",
        "-c",
        "import hashlib,json; from app.socai2.runtime_policy import active_policy; "
        "p=active_policy().require_execution_profiles(); "
        "print(hashlib.sha256(json.dumps(p.snapshot(),sort_keys=True,separators=(',',':')).encode()).hexdigest())",
    )
    require(
        re.fullmatch(rb"[0-9a-f]{64}", digest) and digest == sample, "Policy mismatch"
    )


def check_change(base, final, patch):
    source = base["services"][SERVICE]
    target = final["services"][SERVICE]
    require(
        {**base, "services": {**base["services"], SERVICE: target}} == final,
        "Unrelated service configuration changed",
    )
    delta = patch["services"][SERVICE]
    require(
        not (source["environment"].keys() & delta["environment"].keys()),
        "Original service drift",
    )
    expected = {
        **source,
        "image": delta["image"],
        "environment": source["environment"] | delta["environment"],
    }
    mounts = expected.pop("volumes") + delta["volumes"]
    require(
        {k: v for k, v in target.items() if k != "volumes"} == expected
        and sorted(target["volumes"], key=lambda m: m["target"])
        == sorted(mounts, key=lambda m: m["target"]),
        "Unexpected dispatcher change",
    )
    return target


def check_targets(service, baseline, history):
    occupied = [Path(m["target"]) for m in service["volumes"]]
    occupied.extend(
        Path(m["target"])
        for m in baseline["services"][SERVICE]["volumes"]
        if m["target"] != CFG["environment"][MEMORY]
    )
    occupied.append(Path("/app/dispatch_check.py"))
    for mount in history.values():
        target = Path(mount["target"])
        require(
            not any(
                target.is_relative_to(p) or p.is_relative_to(target) for p in occupied
            ),
            "History mount conflicts with another target",
        )
        occupied.append(target)


def prepare(history_config=None):
    history, fingerprints = (
        history_bindings(history_config) if history_config else (None, [])
    )
    (context,) = json.loads(docker("context", "inspect"))
    require(
        not os.environ.get("DOCKER_HOST")
        and context["Endpoints"]["docker"]["Host"].startswith("unix://"),
        "Local Docker required",
    )
    filters = [
        "--filter",
        "label=com.docker.compose.project=" + SITE["project"],
        "--filter",
        "label=com.docker.compose.service=" + SERVICE,
    ]
    (ref,) = docker("ps", "--no-trunc", "-q", *filters).decode().split()
    (live,) = json.loads(docker("container", "inspect", ref))
    labels = live["Config"]["Labels"]
    kit = Path(labels["com.docker.compose.project.working_dir"])
    envfile = Path(labels["com.docker.compose.project.environment_file"])
    inputs = [
        Path(p) for p in labels["com.docker.compose.project.config_files"].split(",")
    ]
    require(
        kit.is_relative_to(PRIVATE)
        and envfile.is_relative_to(PRIVATE)
        and all(p.resolve() == p for p in [envfile, kit, *inputs])
        and inputs
        and all(p.parent == kit for p in inputs[:-1]),
        "Unexpected station layout",
    )
    # Replace a verified final memory overlay. Never stack its environment or mounts.
    previous = None
    baseline = overlay(kit)
    if history and len(inputs) > 1:
        last = inputs[-1]
        if last.parent != kit:
            require(
                json.loads(private_file(last).read_bytes()) == baseline,
                "Unknown memory overlay",
            )
            previous = inputs.pop()
        elif last.suffix == ".json" and json.loads(last.read_bytes()) == baseline:
            previous = inputs.pop()
    require(inputs[-1].parent == kit, "Unexpected station layout")
    command = [
        "compose",
        "--project-name",
        SITE["project"],
        "--project-directory",
        str(kit),
        "--env-file",
        str(envfile),
    ]
    for path in inputs:
        command.extend(["-f", str(path)])
    patch = overlay(kit, history) if history else baseline
    base = json.loads(docker(*command, "config", "--format", "json"))
    source = base["services"][SERVICE]
    if previous:
        existing = json.loads(
            docker(*command, "-f", str(previous), "config", "--format", "json")
        )
        source = check_change(base, existing, baseline)
    if history:
        check_targets(base["services"][SERVICE], baseline, history)
    final = json.loads(
        docker(*command, "-f", "-", "config", "--format", "json", document=patch)
    )
    target = check_change(base, final, patch)
    (current,) = json.loads(docker("image", "inspect", source["image"]))
    (image,) = json.loads(docker("image", "inspect", CFG["image"]))
    require(
        current["Id"] == live["Image"]
        and image["Id"].startswith(CFG["expected_image_id"])
        and image["Config"]["WorkingDir"] == "/app"
        and not image["Config"].get("Entrypoint")
        and source["platform"] == image["Os"] + "/" + image["Architecture"]
        and source["pull_policy"] == "never",
        "Unexpected image or platform",
    )
    env = dict(item.split("=", 1) for item in live["Config"]["Env"])
    require(
        source["command"] == live["Config"]["Cmd"]
        and source["command"][:-1]
        == ["python", "-m", "app.socai2.analysis_dispatch_runtime", "--profile"]
        and source["user"] == live["Config"]["User"]
        and re.fullmatch(r"[1-9][0-9]*(:[0-9]+)?", source["user"])
        and SITE["network"] in live["NetworkSettings"]["Networks"]
        and all(env.get(k) == v for k, v in source["environment"].items())
        and (not history or (HISTORY not in env and MANIFEST not in env)),
        "Original service drift",
    )
    if history:
        defaults = dict(item.split("=", 1) for item in image["Config"].get("Env") or [])
        require(
            target["environment"].get(SHARED, defaults.get(SHARED)) == env.get(SHARED),
            "Shared knowledge selection changed",
        )
    if previous:
        require(
            all(
                any(
                    m["Destination"] == expected["target"]
                    and m["Source"] == expected["source"]
                    and not m["RW"]
                    for m in live["Mounts"]
                )
                for expected in baseline["services"][SERVICE]["volumes"]
            ),
            "Original memory mounts drifted",
        )
        print(
            "PASS verified memory override. Replace the final file for history.",
            flush=True,
        )
    else:
        print(
            "PASS only dispatcher image, selected environment and read-only mounts differ",
            flush=True,
        )
    offline(
        target,
        envfile.parent,
        source["command"][-1],
        ref,
        patch["services"][SERVICE]["environment"],
        fingerprints,
    )
    require(
        docker("ps", "--no-trunc", "-q", *filters).decode() == ref,
        "Dispatcher changed during probe",
    )
    print(
        "PASS offline A/I/Case factory, shared sessions, graph, memory profile and full policy"
    )
    if history:
        print("PASS offline question history files, bindings and native profile")
    return patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history-config",
        type=Path,
        help="Private local question history selection TOML",
    )
    parser.add_argument(
        "--output", type=Path, help="Optional new private Compose override file"
    )
    args = parser.parse_args()
    patch = prepare(args.history_config)
    if args.output:
        path = args.output.absolute()
        require(
            path.resolve() == path
            and path.parent.is_relative_to(ROOT / ".local/validation")
            and stat.S_IMODE(path.parent.stat().st_mode) == 0o700,
            "Private directory required",
        )
        os.umask(0o077)
        with path.open("x") as stream:
            json.dump(patch, stream, indent=2)
        print("PASS private override saved without activation")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 -- Docker/Compose errors can carry raw settings
        sys.exit("Local dispatcher check failed. No service activation attempted.")
