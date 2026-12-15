"""Bind one local platform user to the existing trusted investigation read context."""

import argparse
import asyncio
import fcntl
import json
import os
import stat
from pathlib import Path
from uuid import UUID


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def private_file(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW, 0o600)
    info = os.fstat(fd)
    if not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600):
        os.close(fd)
        raise SystemExit("Expected a private owner-only file (0600).")
    return os.fdopen(fd, "r+b" if flags & os.O_RDWR else "rb")


def read(path):
    with private_file(path, os.O_RDONLY) as stream:
        return stream.read().decode()


def bind(directory, path, stream):
    from spirithub.config import Settings
    from spirithub.soc.bridge import SocBridge

    platform = json.loads(read(directory / "platform-user.json"))
    native = json.loads(read(directory / "native-identity.json"))
    require(set(platform) == {"user_id"} and set(native) == {"user_id", "tenant_id"},
            "Unexpected identity fields.")
    entries = read(directory / "native.env").splitlines()
    env = dict(line.split("=", 1) for line in entries)
    require(len(entries) == 3 and set(env) == {
        "SPIRITHUB_SOC_HTTP_BASE_URL", "SPIRITHUB_SOC_HTTP_TRUSTED_READS", "SPIRITHUB_SOC_TENANT_ID",
    } and env["SPIRITHUB_SOC_HTTP_TRUSTED_READS"] == "true", "Expected trusted GET only.")
    local = UUID(platform["user_id"])
    upstream = UUID(native["user_id"])
    tenant = UUID(native["tenant_id"])
    require(tenant == UUID(env["SPIRITHUB_SOC_TENANT_ID"]), "Native tenant mismatch.")
    settings = Settings(
        _env_file=None,
        soc_http_base_url=env["SPIRITHUB_SOC_HTTP_BASE_URL"],
        soc_tenant_id=tenant,
        soc_http_credentials_file=path,
        soc_http_trusted_reads=True,
        soc_http_trusted_origin=None,
    )
    users = [{"local_user_id": str(local), "upstream_user_id": str(upstream),
              "tenant_id": str(tenant)}]
    marker = directory / "bridge-ready"
    current = json.load(stream)
    if current == [] and not marker.exists():
        # Keep the inode for a read-only single-file bind mount. The API loads it at startup.
        stream.seek(0)
        stream.write((json.dumps(users) + "\n").encode())
        stream.truncate()
        stream.flush()
        os.fsync(stream.fileno())
    else:
        require(current == users, "Existing bindings preserved. Check the selected profile.")
    require(json.loads(read(path)) == users, "Binding readback failed.")
    bridge = SocBridge(settings)
    try:
        require(bridge.matches_file_owner(local, upstream, tenant), "Identity binding mismatch.")
    finally:
        asyncio.run(bridge.aclose())
    try:
        with private_file(marker, os.O_RDWR | os.O_CREAT | os.O_EXCL) as ready:
            ready.write(b"ready\n")
    except FileExistsError:
        require(read(marker) == "ready\n", "Unexpected readiness marker.")
    print("Trusted GET mapping verified. Load the API with the bridge configuration.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--init", action="store_true", help="Only prepare an empty mount if absent.")
    args = parser.parse_args()
    os.umask(0o077)
    directory = args.directory.absolute()
    info = directory.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700, "Expected a private batch directory (0700).")
    path = directory / "users.json"
    try:
        with private_file(path, os.O_RDWR | os.O_CREAT | os.O_EXCL) as stream:
            stream.write(b"[]\n")
    except FileExistsError:
        pass
    with private_file(path, os.O_RDWR) as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        if args.init:
            require(isinstance(json.load(stream), list), "Expected a JSON array.")
            print("Mount file present. Existing bindings preserved.")
        else:
            bind(directory, path, stream)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, ImportError, KeyError, AttributeError) as exc:
        raise SystemExit(f"Bridge preparation failed ({type(exc).__name__}).") from None
