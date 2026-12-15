"""Read-only preflight for a selected local directory. No user creation or data export."""

import argparse
import json
import os
import subprocess
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from uuid import UUID

from prepare import HERE, require
from prepare_war_room import read


def selection(profile, context):
    require(
        set(profile) == {"tenant_id", "user_ids"}
        and isinstance(profile["user_ids"], list)
        and profile["user_ids"]
        and UUID(profile["tenant_id"]) == UUID(context["tenant_id"]),
        "Select a nonempty owner directory for the native tenant",
    )
    users = tuple(UUID(value) for value in profile["user_ids"])
    require(len(set(users)) == len(users), "Duplicate owner selection")
    return users


def platform_query(users):
    ids = ",".join(f"'{UUID(str(value))}'" for value in users)
    return (
        "BEGIN READ ONLY; "
        f"SELECT count(*)={len(users)} FROM public.users WHERE is_active AND id IN ({ids}); "
        "ROLLBACK;"
    )


# Only the explicit UUIDs are checked. The active War Room actor is not a projection.
PROJECTION = """
    SELECT count(*)=cardinality($1::uuid[]) FROM public.users
     WHERE id=ANY($1::uuid[]) AND tenant_id=$2 AND is_active IS FALSE
       AND preferences->'socai2_owner_projection'->>'provider'='spirithub'
       AND jsonb_typeof(preferences->'socai2_owner_projection'->'display_name')='string'
       AND btrim(preferences->'socai2_owner_projection'->>'display_name')<>''
"""
NATIVE_CHECK = """
import asyncio, asyncpg, json, os, sys
from pathlib import Path
from uuid import UUID

async def verify():
    query, profile = json.load(sys.stdin)
    tenant = UUID(profile['tenant_id'])
    context = json.loads(Path(os.environ['SOCAI2_HTTP_CONTEXT_FILE']).read_bytes())
    if UUID(context['tenant_id']) != tenant:
        raise SystemExit(1)
    url = os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://')
    conn = await asyncpg.connect(url)
    try:
        async with conn.transaction(readonly=True):
            if await conn.fetchval(query, [UUID(i) for i in profile['user_ids']], tenant):
                print('verified')
    finally:
        await conn.close()

asyncio.run(verify())
"""


def docker(*args, payload=""):
    return subprocess.check_output(
        ["docker", *args], input=payload, text=True, stderr=subprocess.DEVNULL, timeout=30
    ).strip()


def verify(site, source, serving):
    require(
        site.resolve().parent == HERE.parents[3] / ".local/validation"
        and source.is_absolute()
        and source.resolve() == source
        and source.is_relative_to(site.resolve().parent),
        "Use the private local site and an absolute private directory path",
    )
    settings = dict(
        line.split("=", 1)
        for line in read(site / "native-compose.env").decode().splitlines()
        if line
    )
    context = json.loads(read(Path(settings["NATIVE_SITE"]) / "config/context.json"))
    profile = json.loads(read(source))
    users = selection(profile, context)
    require(
        docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").startswith("unix:")
        and not os.getenv("DOCKER_HOST", "unix:").startswith(("tcp:", "ssh:", "http:")),
        "Use the local Docker instance",
    )

    def service(env, compose, name):
        value = docker("compose", "--env-file", str(site / env), "-f", str(compose),
                       "ps", "-q", name)
        require(len(value.splitlines()) == 1, "Expected one running local service")
        return value

    db = service("platform.env", HERE.parent / "platform/compose.yaml", "platform-db")
    api = service("native-compose.env", HERE / "compose.yaml", "investigation-v2-http")
    result = docker(
        "exec", "-i", db, "sh", "-c",
        'psql -XqtA -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"',
        payload=platform_query(users),
    )
    require(result == "t", "Not every selected platform account is enabled")
    result = docker("exec", "-i", api, "python", "-B", "-c", NATIVE_CHECK,
                    payload=json.dumps([PROJECTION, profile]))
    require(result == "verified", "The selected native projections are incomplete")
    if serving:
        require(settings["NATIVE_BIND"] == "127.0.0.1", "Local HTTP binding required")
        client = HTTPConnection(
            settings["NATIVE_BIND"], int(settings["NATIVE_HOST_PORT"]),
            timeout=float(settings["NATIVE_READ_TIMEOUT_SECONDS"]),
        )
        try:
            for user in users:
                client.request("GET", f"/api/v1/socai2/people?user_id={user}&limit=1")
                response = client.getresponse()
                require(response.status == 200, "Native directory unavailable")
                page = json.loads(response.read())
                require(
                    page["total"] == 1 and len(page["items"]) == 1
                    and UUID(page["items"][0]["id"]) == user,
                    "Directory selection does not match",
                )
        finally:
            client.close()
    print("Verified selected local platform users and native owner projections")
    if serving:
        print("Verified native directory readback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--serving", action="store_true")
    args = parser.parse_args()
    try:
        verify(args.site, args.source, args.serving)
    except (OSError, AttributeError, KeyError, TypeError, ValueError, subprocess.SubprocessError,
            HTTPException):
        raise SystemExit("Check the private selection and both local services") from None
