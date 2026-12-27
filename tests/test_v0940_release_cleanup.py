"""v0.9.40 source audit, documentation consolidation and package cleanup."""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

from version_info import APP_VERSION, version_file_matches
from update_existing_gameshelf import APP_FILES, LEGACY_BATCH_FILES, install, verify_installation
import emulator_updates


def test_single_current_readme_and_chronological_release_history():
    assert APP_VERSION == "0.9.40"
    assert (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip() == APP_VERSION
    assert version_file_matches()
    readme = (ROOT.parent / "README.md").read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "GameShelf v0.9.40" in readme
    assert "v0.1 through v0.9.40" in changelog
    versions = [
        tuple(int(part) for part in match.split("."))
        for match in re.findall(r"^## v(\d+\.\d+(?:\.\d+)?)", changelog, re.M)
    ]
    assert versions == sorted(versions, reverse=True)
    assert len(versions) == len(set(versions))
    assert versions[0] == (0, 9, 40)
    assert versions[-1] == (0, 1)
    assert not list(ROOT.glob("README_V*.txt"))
    assert not list(ROOT.glob("RELEASE_NOTES*.txt"))
    assert "README_V" not in readme


def test_update_removes_only_retired_release_files_and_preserves_user_data(tmp_path):
    target = tmp_path / "existing"
    target.mkdir()
    for name in ("main.py", "core.py", "library_view.py"):
        (target / name).write_text("old", encoding="utf-8")
    stale_files = [
        "README_V0939.txt", "README_V099.txt", "RELEASE_NOTES.txt",
        "BUNDLE_EMULATORS_AND_RUN.bat", "BUNDLE_NEW_THREE_ONLY.bat",
        "COPY_OLD_EMULATORS_AND_LIBRARY.bat", "INSTALL_NEW_EMULATORS4.bat",
        "MIGRATE_FROM_PREVIOUS.py",
    ]
    for name in stale_files:
        if name.startswith("README_") or name.startswith("RELEASE_"):
            contents = "GameShelf v0.9.39 historical release notes\nOld release content"
        elif name == "BUNDLE_EMULATORS_AND_RUN.bat":
            contents = "@echo off\nBUNDLE_EMULATORS.py"
        elif name == "BUNDLE_NEW_THREE_ONLY.bat":
            contents = "@echo off\n--only-new"
        elif name == "COPY_OLD_EMULATORS_AND_LIBRARY.bat":
            contents = "@echo off\nMIGRATE_FROM_PREVIOUS.py"
        elif name == "MIGRATE_FROM_PREVIOUS.py":
            contents = '"""Copy earlier GameShelf emulators and library into v0.6."""\n'
        else:
            contents = "@echo off\nBUNDLE_EMULATORS4.py"
        (target / name).write_text(contents, encoding="utf-8")
    (target / "custom.bat").write_text("user script", encoding="utf-8")
    (target / "README.txt").write_text("user note", encoding="utf-8")
    (target / "README_V_PERSONAL.txt").write_text("My personal notes, not a GameShelf release file", encoding="utf-8")
    preserve = {
        "data/library.sqlite3": b"game database",
        "data/covers/user.png": b"cover bytes",
        "Emulators/PCSX2/pcsx2.exe": b"user emulator",
        ".venv/user-marker": b"python environment",
    }
    for name, payload in preserve.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)

    removed = install(target, ROOT)
    assert set(removed) == set(stale_files)
    assert not any((target / name).exists() for name in stale_files)
    assert (target / "custom.bat").read_text(encoding="utf-8") == "user script"
    assert (target / "README.txt").read_text(encoding="utf-8") == "user note"
    assert (target / "README_V_PERSONAL.txt").read_text(encoding="utf-8").startswith("My personal notes")
    for name, payload in preserve.items():
        assert (target / name).read_bytes() == payload
    assert (target / "IMPORT_EMULATORS.bat").is_file()
    assert (target / "VERIFY_BUNDLED_EMULATORS.bat").is_file()
    assert "CHANGELOG.md" in APP_FILES
    assert "BUNDLED_MANIFEST.json" in APP_FILES
    assert "sys.version_info >= (3,10)" in (ROOT / "INSTALL_AND_RUN.bat").read_text(encoding="utf-8")
    assert "sys.version_info >= (3,10)" in (ROOT.parent / "UPDATE_EXISTING_GAMESHELF.bat").read_text(encoding="utf-8")
    assert not any(name.startswith("README_V") for name in APP_FILES)
    assert not any(name in APP_FILES for name in LEGACY_BATCH_FILES)
    assert verify_installation(target, ROOT) == []


@pytest.mark.parametrize(
    "member_name",
    ["../outside.exe", "folder/../../outside.exe", "C:/Windows/system32/evil.dll", "folder/CON.txt"],
)
def test_emulator_update_zip_rejects_unsafe_or_reserved_paths(tmp_path, member_name):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(member_name, b"not safe")
    destination = tmp_path / "stage"
    with pytest.raises(emulator_updates.UpdateError):
        emulator_updates._extract_archive(archive, destination)
    assert not (tmp_path / "outside.exe").exists()


def test_emulator_update_zip_rejects_case_collisions_and_symlinks(tmp_path):
    archive = tmp_path / "collision.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("Emulator.exe", b"one")
        bundle.writestr("emulator.exe", b"two")
    with pytest.raises(emulator_updates.UpdateError, match="Duplicate or case-colliding"):
        emulator_updates._extract_archive(archive, tmp_path / "collision-stage")

    symlink_archive = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("link.exe")
    info.create_system = 3
    info.external_attr = (0o120777 << 16)
    with zipfile.ZipFile(symlink_archive, "w") as bundle:
        bundle.writestr(info, "target.exe")
    with pytest.raises(emulator_updates.UpdateError, match="Symbolic links"):
        emulator_updates._extract_archive(symlink_archive, tmp_path / "symlink-stage")
