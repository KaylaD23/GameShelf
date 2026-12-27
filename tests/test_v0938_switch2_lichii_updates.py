"""v0.9.40 Switch 2, Lichii bundle, and official emulator updater regressions."""
from __future__ import annotations

import ast
import io
import json
from pathlib import Path
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

from core import PLATFORMS, CONSOLE_GROUPS, EMULATORS, BY_KEY, scan_games, launch_args, detect_bundled_executables
from emulator_updates import (
    TARGETS, TARGET_BY_KEY, UpdateError, _asset_matches, check_update,
    install_update, record_active_path, restore_previous_path, current_version_label,
)
from update_existing_gameshelf import validate_emulator_bundle, install_new_emulators


class FakeResponse:
    def __init__(self, payload):
        self.stream = io.BytesIO(payload)
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, size=-1):
        return self.stream.read(size)


def test_switch_2_is_a_separate_nintendo_library_platform():
    assert list(PLATFORMS) == [key for _, group in CONSOLE_GROUPS for key in group]
    assert PLATFORMS["switch"] == "Nintendo Switch"
    assert PLATFORMS["switch2"] == "Nintendo Switch 2"
    assert CONSOLE_GROUPS[1][0] == "NINTENDO"
    assert CONSOLE_GROUPS[1][1][-2:] == ("switch", "switch2")
    assert {emu.key for emu in EMULATORS if "switch" in emu.platforms} == {"ryujinx", "citron", "lichii"}
    assert {emu.key for emu in EMULATORS if "switch2" in emu.platforms} == {"lichii"}


def test_switch2_scanner_accepts_its_game_image_formats_only(tmp_path):
    for name in ("Mario.nsp", "Zelda.xci", "Update.nca", "Readme.txt", "Homebrew.nro"):
        (tmp_path / name).write_bytes(b"data")
    found = scan_games(tmp_path, "switch2")
    assert {Path(row[2]).suffix.lower() for row in found} == {".nsp", ".xci", ".nca"}
    assert all(row[1] == "switch2" for row in found)
    assert len(found) == 3


def test_lichii_launch_arguments_use_documented_game_and_fullscreen_flags(tmp_path):
    game = tmp_path / "Switch 2 Game.nsp"
    game.write_bytes(b"game")
    assert launch_args("lichii", game, True) == ["-f", "-g", str(game)]
    assert launch_args("lichii", game, False) == ["-g", str(game)]
    assert BY_KEY["lichii"].executable == "lichii.exe"
    assert BY_KEY["lichii"].folder == "Lichii"


def test_complete_lichii_distribution_is_bundled_and_detected():
    assert (ROOT / "Emulators" / "Lichii" / "lichii.exe").is_file()
    assert (ROOT / "Emulators" / "Lichii" / "eden-cli.exe").is_file()
    assert (ROOT / "Emulators" / "Lichii" / "Qt6Core.dll").is_file()
    assert (ROOT / "Emulators" / "Lichii" / "platforms" / "qwindows.dll").is_file()
    assert (ROOT / "Emulators" / "Lichii" / "licenses" / "flyhigh" / "LICENSE").is_file()
    detected = detect_bundled_executables(ROOT)
    assert detected["lichii"] == "Emulators/Lichii/lichii.exe"


def test_extra_bundle_manifest_and_non_overwriting_install_include_lichii(tmp_path):
    manifest = validate_emulator_bundle(ROOT)
    assert "Lichii" in manifest["folders"]
    assert "Lichii/lichii.exe" in manifest["executables"]
    assert any(item["path"] == "Lichii/Qt6Core.dll" for item in manifest["files"])
    target = tmp_path / "existing"
    target.mkdir()
    db = target / "data" / "library.sqlite3"
    db.parent.mkdir()
    db.write_bytes(b"KEEP GAME DATA")
    added, preserved = install_new_emulators(target, ROOT)
    assert "Lichii" in added
    assert db.read_bytes() == b"KEEP GAME DATA"
    installed = target / "Emulators" / "Lichii"
    assert (installed / "lichii.exe").is_file()
    sentinel = installed / "my-user-setting.ini"
    sentinel.write_text("keep me", encoding="utf-8")
    added2, preserved2 = install_new_emulators(target, ROOT)
    assert added2 == []
    assert "Lichii" in preserved2
    assert sentinel.read_text(encoding="utf-8") == "keep me"


def test_release_asset_selection_is_windows_x64_only():
    assert _asset_matches("duckstation", "duckstation-windows-x64-release.zip")
    assert not _asset_matches("duckstation", "duckstation-windows-arm64-release.zip")
    assert _asset_matches("pcsx2", "pcsx2-v2.9.37-windows-x64-Qt.7z")
    assert not _asset_matches("pcsx2", "pcsx2-v2.9.37-windows-x64-Qt-symbols.7z")
    assert _asset_matches("lichii", "lichii-windows-x86_64.zip")
    assert not _asset_matches("lichii", "lichii-windows-macos-arm64.zip")


