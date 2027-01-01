# GameShelf

GameShelf is a Windows desktop emulator frontend with a controller-friendly fullscreen mode.

## Build from source

1. Install Python 3.10 or newer.
2. Run `BUILD_PORTABLE_EXE.bat`.
3. The build creates `dist/GameShelf/GameShelf.exe` and downloads supported emulator distributions from their official project release endpoints into `dist/GameShelf/Emulators`.

Emulator binaries are deliberately **not committed to this source repository**. The build downloads the nine currently configured official distributions: DuckStation, PCSX2, PPSSPP, Dolphin, Cemu, Azahar, Flycast, Vita3K and Lichii. Downloads use publisher-provided SHA-256 metadata when available, archive integrity checks, and expected executable checks.

The other emulator profiles remain configurable through Emulator Setup or by importing an existing installation. They are not silently replaced with unofficial mirrors. Their build-time download sources still need a verified official release contract.

The generated build output is separate from source. Do not commit the generated `dist/` or `build/` directories.

See [CHANGELOG.md](CHANGELOG.md) for release history.
