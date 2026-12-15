"""Read only the local native API. Never print response bodies or case identifiers."""

import json
import stat
import sys
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from uuid import UUID

from prepare import HERE, require


def verify(directory):
    profile = dict(
        line.split("=", 1)
        for line in (directory / "native-compose.env").read_text().splitlines()
    )
    require(profile["NATIVE_BIND"] == "127.0.0.1", "Expected loopback HTTP")

    def get(path, expected=200):
        connection = HTTPConnection(
            profile["NATIVE_BIND"],
            int(profile["NATIVE_HOST_PORT"]),
            timeout=float(profile["NATIVE_READ_TIMEOUT_SECONDS"]),
        )
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            require(
                response.status == expected, f"Unexpected GET status {response.status}"
            )
            return json.loads(response.read())
        finally:
            connection.close()

    get("/livez")
    get("/readyz")
    schema = get("/openapi.json")
    contract = json.loads(
        (HERE.parents[3] / "docs/integration/case-war-room.openapi.json").read_bytes()
    )
    (route,) = contract["paths"]
    require(
        schema["paths"][route] == contract["paths"][route]
        and all(
            schema["components"]["schemas"].get(k) == v
            for k, v in contract["components"]["schemas"].items()
        ),
        "War Room contract differs",
    )
    invalid = get(route.replace("{case_id}", "%7Bcase_id%7D"), 422)
    require(
        any(
            issue.get("loc") == ["path", "case_id"] and issue["type"].startswith("uuid")
            for issue in invalid["detail"]
        ),
        "Expected UUID path validation",
    )
    cases = "/api/v1/socai2/cases"
    page = get(cases)
    require(
        isinstance(page["items"], list)
        and (page["items"] or (page["total"] == 0 and page["next_cursor"] is None)),
        "Check case list",
    )
    print("Native health, War Room contract, UUID validation and case list passed")
    selected = directory / "service-case.json"
    if not selected.exists():
        print("Same-case verification pending 06 handoff")
        return
    require(
        not selected.is_symlink() and stat.S_IMODE(selected.stat().st_mode) == 0o600,
        "Expected private case handoff",
    )
    case_id = UUID(json.loads(selected.read_bytes())["case_id"])
    detail = get(f"{cases}/{case_id}")
    room = get(route.format(case_id=case_id))
    require(
        UUID(detail["case"]["id"]) == UUID(room["case_id"]) == case_id,
        "Case ID mismatch",
    )
    print("Same-case detail and War Room identity passed")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: verify.py PRIVATE_BATCH_DIRECTORY")
    try:
        verify(Path(sys.argv[1]))
    except (
        OSError,
        HTTPException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        raise SystemExit(f"Local read failed ({type(exc).__name__})") from None
