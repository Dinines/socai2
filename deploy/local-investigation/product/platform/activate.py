"""Check or load independent War Room, case review and human task profiles."""

import argparse
import json
import os
import subprocess
from ipaddress import IPv4Address
from pathlib import Path

WRITE_ORIGIN = "SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN"
REVIEW_ORIGIN = "SPIRITHUB_SOC_HTTP_CASE_REVIEW_WRITE_ORIGIN"
TASK_ORIGIN = "SPIRITHUB_SOC_HTTP_CASE_TASK_WRITE_ORIGIN"


def settings(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or not key or key in values:
            raise SystemExit("Invalid or duplicate platform setting.")
        values[key] = value
    return values


def require_private(path: Path) -> None:
    if (
        not path.exists()
        or path.is_symlink()
        or path.stat().st_uid != os.getuid()
        or path.stat().st_mode & 0o077
    ):
        raise SystemExit("Missing or non-private platform input.")


def activate(
    directory: Path,
    *,
    war_room: Path | None = None,
    case_review: Path | None = None,
    case_task: Path | None = None,
    check: bool = False,
) -> None:
    for name in (
        ".",
        "platform.env",
        "platform-user.json",
        "native.env",
        "users.json",
        "bridge-ready",
    ):
        require_private(directory / name)

    profile = settings(directory / "platform.env")
    native = settings(directory / "native.env")
    if (
        not IPv4Address(profile["PLATFORM_HOST"]).is_loopback
        or any(not key.startswith("PLATFORM_") for key in profile)
        or Path(profile["PLATFORM_PRIVATE_DIR"]).resolve() != directory
        or native.get("SPIRITHUB_SOC_HTTP_BASE_URL")
        != profile["PLATFORM_NATIVE_ORIGIN"]
        or native.get("SPIRITHUB_SOC_HTTP_TRUSTED_READS") != "true"
        or set(native)
        != {
            "SPIRITHUB_SOC_HTTP_BASE_URL",
            "SPIRITHUB_SOC_TENANT_ID",
            "SPIRITHUB_SOC_HTTP_TRUSTED_READS",
        }
    ):
        raise SystemExit("Check local profile and trusted GET configuration.")
    user = json.loads((directory / "platform-user.json").read_text())
    bindings = json.loads((directory / "users.json").read_text())
    matches = [
        item
        for item in bindings
        if item["local_user_id"] == user["user_id"]
        and item["tenant_id"] == native["SPIRITHUB_SOC_TENANT_ID"]
    ]
    if len(matches) != 1:
        raise SystemExit("No binding for the local user and tenant.")

    overlays = ["-f", "compose.bridge.yaml"]
    for selection, key, overlay in (
        (war_room, WRITE_ORIGIN, "compose.war-room.yaml"),
        (case_review, REVIEW_ORIGIN, "compose.case-review.yaml"),
        (case_task, TASK_ORIGIN, "compose.case-task.yaml"),
    ):
        if selection is None:
            continue
        require_private(selection.parent)
        require_private(selection)
        chosen = settings(selection)
        if chosen != {key: native["SPIRITHUB_SOC_HTTP_BASE_URL"]}:
            raise SystemExit(f"{key} must select only the configured native origin.")
        native.update(chosen)
        overlays.extend(["-f", overlay])

    if war_room is not None or case_review is not None or case_task is not None:
        identity_path = directory / "native-identity.json"
        require_private(identity_path)
        identity = json.loads(identity_path.read_text())
        if (
            identity["tenant_id"] != matches[0]["tenant_id"]
            or identity["user_id"] != matches[0]["upstream_user_id"]
        ):
            raise SystemExit("Platform identity does not match the native binding.")

    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PLATFORM_", "SPIRITHUB_", "COMPOSE_"))
    }
    command = (
        ["config", "--quiet"]
        if check
        else [
            "up",
            "--pull",
            "never",
            "--no-deps",
            "--force-recreate",
            "--wait",
            "platform-api",
        ]
    )
    subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(directory / "platform.env"),
            "-f",
            "compose.yaml",
            *overlays,
            *command,
        ],
        cwd=Path(__file__).resolve().parent,
        env=env | native,
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--war-room", type=Path, help="Private War Room origin file")
    parser.add_argument("--case-task", type=Path, help="Private human task origin file")
    parser.add_argument(
        "--case-review", type=Path, help="Private case review origin file"
    )
    parser.add_argument(
        "--check", action="store_true", help="Validate without starting services"
    )
    args = parser.parse_args()
    activate(
        args.directory.resolve(strict=True),
        war_room=args.war_room,
        case_review=args.case_review,
        case_task=args.case_task,
        check=args.check,
    )
