"""Exercise the explicit V2 packaging path before a release commit exists."""

import io
import json
import tarfile

import prepare_processing_release as release
import pytest


def snapshot(*, omit=None, extra=None):
    names = release.INVESTIGATION_FILES | release.REQUIRED_RUNTIME
    if omit:
        names.remove(omit)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name in sorted(names):
            archive.add(release.ROOT / name, name, recursive=False)
        if extra:
            archive.addfile(tarfile.TarInfo(extra))
    return stream.getvalue()


def test_v2_frozen_bundle_is_separate_from_the_processing_profile(tmp_path, monkeypatch):
    commit = "1" * 40
    source = snapshot()

    def git(command, **kwargs):
        assert kwargs["cwd"] == release.ROOT
        if command[1] == "rev-parse":
            return commit
        assert command[:5] == ["git", "archive", "--format=tar", commit, "--"]
        assert set(command[5:]) == set(release.INVESTIGATION_ROOTS) | release.INVESTIGATION_FILES
        return source

    monkeypatch.setattr(release.subprocess, "check_output", git)
    directory = release.build_investigation(commit, tmp_path)
    assert release.build_investigation(commit, tmp_path) == directory
    manifest = json.loads((directory / "manifest.json").read_bytes())
    assert manifest["format"] == "socai2.investigation-release.v2"
    assert manifest["source_commit"] == commit
    with tarfile.open(directory / "release.tar.gz") as files:
        for path, item in manifest["files"].items():
            assert release.sha256(files.extractfile(path).read()) == item["sha256"]
    with pytest.raises(ValueError, match="differs from HEAD"):
        release.build_investigation("2" * 40, tmp_path)


@pytest.mark.parametrize("omit", [
    "deploy/local-investigation/incident-synthesis-v5.example.toml",
    "services/api/app/socai2/incident_synthesis_v5.py",
    "services/api/app/socai2/incident_member_scopes.py",
    "services/api/app/socai2/incident_synthesis_refs.py",
    "services/agents/app/investigation_v2/memory_graph.py",
    "services/api/app/socai2/investigation_task_memory.py",
    "services/api/app/socai2/case_history_memory.json",
    "services/api/migrations/137_socai2_human_assessment.sql",
])
def test_missing_runtime_member_stops_freezing(omit):
    with (tarfile.open(fileobj=io.BytesIO(snapshot(omit=omit))) as archive,
          pytest.raises(ValueError, match="Incomplete")):
        release.investigation_files(archive)


@pytest.mark.parametrize("extra", [".local/profile.json", "services/api/app/../secret.py", "private/key"])
def test_external_material_rejected(extra):
    with tarfile.open(fileobj=io.BytesIO(snapshot(extra=extra))) as archive, pytest.raises(ValueError):
        release.investigation_files(archive)
