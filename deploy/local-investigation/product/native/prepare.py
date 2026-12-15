"""Derive the local HTTP profile and private bridge inputs from the live site."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from uuid import UUID

HERE = Path(__file__).resolve().parent


def require(value, message):
    if not value:
        raise SystemExit(message)


def inspect(*args):
    raw = subprocess.check_output(["docker", *args], stderr=subprocess.DEVNULL)
    (item,) = json.loads(raw)
    return item


def private_file(path, payload):
    require(not path.is_symlink(), "Refusing a symlink")
    if not path.exists():
        with path.open("x") as stream:
            stream.write(payload)
    require(
        path.is_file()
        and stat.S_IMODE(path.stat().st_mode) == 0o600
        and path.read_text() == payload,
        f"Check existing {path.name} before reuse",
    )


def prepare(directory):
    os.umask(0o077)
    require(
        directory.resolve().parent == HERE.parents[3] / ".local/validation"
        and not directory.is_symlink()
        and stat.S_IMODE(directory.stat().st_mode) == 0o700,
        "Expected a private batch directory under .local/validation",
    )
    profile = dict(
        line.split("=", 1)
        for line in (HERE / "local.env").read_text().splitlines()
        if line and not line.startswith("#")
    )
    source = inspect("container", "inspect", profile["NATIVE_SOURCE"])
    config = source["Config"]
    env = dict(entry.split("=", 1) for entry in config["Env"])
    require(
        source["State"]["Health"]["Status"] == "healthy"
        and "investigation_http.main:app" in config["Cmd"]
        and profile["NATIVE_NETWORK"] in source["NetworkSettings"]["Networks"]
        and profile["NATIVE_BIND"] == "127.0.0.1",
        "Check original HTTP, network and bind",
    )
    image = inspect("image", "inspect", config["Image"])
    require(image["Id"] == source["Image"], "Original image tag changed")
    (mount,) = [
        m
        for m in source["Mounts"]
        if m["Type"] == "bind" and not m["RW"] and m["Destination"] == "/app/config"
    ]
    site = Path(mount["Source"]).parent
    context = site / "config/context.json"
    require(
        env["SOCAI2_HTTP_CONTEXT_FILE"] == "/app/config/context.json"
        and site / "config" == Path(mount["Source"])
        and stat.S_IMODE(context.stat().st_mode) == 0o600,
        "Check mounted context",
    )
    actor = json.loads(context.read_bytes())
    saved = json.loads((site / "site.json").read_bytes())
    require(
        set(actor) == {"tenant_id", "actor_id", "actor_name"}
        and actor["actor_name"].strip()
        and all(saved[k] == v for k, v in actor.items()),
        "Site context mismatch",
    )
    identity = {
        "user_id": str(UUID(actor["actor_id"])),
        "tenant_id": str(UUID(actor["tenant_id"])),
    }
    origin = f"http://{profile['NATIVE_ALIAS']}:{profile['NATIVE_PORT']}"
    profile.update(
        NATIVE_IMAGE=config["Image"],
        NATIVE_USER=config["User"],
        NATIVE_PLATFORM=f"{image['Os']}/{image['Architecture']}",
        NATIVE_SITE=str(site),
    )
    private_file(
        directory / "native-compose.env",
        "".join(f"{k}={v}\n" for k, v in profile.items()),
    )
    # Check the fully resolved site environment in memory. Never print compose config.
    compose = json.loads(
        subprocess.check_output(
            [
                "docker",
                "compose",
                "--env-file",
                directory / "native-compose.env",
                "-f",
                HERE / "compose.yaml",
                "config",
                "--format",
                "json",
            ],
            stderr=subprocess.DEVNULL,
        )
    )
    (service,) = compose["services"].values()
    (port,) = service["ports"]
    defaults = dict(entry.split("=", 1) for entry in image["Config"]["Env"])
    require(
        compose["name"] == "socai2-investigation-v2-native"
        and compose["networks"]["station"]["external"]
        and compose["networks"]["station"]["name"] == profile["NATIVE_NETWORK"]
        and profile["NATIVE_ALIAS"] in service["networks"]["station"]["aliases"]
        and port["host_ip"] == profile["NATIVE_BIND"]
        and str(port["published"]) == profile["NATIVE_HOST_PORT"]
        and str(port["target"]) == profile["NATIVE_PORT"]
        and service["restart"] == "unless-stopped"
        and service["image"] == config["Image"]
        and service["user"] == config["User"]
        and {**defaults, **service["environment"]} == env,
        "Resolved HTTP profile differs",
    )
    mounts = service["volumes"]
    require(
        all(
            m["type"] == "bind" and m["read_only"] and Path(m["source"]).exists()
            for m in mounts
        )
        and {m["target"] for m in mounts if m["target"].startswith("/app/config/")}
        == {v for v in env.values() if v.startswith("/app/config/")},
        "Check read-only source and site file bindings",
    )
    private_file(directory / "native-identity.json", json.dumps(identity) + "\n")
    private_file(
        directory / "native.env",
        f"SPIRITHUB_SOC_HTTP_BASE_URL={origin}\n"
        f"SPIRITHUB_SOC_TENANT_ID={identity['tenant_id']}\n"
        "SPIRITHUB_SOC_HTTP_TRUSTED_READS=true\n",
    )
    print("Original image, HTTP profile, context and private files verified")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: prepare.py PRIVATE_BATCH_DIRECTORY")
    try:
        prepare(Path(sys.argv[1]))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
    ) as exc:
        raise SystemExit(
            f"Check local Docker and site configuration ({type(exc).__name__})"
        ) from None
