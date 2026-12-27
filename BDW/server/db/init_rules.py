"""Build the private, standalone PostgreSQL site SQL from four offline rule files."""

import argparse
import ipaddress
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

COLUMNS = {
    "0508_file_black_list": "id file_name md5 created_timestamp status file_path scope category device_id",
    "0508_command_rule_list": "id command created_timestamp status level description",
    "0511_investigation_module": "id name description base_64_command scope para category introduction col_detail",
    "alert_template": "id desc category command_encoded",
}

TEMPLATE = HERE / "001_bdw.sql.in"


TABLES = {
    "0508_command_rule_list",
    "0508_device",
    "0508_file_black_list",
    "0508_ip_black_list",
    "0508_ip_white_list",
    "0508_license_management",
    "0511_investigation_module",
    "0514_device_traffic",
    "0531_inv_task_all",
    "agent_heartbeat",
    "alert",
    "alert_template",
    "incident",
    "t_agent",
    "t_attachment",
}
SEEDED = {
    "0508_command_rule_list",
    "0508_file_black_list",
    "0508_ip_black_list",
    "0508_license_management",
    "0511_investigation_module",
    "alert_template",
}


_LISTS = {"file_check_list": 2048, "file_watch_list": 2048, "file_check_extension": 256}
_PATHS = ("sys_module", "rc_d")
DEFAULT_KEYS = frozenset((*_LISTS, *_PATHS))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON key")
    return result


def read(path, private=False):
    require(path.is_file() and not path.is_symlink(), "expected regular file")
    if private:
        require(path.stat().st_mode & 0o077 == 0, "input file must be private (0600)")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def validate(c):
    require(isinstance(c, dict) and set(c) == {"schema", "new_devices"}, "invalid site")
    name = c["schema"]
    require(
        re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name)
        and not name.startswith("pg_")
        and name not in {"public", "socai2", "information_schema", "postgres", "template0", "template1"},
        "invalid dedicated schema name",
    )
    defaults = c["new_devices"]
    require(isinstance(defaults, dict) and defaults.keys() == DEFAULT_KEYS, "invalid defaults")


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}", value
    ):
        raise ValueError("Invalid identifier")
    return value


def license_fields(data):
    if set(data) != {
        "license_guid",
        "unvalid_timestamp",
        "license_capacity",
        "license_consumption",
    }:
        raise ValueError("Invalid license fields")
    guid = _identifier(data["license_guid"])
    expiry = data["unvalid_timestamp"]
    capacity = data["license_capacity"]
    used = data["license_consumption"]
    if not (
        _integer(expiry, 1, 253402300799999)
        and _integer(capacity, 1, 2147483647)
        and _integer(used, 0, capacity - 1)
    ):
        raise ValueError("Invalid license limits")
    return guid, expiry, capacity, used


def _csv(key, values):
    limit = _LISTS[key]
    if not isinstance(values, list) or not 1 <= len(values) <= limit:
        raise ValueError("Invalid device list")
    for value in values:
        if not isinstance(value, str) or not 1 <= len(value) <= limit:
            raise ValueError("Invalid device list item")
        if key == "file_check_extension":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_+-]*", value):
                raise ValueError("Invalid file extension")
        elif (
            not value.startswith("/")
            or "," in value
            or not value.isprintable()
            or value != value.strip()
            or any(part in (".", "..") for part in value.split("/"))
        ):
            raise ValueError("Invalid absolute directory")
    result = ",".join(values)
    if len(result) > limit or len(set(values)) != len(values):
        raise ValueError("Duplicate or oversized device list")
    return result


def device_value(key, value):
    if key in _PATHS:
        if not isinstance(value, str) or len(value) > 255:
            raise ValueError("Invalid inventory directory")
        return _csv("file_check_list", [value])
    return _csv(key, value)


