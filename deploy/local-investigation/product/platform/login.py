"""Bootstrap only an uninitialized local platform, or verify an existing login."""

import argparse
import json
import os
import secrets
from ipaddress import IPv4Address
from pathlib import Path
from uuid import UUID

import httpx


def require(ok: bool, message: str) -> None:
    if not ok:
        raise SystemExit(message)


def private_json(path: Path, value: dict) -> None:
    with path.open("x") as writer:
        json.dump(value, writer)
        writer.write("\n")


def check_login(directory: Path, initialize: bool, via_web: bool) -> None:
    profile = directory / "platform.env"
    user = directory / "platform-user.json"
    login = directory / "platform-login.json"
    for path in [directory, profile, login, user]:
        if path.exists():
            require(
                not path.is_symlink()
                and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077,
                "Check private file permissions.",
            )
    env = dict(
        line.split("=", 1)
        for line in profile.read_text().splitlines()
        if line and not line.startswith("#")
    )
    host = env["PLATFORM_HOST"]
    require(IPv4Address(host).is_loopback, "A loopback API is required.")
    origin = env["PLATFORM_WEB_ORIGIN"]
    web = httpx.URL(origin)
    require(
        web.scheme == "http"
        and web.host == host
        and not web.userinfo
        and web.raw_path == b"/"
        and not web.fragment,
        "Expected the local Web origin.",
    )
    url = origin if via_web else f"http://{host}:{int(env['PLATFORM_HOST_PORT'])}"
    with httpx.Client(
        base_url=url,
        headers={"Origin": origin},
        trust_env=False,
        timeout=float(env["PLATFORM_TIMEOUT"]),
    ) as client:

        def request(method: str, path: str, expected: int = 200, **kwargs) -> dict:
            result = client.request(method, path, **kwargs)
            require(
                result.status_code == expected,
                f"{method} {path} failed ({result.status_code}).",
            )
            return result.json() if expected in (200, 201) else {}

        if not via_web:
            request("GET", "/health/live")
        request("GET", "/api/v1/auth/me", 401)
        status = "/api/v1/setup/status"
        pending = request("GET", status)["administrator_setup_required"]
        if pending:
            require(
                initialize and not login.exists() and not user.exists(),
                "First setup requires --initialize and an unused local identity.",
            )
            credentials = {
                "username": "local-" + secrets.token_hex(6),
                "password": secrets.token_urlsafe(32) + "aA1!",
            }
            private_json(login, credentials)
            first = request(
                "POST",
                "/api/v1/setup/administrator",
                201,
                json={**credentials, "display_name": credentials["username"]},
            )
            request("POST", "/api/v1/auth/logout", 204)
            require(
                request("GET", status)["administrator_setup_required"] is False,
                "Setup did not persist.",
            )
        require(login.is_file(), "Existing login is required. No credentials changed.")
        credentials = json.loads(login.read_text())
        require(set(credentials) == {"username", "password"}, "Invalid login file.")
        result = request("POST", "/api/v1/auth/login", json=credentials)
        try:
            current = request(
                "GET",
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer " + result["access_token"]},
            )
            require(
                current == result["user"]
                and current["username"] == credentials["username"]
                and "investigations.read" in current["permissions"],
                "Login check failed.",
            )
            if pending:
                require(first["user"]["id"] == current["id"], "Setup identity differs.")
            identity = {"user_id": str(UUID(current["id"]))}
            if user.exists():
                require(
                    json.loads(user.read_text()) == identity, "Bound identity changed."
                )
            else:
                private_json(user, identity)
            refreshed = request("POST", "/api/v1/auth/refresh")
            require(
                request(
                    "GET",
                    "/api/v1/auth/me",
                    headers={"Authorization": "Bearer " + refreshed["access_token"]},
                )
                == current,
                "Refresh identity differs.",
            )
        finally:
            request("POST", "/api/v1/auth/logout", 204)
        request("POST", "/api/v1/auth/refresh", 401)
        endpoint = "Web" if via_web else "API"
        print(
            f"{endpoint} setup, anonymous denial, login, identity, permission, refresh and logout OK."
        )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--initialize", action="store_true")
    mode.add_argument("--via-web", action="store_true")
    args = parser.parse_args()
    check_login(args.directory, args.initialize, args.via_web)
