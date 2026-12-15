"""Direct checks of the local, non-networked management boundary."""

import json
from zoneinfo import ZoneInfo

import manage
import pytest


def test_read_only_defaults_and_installed_boundary(monkeypatch, capsys):
    class NotConfigured(manage.Station):
        def __init__(self, _):
            self.zone = ZoneInfo("Asia/Shanghai")
            self.env = {}

        def command(self, *args, **kwargs):
            raise AssertionError("no control command without a schedule mount")

        def read(self):
            return {"tasks": {"alert": {}}}

    monkeypatch.setattr(manage, "Station", NotConfigured)
    argv = ["--config", __file__, "--json"]
    assert manage.main(argv) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["history"]["actions"] == ["status"] and data["timezone"] == "UTC"
    assert data["subjects"]["alert"]["actions"] == ["read"]
    assert manage.main([*argv, "history", "run-now"]) == 1
    assert json.loads(capsys.readouterr().out)["accepted"] is False


@pytest.mark.parametrize(
    "args",
    [
        ["list", "disable"],
        ["history", "check", "--seconds", "1"],
        ["history", "interval", "--seconds", "0"],
        ["history", "interval"],
    ],
)
def test_wrong_scope_is_rejected(args):
    with pytest.raises(SystemExit) as exc:
        manage.main(["--config", __file__, *args])
    assert exc.value.code == 2


def test_only_expected_status_fields_and_utc():
    item = manage.unconfigured("unknown", "write_unconfirmed")
    item["last_checked_at"] = "2026-10-01T09:00:00+08:00"
    view = manage.inventory({}, manage.verify_receipt(item))
    visible = manage.render(view, ZoneInfo("Asia/Shanghai"))
    assert "09:00:00" in visible and "Asia/Shanghai" in visible and "禁止重复发起" in visible
    assert view["history"]["last_checked_at"] == "2026-10-01T01:00:00+00:00"
    with pytest.raises(ValueError):
        manage.verify_receipt({**item, "extra": 1})


def test_nested_mount_priority(tmp_path):
    nested = {"Type": "bind", "Source": str(tmp_path), "RW": True}
    paths = {"/private": {"Type": "bind", "Source": str(tmp_path), "RW": False}, "/private/output": nested}
    assert manage.mount(paths, "/private/input") == tmp_path / "input"
    assert manage.mount(paths, "/private/output", writable=True) == tmp_path
    with pytest.raises(ValueError):
        manage.mount(paths, "/private/output")