def test_official_github_release_lookup_separates_stable_and_preview():
    payload = [
        {
            "tag_name": "build-800",
            "name": "Lichii stable",
            "draft": False,
            "prerelease": False,
            "published_at": "2026-12-20T00:00:00Z",
            "html_url": "https://github.com/zortos293/Lichii/releases/tag/build-800",
            "assets": [{
                "name": "lichii-windows-x86_64.zip",
                "browser_download_url": "https://github.com/zortos293/Lichii/releases/download/build-800/lichii-windows-x86_64.zip",
                "size": 100,
                "digest": "sha256:" + "a" * 64,
            }],
        },
        {
            "tag_name": "nightly-801",
            "name": "Lichii nightly",
            "draft": False,
            "prerelease": True,
            "assets": [{
                "name": "lichii-windows-x86_64.zip",
                "browser_download_url": "https://github.com/zortos293/Lichii/releases/download/nightly-801/lichii-windows-x86_64.zip",
                "size": 100,
            }],
        },
    ]
    def opener(request, timeout):
        assert request.full_url == "https://api.github.com/repos/zortos293/Lichii/releases?per_page=30"
        return FakeResponse(json.dumps(payload).encode())
    stable = check_update("lichii", "stable", opener=opener)
    preview = check_update("lichii", "preview", opener=opener)
    assert stable["version"] == "build-800"
    assert stable["sha256"] == "a" * 64
    assert preview["version"] == "nightly-801"
    assert preview["channel"] == "preview"


def test_update_installs_into_new_versioned_folder_and_can_restore_previous(tmp_path):
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("pcsx2-v-test/pcsx2-qt.exe", b"new emulator")
        archive.writestr("pcsx2-v-test/resources/Qt6Core.dll", b"qt runtime")
    archive_bytes = package.getvalue()
    release = {
        "key": "pcsx2",
        "name": "PCSX2",
        "version": "v-test",
        "asset_name": "pcsx2-test-windows-x64-Qt.zip",
        "url": "https://github.com/PCSX2/pcsx2/releases/download/v-test/pcsx2-test-windows-x64-Qt.zip",
        "size": len(archive_bytes),
        "sha256": __import__("hashlib").sha256(archive_bytes).hexdigest(),
    }
    def opener(request, timeout):
        return FakeResponse(archive_bytes)
    installed_path, version = install_update("pcsx2", release, tmp_path, opener=opener)
    installed = Path(installed_path)
    assert installed.is_file() and installed.name == "pcsx2-qt.exe"
    assert installed.read_bytes() == b"new emulator"
    assert version == "v-test"
    assert "Managed" in installed.parts
    assert any(parent.joinpath("gameshelf-install.json").is_file() for parent in installed.parents)

    old = tmp_path / "old-pcsx2.exe"
    old.write_bytes(b"old executable")
    class SettingsStub:
        def __init__(self):
            self.values = {"emulators": {"pcsx2": str(old)}, "emulator_update_history": {}, "emulator_versions": {}}
            self.saved = False
        def save(self):
            self.saved = True
    settings = SettingsStub()
    record_active_path(settings, "pcsx2", str(installed), version, str(old))
    assert settings.values["emulators"]["pcsx2"] == str(installed)
    assert current_version_label(settings, "pcsx2") == "v-test"
    assert restore_previous_path(settings, "pcsx2", tmp_path) == str(old)
    assert settings.values["emulators"]["pcsx2"] == str(old)
    assert installed.is_file() and old.is_file()
    assert settings.saved


def test_bad_update_archive_and_wrong_publisher_digest_do_not_install(tmp_path):
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("../outside.exe", b"no")
    payload = bad.getvalue()
    release = {
        "key": "pcsx2", "version": "bad", "asset_name": "bad.zip",
        "url": "https://github.com/PCSX2/pcsx2/releases/download/bad/bad.zip",
        "size": len(payload),
    }
    with pytest.raises(UpdateError, match="Unsafe path"):
        install_update("pcsx2", release, tmp_path, opener=lambda request, timeout: FakeResponse(payload))
    assert not (tmp_path / "outside.exe").exists()
    assert not list((tmp_path / "Emulators" / "Managed" / "pcsx2").glob("bad-*"))


def test_update_ui_is_in_emulator_manager_and_preserves_old_installations():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    ast.parse(source)
    assert "self.tabs.addTab(page,'Profiles')" in source
    assert "self.tabs.addTab(page,'Emulator Setup')" in source
    assert "Check for Updates" in source
    assert "Install Selected Build" in source
    assert "Update All (Review)" in source
    assert "Restore Previous" in source
    assert "Official Download Page" in source
    assert "saved_resolved.is_relative_to(managed_root)" in source
    assert "def reject(self):" in source and "Update in progress" in source
    updater = (ROOT.parent / "update_existing_gameshelf.py").read_text(encoding="utf-8")
    assert 'RELEASE = "0.9.40"' in updater
    assert '"emulator_updates.py"' in updater
    assert '"CHANGELOG.md"' in updater
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    assert 'v0.9.37' in changelog and 'v0.9.38' in changelog


def test_incomplete_existing_lichii_folder_is_not_silently_accepted(tmp_path):
    target = tmp_path / "partial"
    partial = target / "Emulators" / "Lichii"
    partial.mkdir(parents=True)
    (partial / "lichii.exe").write_bytes(b"partial only")
    with pytest.raises(RuntimeError, match="Lichii emulator folder is incomplete"):
        install_new_emulators(target, ROOT)
    assert (partial / "lichii.exe").read_bytes() == b"partial only"
    assert not (partial / "Qt6Core.dll").exists()
    assert not (target / "Emulators" / "Flycast").exists()
