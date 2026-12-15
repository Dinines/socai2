"""Create a private local profile once. Never rotate an existing credential."""

import os
import secrets
import sys
from pathlib import Path

os.umask(0o077)
directory = Path(sys.argv[1]).resolve(strict=True)
if directory.stat().st_mode & 0o077 or directory.stat().st_uid != os.getuid():
    raise SystemExit("Use an owner-only private directory.")
template = Path(__file__).with_name("platform.example.env").read_text()
with (directory / "platform.env").open("x") as file:
    file.write(template)
    file.write(f"PLATFORM_PRIVATE_DIR={directory}\n")
    file.write(f"PLATFORM_DB_PASSWORD={secrets.token_hex(32)}\n")
    file.write(f"PLATFORM_JWT_SIGNING_KEY={secrets.token_hex(48)}\n")
