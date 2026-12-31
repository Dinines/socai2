"""Raise only the investigation query limits selected for the 21 rollout."""

import re

import tomllib

_FIELDS = {
    "case": ("max_tool_calls",),
    "alert_basic": ("max_tool_calls",),
    "incident_diagnosis": ("max_tool_calls", "max_rows_per_query"),
}
_HEADER = re.compile(r"^[ \t]*\[[ \t]*(\w+)[ \t]*\][ \t]*(?:#.*)?$")
_SETTING = re.compile(r"^[ \t]*(\w+)[ \t]*=[ \t]*([+\-\w]+)[ \t]*(?:#.*)?$")


def _limits(raw: str) -> dict[tuple[str, str], int]:
    policy = tomllib.loads(raw)
    limits = {}
    for section, keys in _FIELDS.items():
        table = policy.get(section)
        for key in keys:
            value = table.get(key) if isinstance(table, dict) else None
            if type(value) is not int or value < 0:
                raise ValueError(f"Missing or invalid limit {section}.{key}")
            limits[section, key] = value
    return limits


def upgrade(current: str, reference: str) -> str:
    """Preserve the live file's formatting and reject ambiguous edits."""
    live = _limits(current)
    expected = tomllib.loads(current)
    changes = {}
    for field, floor in _limits(reference).items():
        if live[field] < floor:
            section, key = field
            expected[section][key] = changes[field] = floor
    if not changes:
        return current

    section = ""
    lines = current.splitlines(keepends=True)
    for index, line in enumerate(lines):
        body = line.rstrip("\r\n")
        if body.lstrip().startswith("["):
            header = _HEADER.fullmatch(body)
            section = header[1] if header else ""
        elif setting := _SETTING.fullmatch(body):
            field = (section, setting[1])
            if field in changes:
                start, end = setting.span(2)
                lines[index] = line[:start] + str(changes.pop(field)) + line[end:]

    result = "".join(lines)
    if changes or tomllib.loads(result) != expected:
        raise ValueError("Cannot safely update query limits in this TOML layout")
    return result