def read_baseline(path):
    ddl = path.read_text(encoding="utf-8")
    names = re.findall(r'^CREATE TABLE :"bdw_schema"\."(\w+)"', ddl, re.MULTILINE)
    inserts = re.findall(r'^INSERT INTO :"bdw_schema"\."(\w+)"', ddl, re.MULTILINE)
    require(
        set(names) == TABLES
        and set(inserts) == SEEDED
        and len(re.findall(r"(?im)^\s*CREATE\s+TABLE\b", ddl)) == len(TABLES)
        and len(re.findall(r"(?im)^\s*INSERT\s+INTO\b", ddl)) == len(SEEDED)
        and ddl.splitlines().count("BEGIN;") == ddl.splitlines().count("COMMIT;") == 1
        and not re.search(r"^@@", ddl, re.MULTILINE)
        and ddl.rstrip().endswith("COMMIT;"),
        "unexpected baseline DDL",
    )
    return ddl


def literal(value):
    """Quote one scalar. Keep data and psql commands on separate physical lines."""
    if value is None:
        return "NULL"
    if type(value) is int:
        return str(value)
    if type(value) is bool:
        return str(int(value))
    require(isinstance(value, str) and "\0" not in value, "invalid field type")
    value = value.replace("\\", "\\\\").replace("'", "''")
    return (
        "E'"
        + value.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        + "'"
    )


def render(site, license_data, black_ip, snapshot):
    validate(site)
    _, expiry, capacity, used = license_fields(license_data)
    require(used == 0, "fresh installation must start with zero consumption")
    require(set(snapshot) == set(COLUMNS), "unexpected rule inputs")
    values = {
        "schema": site["schema"],
        "black_ip": literal(str(ipaddress.IPv4Address(black_ip))),
        "guid": literal(license_data["license_guid"]),
        "expiry": str(expiry),
        "capacity": str(capacity),
        "defaults": "\n".join(
            f'ALTER TABLE :"bdw_schema"."0508_device" ALTER COLUMN "{column}" '
            f"SET DEFAULT {literal(device_value(column, value))};"
            for column, value in sorted(site["new_devices"].items())
        ),
    }
    for name, cols in COLUMNS.items():
        keys = cols.split()
        rows = snapshot[name]
        require(
            isinstance(rows, list)
            and all(
                isinstance(row, dict)
                and set(row) == set(keys)
                and type(row["id"]) is int
                for row in rows
            ),
            "invalid input fields",
        )
        ids = {row["id"] for row in rows}
        require(len(ids) == len(rows), "duplicate rule id")
        values["next_" + name] = str(max(0, max(ids, default=0)) + 1)
        if not rows:
            fields = ", ".join(f'"{key}"' for key in keys)
            values[name] = f'SELECT {fields} FROM :"bdw_schema"."{name}" WHERE false;'
            continue
        records = [
            "  (" + ", ".join(literal(row[key]) for key in keys) + ")"
            for row in sorted(rows, key=lambda r: r["id"])
        ]
        values[name] = "VALUES\n" + ",\n".join(records) + ";"

    sql = TEMPLATE.read_text(encoding="utf-8")
    pattern = r"@@(\w+)@@"
    require(set(re.findall(pattern, sql)) == set(values), "invalid SQL template")
    # Substitute only template slots. Do not expand a token within imported text.
    return re.sub(pattern, lambda m: values[m[1]], sql)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--rules", type=Path, required=True, help="directory of four JSON arrays"
    )
    cli.add_argument("--input", type=Path, required=True, help="private site inputs")
    cli.add_argument("--out", type=Path, required=True, help="new db/001_bdw.sql")
    args = cli.parse_args()
    site = read(args.input / "site.json", private=True)
    license_data = read(args.input / "license.json", private=True)
    ip = read(args.input / "rules.json", private=True)["default_black_ip"]
    snapshot = {
        name: read(args.rules / (name + ".json"), private=True)
        for name in COLUMNS
    }
    sql = render(site, license_data, ip, snapshot)
    with args.out.open("x", encoding="utf-8") as handle:
        handle.write(sql)
    read_baseline(args.out)
    print("site_sql_ready")


if __name__ == "__main__":
    try:
        main()
    except (
        KeyError,
        TypeError,
        ValueError,
        OSError,
    ):
        sys.exit(
            "Site SQL creation failed. Check private input files and output location."
        )
