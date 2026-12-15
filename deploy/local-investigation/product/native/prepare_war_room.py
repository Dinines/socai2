"""Verify the existing platform binding offline. Export only the native identity."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from uuid import UUID

from prepare import HERE, private_file, require


def read(path):
    require(
        not path.is_symlink()
        and path.is_file()
        and path.stat().st_uid == os.getuid()
        and stat.S_IMODE(path.stat().st_mode) == 0o600,
        "Private site file required",
    )
    return path.read_bytes()


def prepare(site, output):
    os.umask(0o077)
    for folder in (site, output):
        require(
            folder.resolve().parent == HERE.parents[3] / ".local/validation"
            and not folder.is_symlink()
            and folder.is_dir()
            and folder.stat().st_uid == os.getuid()
            and stat.S_IMODE(folder.stat().st_mode) == 0o700,
            "Expected private validation directories",
        )
    require(site.resolve() != output.resolve(), "Use a separate batch for actions")
    platform = json.loads(read(site / "platform-user.json"))
    native = json.loads(read(site / "native-identity.json"))
    directory = json.loads(read(site / "users.json"))
    settings = dict(
        line.split("=", 1)
        for line in read(site / "native-compose.env").decode().splitlines()
        if line
    )
    context = json.loads(read(Path(settings["NATIVE_SITE"]) / "config/context.json"))
    require(
        set(platform) == {"user_id"}
        and set(native) == {"tenant_id", "user_id"}
        and set(context) == {"actor_id", "tenant_id", "actor_name"}
        and context["actor_name"].strip()
        and UUID(native["user_id"]) == UUID(context["actor_id"])
        and UUID(native["tenant_id"]) == UUID(context["tenant_id"]),
        "Native identity does not match the configured HTTP context",
    )
    users = [
        (
            UUID(row["local_user_id"]),
            UUID(row["upstream_user_id"]),
            UUID(row["tenant_id"]),
        )
        for row in directory
    ]
    require(
        len({local for local, _, _ in users}) == len(users)
        and len({mapped for _, mapped, _ in users}) == len(users)
        and (
            UUID(platform["user_id"]),
            UUID(native["user_id"]),
            UUID(native["tenant_id"]),
        )
        in users,
        "The active platform identity needs one exact native binding",
    )
    profile = output.resolve() / "05-assignee.json"
    private_file(profile, json.dumps(native) + "\n")
    overlay = output / "05-native.env"
    private_file(overlay, f"NATIVE_WAR_ROOM_ASSIGNEE_FILE={profile}\n")
    # Compare the fully resolved definitions in memory. Never print site secrets.
    args = ["docker", "compose", "--env-file", site / "native-compose.env"]

    def resolve(flags):
        return json.loads(
            subprocess.check_output(
                [*args, *flags, "config", "--format", "json"], stderr=subprocess.DEVNULL
            )
        )

    base = ["-f", HERE / "compose.yaml"]
    original = resolve(base)
    merged = resolve(
        ["--env-file", overlay, *base, "-f", HERE / "war-room.compose.yaml"]
    )
    service = merged["services"]["investigation-v2-http"]
    target = service["environment"].pop("SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE")
    (mount,) = [item for item in service["volumes"] if item["target"] == target]
    service["volumes"].remove(mount)
    require(
        set(merged["services"]) == {"investigation-v2-http"}
        and mount["type"] == "bind"
        and mount["read_only"]
        and Path(mount["source"]) == profile
        and merged == original,
        "Unexpected Compose delta",
    )
    print("Native mapping and read-only profile overlay verified offline")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(
            "Usage: prepare_war_room.py PRIVATE_SITE_BATCH PRIVATE_ACTIONS_BATCH"
        )
    try:
        prepare(Path(sys.argv[1]), Path(sys.argv[2]))
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        raise SystemExit(
            f"Check private configuration ({type(exc).__name__})"
        ) from None
