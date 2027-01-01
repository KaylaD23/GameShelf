from __future__ import annotations

import json
from pathlib import Path

import pytest

import prepare_build_emulators as builder


def test_build_targets_have_official_updater_and_profile():
    from core import EMULATORS
    profiles = {item.key for item in EMULATORS}
    assert set(builder.BUILD_TARGETS) <= profiles
    assert set(builder.BUILD_TARGETS) <= set(builder.TARGET_BY_KEY)
    assert len(builder.BUILD_TARGETS) == 9


def test_build_downloads_only_allowlisted_releases_and_stages_atomically(tmp_path, monkeypatch):
    from core import EMULATORS
    profiles = {item.key: item for item in EMULATORS}
    calls = []

    def fake_check(key, channel):
        calls.append(("check", key, channel))
        return {"key": key, "release_page": f"https://official.invalid/{key}"}

    def fake_install(key, release, base):
        calls.append(("install", key))
        root = Path(base) / "Emulators" / "Managed" / key / "1.0"
        root.mkdir(parents=True)
        exe_name = "pcsx2-qt.exe" if key == "pcsx2" else profiles[key].executable
        exe = root / exe_name
        exe.write_bytes(b"test executable")
        (root / "gameshelf-install.json").write_text(
            json.dumps({"sha256": "test-hash", "version": "1.0"}), encoding="utf-8"
        )
        return str(exe), "1.0"

    monkeypatch.setattr(builder, "check_update", fake_check)
    monkeypatch.setattr(builder, "install_update", fake_install)
    destination = tmp_path / "dist" / "GameShelf" / "Emulators"
    manifest = builder.prepare(destination)

    assert destination.is_dir()
    assert len(manifest["emulators"]) == 9
    assert {entry[1] for entry in calls if entry[0] == "check"} == set(builder.BUILD_TARGETS)
    assert all((destination / profiles[key].folder).exists() for key in builder.BUILD_TARGETS)
    assert json.loads((destination / "GAMESHELF_EMULATORS.json").read_text())["schema"] == 1
    assert not list(destination.parent.glob(".gameshelf-build-emulators-*"))


def test_existing_build_destination_is_never_overwritten(tmp_path):
    destination = tmp_path / "Emulators"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("preserve")
    with pytest.raises(FileExistsError):
        builder.prepare(destination)
    assert marker.read_text() == "preserve"


def test_failed_download_does_not_publish_partial_emulator_tree(tmp_path, monkeypatch):
    def fail_check(key, channel):
        raise RuntimeError("simulated network failure")

    monkeypatch.setattr(builder, "check_update", fail_check)
    destination = tmp_path / "dist" / "Emulators"
    with pytest.raises(RuntimeError, match="simulated network failure"):
        builder.prepare(destination)
    assert not destination.exists()
