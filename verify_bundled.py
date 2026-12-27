"""Verify emulator files available in a full or source-only GameShelf package.

Use --deep for SHA-256/CRC32 validation of every present bundled file.
This tool does not execute any bundled Windows programs.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zlib
from core import BASE, EMULATORS, detect_bundled_executables, executable_path


def run(deep: bool=False) -> bool:
    errors = []
    base = BASE / 'Emulators'
    manifest_path = BASE / 'BUNDLED_MANIFEST.json'
    legacy_checked = 0
    legacy_size = 0
    legacy_folders = set()
    legacy_skipped = False

    if manifest_path.is_file():
        data = json.loads(manifest_path.read_text(encoding='utf-8'))
        files = data.get('files', [])
        legacy_folders = {Path(info['path']).parts[0] for info in files if Path(info['path']).parts}
        present_legacy = {folder for folder in legacy_folders if (base / folder).exists()}
        # The source-only update package intentionally omits the 3.4 GB original
        # emulator payload. If none of its folders are present, verify the extra
        # bundled emulators below instead of reporting tens of thousands missing.
        if not present_legacy:
            legacy_skipped = True
        else:
            for info in files:
                path = base / info['path']
                if not path.is_file():
                    errors.append(f'Missing original bundle file: {info["path"]}')
                    continue
                size = path.stat().st_size
                legacy_size += size
                if size != info['size']:
                    errors.append(f'Wrong original bundle size: {info["path"]} ({size} != {info["size"]})')
                    continue
                if deep:
                    crc = 0
                    with path.open('rb') as source:
                        for chunk in iter(lambda: source.read(1 << 20), b''):
                            crc = zlib.crc32(chunk, crc)
                    if (crc & 0xffffffff) != info['crc32']:
                        errors.append(f'Bad original bundle CRC: {info["path"]}')
                legacy_checked += 1
    else:
        legacy_skipped = True

    extra_manifest_path = BASE / 'BUNDLE_EXTRA_MANIFEST.json'
    extra_checked = 0
    extra_size = 0
    extra_folders = set()
    if extra_manifest_path.is_file():
        extra = json.loads(extra_manifest_path.read_text(encoding='utf-8'))
        extra_folders = set(extra.get('folders', []))
        for info in extra.get('files', []):
            path = base / info['path']
            if not path.is_file():
                errors.append(f'Missing additional emulator file: {info["path"]}')
                continue
            size = path.stat().st_size
            extra_size += size
            if size != info['size']:
                errors.append(f'Wrong additional emulator size: {info["path"]}')
                continue
            if deep:
                digest = hashlib.sha256()
                with path.open('rb') as source:
                    for chunk in iter(lambda: source.read(1 << 20), b''):
                        digest.update(chunk)
                if digest.hexdigest() != info['sha256']:
                    errors.append(f'Bad additional emulator SHA-256: {info["path"]}')
            extra_checked += 1
        if extra_size != extra.get('total_uncompressed_bytes'):
            errors.append('Additional emulator bundle total size mismatch')
    else:
        errors.append('Missing BUNDLE_EXTRA_MANIFEST.json')

    detected = detect_bundled_executables(BASE)
    expected_folders = set(extra_folders)
    if not legacy_skipped:
        expected_folders.update(legacy_folders)
    expected_emulators = [emu for emu in EMULATORS if emu.folder in expected_folders]
    for emu in expected_emulators:
        value = detected.get(emu.key)
        if not value or not executable_path(value).is_file():
            errors.append(f'Bundled emulator not detected: {emu.name}')

    for err in errors[:40]:
        print('ERROR:', err)
    if len(errors) > 40:
        print('...and', len(errors) - 40, 'more errors.')
    if legacy_skipped:
        print('Original 3.4 GB emulator payload: not present (source-only update package); skipped.')
    else:
        print(f'Original bundle files checked: {legacy_checked}; bytes present: {legacy_size:,}')
    print(f'Additional emulator files checked: {extra_checked}; bytes present: {extra_size:,} / '
          f'{extra.get("total_uncompressed_bytes", 0):,}' if extra_manifest_path.is_file()
          else 'Additional emulator manifest: missing')
    print(f'Bundled emulators detected: {len(expected_emulators) - sum(1 for e in expected_emulators if not detected.get(e.key))} / {len(expected_emulators)}')
    print('Verification mode:', 'full SHA-256/CRC32' if deep else 'files and sizes')
    print('Result:', 'PASS' if not errors else f'FAIL ({len(errors)} errors)')
    return not errors


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deep',action='store_true',help='Read all bundled files and validate their hashes.')
    args=parser.parse_args()
    sys.exit(0 if run(args.deep) else 1)
