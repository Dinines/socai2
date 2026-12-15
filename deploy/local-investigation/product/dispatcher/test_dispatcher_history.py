"""Check the local selector and overlay without inspecting any service or credentials."""

import hashlib
import importlib.util
import json
import secrets
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("dispatcher_prepare", HERE / "prepare.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


def write(path, value):
    path.write_text(value if isinstance(value, str) else json.dumps(value))
    path.chmod(0o600)
    return path


@pytest.fixture
def selection(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    root.chmod(0o700)
    monkeypatch.setattr(prepare, "PRIVATE", root)
    assets = root / "source/services/api/app/socai2"
    assets.mkdir(parents=True)
    for name in prepare.CFG["policy_assets"]:
        (assets / name).touch()
    memory = json.loads((prepare.ROOT / prepare.CFG["profile"]).read_bytes())
    assert memory["use_history"] is False
    write(root / "memory.json", {**memory, "use_history": True})
    example = HERE.parents[1] / "investigation-history-profile.example.json"
    write(root / "history.json", example.read_text())
    return write(root / "history.toml", (HERE / "history.example.toml").read_text())


def test_selected_overlay_keeps_default_and_fingerprints_both_files(selection):
    kit = selection.parent
    before = prepare.overlay(kit)
    bindings, fingerprints = prepare.history_bindings(selection)
    patch = prepare.overlay(kit, bindings)["services"][prepare.SERVICE]
    assert prepare.overlay(kit) == before
    assert prepare.HISTORY not in before["services"][prepare.SERVICE]["environment"]
    assert patch["environment"] == {
        **prepare.CFG["environment"],
        prepare.HISTORY: bindings["history"]["target"],
    }
    assert prepare.SHARED not in patch["environment"]
    assert all(m["read_only"] for m in patch["volumes"])
    assert fingerprints == [
        hashlib.sha256((kit / name).read_bytes()).hexdigest()
        for name in ("memory.json", "history.json")
    ]
    with pytest.raises(SystemExit, match="conflicts"):
        prepare.check_targets(
            {"volumes": [{"target": bindings["history"]["target"]}]}, before, bindings
        )


def test_key_requires_exact_binding_and_is_never_rendered(selection):
    file = selection.with_name("history.json")
    native = json.loads(file.read_bytes())
    target = "/run/investigation-history/vector.key"
    native["vector"]["api_key_file"] = target
    write(file, native)
    with pytest.raises(SystemExit, match="key binding"):
        prepare.history_bindings(selection)
    write(
        selection,
        selection.read_text()
        + f'\n[vector_key]\nsource="vector.key"\ntarget="{target}"\n',
    )
    with pytest.raises(SystemExit, match="Private input"):
        prepare.history_bindings(selection)
    value = secrets.token_hex(32)
    write(selection.with_name("vector.key"), value)
    bindings, _ = prepare.history_bindings(selection)
    assert bindings["vector_key"]["read_only"]
    assert value not in json.dumps(prepare.overlay(selection.parent, bindings))


def test_manifest_is_required_only_for_reference_and_byte_bound(selection):
    folder = selection.parent
    file = folder / "history.json"
    original = json.loads(file.read_bytes())
    require_reference = {**original["history"], "source": "alert_reference"}
    write(file, {**original, "history": require_reference})
    with pytest.raises(SystemExit, match="manifest binding"):
        prepare.history_bindings(selection)
    target = "/run/investigation-history/manifest.json"
    write(
        selection,
        selection.read_text()
        + f'\n[manifest]\nsource="manifest.json"\ntarget="{target}"\n',
    )
    with pytest.raises(SystemExit, match="Private input"):
        prepare.history_bindings(selection)
    private = secrets.token_hex(32)
    manifest = write(folder / "manifest.json", {"profile_sha256": private})
    mounts, expected = prepare.history_bindings(selection)
    overlay = prepare.overlay(folder, mounts)
    service = overlay["services"][prepare.SERVICE]
    assert service["environment"][prepare.MANIFEST] == target
    assert [v for v in service["volumes"] if v["target"] == target] == [
        prepare.bind(manifest, target)
    ]
    assert private not in json.dumps(overlay)
    assert expected[-1] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    write(manifest, manifest.read_text() + "\n")
    assert prepare.history_bindings(selection)[1][-1] != expected[-1]
    write(file, original)
    with pytest.raises(SystemExit, match="manifest binding"):
        prepare.history_bindings(selection)


def test_reject_changed_capacity_or_sync(selection):
    file = selection.with_name("history.json")
    native = json.loads(file.read_bytes())
    native["history"]["sync_after_adopted_triage"] = True
    write(file, native)
    with pytest.raises(SystemExit, match="synchronization"):
        prepare.history_bindings(selection)
    native["history"]["sync_after_adopted_triage"] = False
    write(file, native)
    file = selection.with_name("memory.json")
    memory = json.loads(file.read_bytes())
    memory["max_packet_bytes"] += 1
    write(file, memory)
    with pytest.raises(SystemExit, match="Only history"):
        prepare.history_bindings(selection)
