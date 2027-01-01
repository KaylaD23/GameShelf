"""Download official emulator releases into a clean GameShelf build output.

This script intentionally never reads or copies a developer's local Emulators
folder. Only the official release sources already configured in
emulator_updates.py are eligible. Unsupported emulator profiles are reported.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from core import EMULATORS
from emulator_updates import TARGET_BY_KEY, check_update, install_update

# Explicit allow-list: every entry must have an official release resolver and
# a known executable contract in emulator_updates.py.
BUILD_TARGETS = (
    "duckstation", "pcsx2", "ppsspp", "dolphin", "cemu",
    "azahar", "flycast", "vita3k", "lichii",
)


def _installation_root(executable: Path) -> Path:
    for parent in executable.parents:
        if (parent / "gameshelf-install.json").is_file():
            return parent
    raise RuntimeError(f"Updater did not produce its install manifest for {executable}")


def prepare(destination: Path) -> dict:
    destination = destination.expanduser().resolve()
    if destination.exists():
        raise FileExistsError(
            f"Build emulator destination already exists: {destination}. "
            "Remove the previous generated build output before retrying."
        )
    profiles = {item.key: item for item in EMULATORS}
    unsupported = [item.key for item in EMULATORS if item.key not in BUILD_TARGETS]
    missing_profiles = [key for key in BUILD_TARGETS if key not in profiles or key not in TARGET_BY_KEY]
    if missing_profiles:
        raise RuntimeError("Build target configuration is inconsistent: " + ", ".join(missing_profiles))

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".gameshelf-build-emulators-",
                                     dir=destination.parent) as temporary:
        work = Path(temporary) / "updater"
        staging = Path(temporary) / "Emulators"
        staging.mkdir()
        manifest = {"schema": 1, "source": "official-project-releases",
                    "emulators": [], "unsupported_profiles": unsupported}
        for key in BUILD_TARGETS:
            profile = profiles[key]
            print(f"[{key}] Checking official release...", flush=True)
            release = check_update(key, "stable")
            executable, version = install_update(key, release, work)
            install_root = _installation_root(Path(executable))
            target = staging / profile.folder
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(install_root, target)
            install_metadata = json.loads(
                (install_root / "gameshelf-install.json").read_text(encoding="utf-8")
            )
            manifest["emulators"].append({
                "key": key,
                "name": profile.name,
                "version": version,
                "folder": profile.folder.replace("\\", "/"),
                "executable": str(Path(executable).relative_to(install_root)).replace("\\", "/"),
                "source": release.get("release_page") or release.get("official_page") or "",
                "sha256": install_metadata.get("sha256", ""),
            })
            print(f"[{key}] Staged {version}", flush=True)

        (staging / "GAMESHELF_EMULATORS.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        # Publish the completed directory only after every download and
        # extraction succeeds. A failed build leaves no partial Emulators tree.
        staging.replace(destination)

    print(f"Prepared {len(BUILD_TARGETS)} official emulator distributions.")
    if unsupported:
        print("Not automatically bundled (no verified official updater configured): "
              + ", ".join(unsupported))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True,
                        help="New Emulators directory inside the generated build output.")
    args = parser.parse_args()
    try:
        prepare(args.destination)
    except Exception as exc:
        print(f"EMULATOR BUILD PREPARATION FAILED: {type(exc).__name__}: {exc}",
              file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
