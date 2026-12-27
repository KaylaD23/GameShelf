# GameShelf Changelog

All notable changes to GameShelf, the Windows desktop and Big Picture emulator frontend.

**Current release:** v0.9.40  
**Release history consolidated:** v0.1 through v0.9.40

Each entry records what changed in that release. Later releases may supersede earlier behaviour. Automated tests and package verification do not prove that the Windows GUI, physical controllers, or a particular emulator/game combination works on every target PC.

---

## v0.9.40 — Source audit and release-package cleanup

- Consolidated the historical version-specific README and release-note files into this single, chronologically ordered changelog.
- Replaced the scattered installation notes with one current package README.
- Retired one-time bundling and migration batch wrappers are cleaned from existing installations; the legacy `BUNDLE_EMULATORS.py` and `BUNDLE_EMULATORS4.py` source modules remain for regression-test coverage and maintenance, but are not part of the normal install/update workflow. Retained the launch, update, portable-build, manual-import, controller-diagnostic and bundle-verification tools.
- Updated the existing-installation updater to sync the legacy bundle manifest, enforce Python 3.10+, and remove retired versioned release notes and obsolete batch wrappers without touching `data/`, `Emulators/`, `.venv/`, game files, covers, saves, settings or API credentials.
- Hardened emulator-update archive extraction against traversal paths, symbolic links, Windows-reserved filenames and duplicate/case-colliding entries.
- Corrected stale release identifiers in HTTP user-agent strings and emulator helper messages.
- Verified the source with Python compilation, 433 passing automated tests, 1 skipped test and 5 subtests; deep bundle verification checked all 1,801 files across the five included emulator folders.
- Windows GUI rendering, physical controller behaviour, live release downloads and real gameplay still require testing on the target Windows PC.

---

## v0.9.39 — GitHub rate-limit resilient emulator updates

- Fixed repeated HTTP 403 rate-limit failures in Emulator Manager > Emulator Setup.
- Added a persistent one-hour cache for official emulator release metadata; repeated checks reuse cached results instead of spending another GitHub API request per emulator.
- Detects GitHub 403/429 rate limits, honours `Retry-After` and `X-RateLimit-Reset`, persists the API cooldown and stops making further API requests during that window.
- Falls back to official GitHub release webpages and their expanded-assets pages when the REST API is rate-limited or unavailable.
- If both sources are unavailable, shows recent saved release metadata as explicitly stale/display-only and blocks installation from stale data.
- Adds clear cache/webpage/stale status labels and tooltips. Optional `GITHUB_TOKEN` environment support is available without storing credentials.
- Preserves existing emulator installs, game data, artwork, saves, API keys and settings.

---

## v0.9.38 — Nintendo Switch 2, Lichii and updater integration

- Added a separate Nintendo Switch 2 platform tab and import filter; Switch 1 and Switch 2 library records remain separate.
- Added Lichii as a Switch 1 option alongside Ryujinx and Citron, and as the Switch 2 emulator.
- Bundled the complete supplied Lichii Windows x64 distribution, including Qt runtime/plugins and licence notices.
- Added Lichii official stable/preview release checks and versioned installs to the Emulator Manager updater.
- Carried forward the v0.9.37 Emulator Manager > Emulator Setup workflow for DuckStation, PCSX2, PPSSPP, Dolphin, Cemu, Azahar, Flycast and Vita3K.
- Existing emulator installs are retained; selected-build installs are staged and verified before GameShelf switches paths. Restore Previous switches back without deleting either version.
- Preserved the v0.9.36 RetroAchievements browser, filters, sorting, grey rows, library, artwork, credentials and game data.

---

## v0.9.37 — Emulator Setup updater

- Added official stable and optional preview/development release checks in Emulator Manager > Emulator Setup.
- Added selected-build installation, Update All (Review), Restore Previous and official download-page actions.
- Automatic Windows x64 portable-archive updates for DuckStation, PCSX2, PPSSPP, Dolphin, Cemu, Azahar, Flycast and Vita3K; other profiles remain manual.
- Updates install into new versioned folders and switch the active path only after archive validation and expected-executable checks.
- Existing emulator folders are preserved. Portable settings/save folders are not copied automatically; previous installations remain available for rollback.
- Preserved the existing game library, emulator data, saves, artwork and credentials.

---

## v0.9.36 — Achievement filters and neutral-grey rows

- Added **Show** filters for All, Locked only, Unlocked only (including Hardcore), and Hardcore only achievements.
- Added **Sort** options for original order, locked first, unlocked first, and highest points first.
- The selection is saved in GameShelf settings and shared between Desktop and Big Picture.
- Removed purple/grey alternating backgrounds in the achievements game list and details table. Every unselected row is the same neutral grey; selected rows are a lighter grey.
- Big Picture: **X** cycles the Show filter; **Y** cycles sorting. Existing controller handoff remains unchanged during gameplay.
- Changing filters reuses already loaded achievement details; no extra RetroAchievements API requests.

---

## v0.9.35 — Native RetroAchievements library tab

- Added a dedicated Achievements page in the Desktop sidebar and a Big Picture Achievements view.
- Filter achievements by console (using RetroAchievements' official console IDs), including PS1, PS2, PSP, N64, Dreamcast and other supported systems when present on the account.
- Browse game completion counts, hardcore progress, and individual achievements with descriptions, points, earned dates and badges.
- Added official RetroAchievements API client with paginated user progress (up to 500 records per call) and on-demand per-game details.
- Securely store the separate Web API key in Windows Credential Manager; keep username/platform preferences in settings. No emulator sign-in credentials are reused.
- Background loading, readable API errors, and limited optional badge requests; previous progress is retained if a refresh fails.
- Preserved the existing RetroAchievements configuration audit and emulator integrations.

---

## v0.9.34 — RetroAchievements audit and reliability

- Added Flycast native achievements configuration (`emu.cfg`, `[achievements] Enabled`).
- Added Luna’s Project64 manual RetroAchievements setup entry; no guessed configuration keys.
- Added read-only Check RA status in Emulator Manager.
- Avoids changing a random emulator profile if several matching configuration files exist.
- Verifies enable flags after writing and does not claim to verify account sign-in.
- Preserves existing login data, user settings, covers, games and emulator folders.

---

## v0.9.33 — Registered Xbox One activation

- GameShelf now launches registered WinDurango games using Windows AppX activation instead of starting UWP game executables directly.
- Exact package installation matching and PID-aware controller handoff; no fallback to the failing direct-executable launch.
- Diagnostic identifies Windows activation mode and reports exact package identity.
- No automatic package registration or modification of game files.
- Windows hardware / WinDurango gameplay compatibility not verified.

---

## v0.9.32 — WinDurango EmbeddedXvd preparation and C++ crash diagnostics

- Added confirmation-based relocation of a sibling `EmbeddedXvd` folder into the Xbox One executable's `Mount` directory, without overwriting an existing destination.
- Rechecks bundled and game-specific DLLs after relocation and preserves Windows AppX registration.
- Added explicit `0xE06D7363` (unhandled C++ exception) reporting and guidance that `KERNELBASE.dll` is not enough to identify the root cause.
- No claim of verified Xbox One gameplay; test Windows dumps or registered-app activation if crashes continue.

---

## v0.9.31 — WinDurango startup diagnostics

- Diagnose Windows 0xC0000142 DLL initialisation failures instead of treating a created process as working gameplay.
- Recognise game-specific EmbeddedXvd DLLs during preparation (no overwrite; consent required).
- Display package registration and Windows Application Event Log checks.
- Report failed WinDurango exits and preserve existing GameShelf functionality.

---

## v0.9.30 — Guided WinDurango game preparation

- Added explicit Prepare WinDurango Game action in game editing, details and launch error workflow.
- Copies only missing, user-approved runtime DLLs from GameShelf into selected Xbox One game folders, with SHA-256 verification and rollback on errors.
- Never overwrites existing game files or automatically changes Windows app registration.
- Detects nearby AppxManifest.xml and offers a copyable registration command; explains other prerequisites.
- Allows adding an Xbox One game before DLL deployment so preparation is reachable.

---

## v0.9.29 — Xbox 360 and Dreamcast multi-disc support

- Extended numbered-disc auto-grouping, management and per-game disc selection to Xbox 360/Xenia and Sega Dreamcast/Flycast.
- Added console-appropriate formats and management UI in Desktop and Big Picture.
- Preserved original disc images, artwork, favourites and accumulated playtime.
- In running sessions, provide safe native-disc-change guidance instead of pretending to perform an unsupported live swap.

---

## v0.9.28 — Xbox One and WinDurango integration

- Added Xbox One console entry next to Original Xbox and Xbox 360.
- Added WinDurango compatibility-layer profile and bundled supplied runtime.
- Added safe auto-detection for game manifests/prepared Xbox One game folders.
- Prepared executable launch support with strict validation, no fake ISO boot.
- Updated emulator manager, import dialog and installer with explicit setup guidance.
- Other emulator profiles, artwork, settings, saves and library preserved.

---

## v0.9.27 — Dreamcast and Nintendo 64 support (26 October 2026)

- Added a separate **SEGA** family with a **Sega Dreamcast** console.
- Added **Nintendo 64** to the Nintendo family.
- Added **Flycast**, **Project64**, and **Luna's Project64** to Emulator Manager.
- Bundled the provided emulator distributions, with safe non-overwriting installation.
- Added game scanning and launch profiles for Dreamcast/N64.
- Added Libretro cover-art lookup for both consoles.

---

## v0.9.26 — Smoother library scrolling

### Fixed
- Reduced oversized scroll-wheel jumps in Desktop and Big Picture game grids.
- Limited excess scrolling queued by rapid mouse-wheel movements.
- Smoothed mouse-wheel navigation in the sidebar and game-details panel while preserving native touchpad scrolling.

---

## v0.9.25 — Gradient GameShelf wordmark

- Replaced the flat GameShelf labels in Desktop and Big Picture with the white-to-blue-to-purple branding.
- Added transparent wordmark artwork, a reusable Qt widget and installer/portable-build support.
- Preserved the approved icon, themes and other application features.

---

## v0.9.24 — Transparent GameShelf emblem (25 October 2026)

- Replaced the application icon with the approved new neon console-and-controller emblem.
- Converted it to a transparent 512 × 512 PNG and multiresolution Windows ICO.
- Removed the unwanted opaque square background surrounding the prior icon.
- Preserved taskbar, title-bar and Alt+Tab integration and icon embedding for portable executable builds.
- Retained all existing themes, game library and emulator functionality.

---

## v0.9.23 — GameShelf branding and persistent themes (25 October 2026)

- New GameShelf controller-and-console emblem as title-bar, application and taskbar icon.
- Multi-resolution Windows ICO and compiled-executable icon embedding.
- Theme presets: GameShelf Dark, Graphite, Midnight Blue, Neon Violet and OLED Black.
- Desktop and Big Picture theme selectors; persist selection across launches.
- Verified updater installs icon assets and settings modules without touching games and emulator data.

---

## v0.9.22 — Redump-assisted fallback and missing-cover bulk reliability (25 October 2026)

- Fixed Download Missing Game Covers stopping after the first Redump HTTP 404 error.
- Redump-assisted now falls back to Libretro Thumbnails, PlayStation covers and the other free artwork sources when disc-metadata lookup fails.
- Added per-download-session Redump failure detection, avoiding repeated requests to a metadata endpoint already known to be unavailable.
- Individual missing-cover failures no longer abort the entire batch.
- Progress displays the **actual number processed**; a cancelled or incomplete batch no longer jumps to 100%.
- Completion shows processed, downloaded, skipped and failed counts, plus an indication when fallback sources were used.
- Added validation of fallback artwork URLs and new regression tests for a 204-game queue.
- Existing artwork, game data, emulators and credentials are preserved during updates.

---

## v0.9.21 — Libretro Thumbnails cover source

- Added official Libretro box-art catalogue as a selectable cover provider, no API key required.
- Supports console-aware title and region matching; PS1, PS2, PS3, PS4, PSP, Vita, GameCube, Wii, Wii U, 3DS, Xbox and Xbox 360 directories where available.
- Integrated with individual cover previews, batch missing-cover downloads, and All Free Sources.
- Public catalogue listings cached per console to avoid repeated large requests; refuses unsafe image URLs and mismatched sequels.
- Kept the existing GameShelf library, emulator files, saved keys, and current covers unchanged.

---

## v0.9.20 — RetroAchievements auto-configuration

- Added one-click native RetroAchievements enablement for DuckStation, PCSX2, PPSSPP and Dolphin.
- Added per-emulator Enable RA buttons in Emulator Manager.
- Added optional future-launch auto-configure setting.
- Existing native configuration is edited safely; unrelated settings and account credentials are preserved.
- Emulator-native login is still required. Unsupported emulators are not modified.

---

## v0.9.19 — Giant Bomb Tracker source removed (23 October 2026)

- Removed the nonworking Giant Bomb Tracker cover source after real HTTP 403 failures.
- Removed its HTML scraping, page cache, and search routing from the active cover downloader.
- Preserved SteamGridDB, PS Covers 2D/3D, Redump-assisted, GOG, Steam Store and Wikipedia.
- Historical Giant Bomb API keys remain stored but are not read during cover searches.
- Fixed source selection messaging, updated version and release installer.

---

## v0.9.18 — Giant Bomb public tracker adapter (23 October 2026)

- Replaced unavailable Giant Bomb API cover search with public Game Tracker page artwork lookup.
- Giant Bomb Tracker needs no API key and is intentionally limited to publicly rendered game cards.
- Added strict origin validation and bounded, cached HTML parsing; other artwork providers remain available.

---

## v0.9.17 — Giant Bomb replaces MobyGames

- Replaced MobyGames with a Giant Bomb API provider in the manual cover browser and bulk cover downloader.
- Added dedicated Giant Bomb key storage and an API test with clear provider-failure reporting.
- The official Giant Bomb games API is currently unavailable. Searches cannot succeed until Giant Bomb restores a compatible API.
- Preserved existing artwork, SteamGridDB, PS Covers, GOG, Steam Store, Wikipedia and Redump-assisted matching.

---

## v0.9.16 — PlayStation cover repositories (23 October 2026)

- Integrated xlenore's PS1 and PS2 cover repositories, the sources used by PSCoverDL.
- Added standard (2D) and 3D cover styles without additional API keys.
- Disc serials come from filenames or exact title database matches; no guessed game identifiers.
- Both Find Online Cover and Download Missing Covers can use the sources.
- Bulk downloads avoid picking an arbitrary region when multiple disc serials match.
- No bundled artwork or third-party application code.

---

## v0.9.15 — More cover sources and Redump-assisted matching (23 October 2026)

- Added GOG, Steam Store and MobyGames as artwork providers alongside SteamGridDB and Wikipedia.
- Added automatic search of the free artwork sources.
- Added Redump-assisted lookup: use redump.info disc metadata to identify the title, then retrieve images from an actual cover-image provider. Redump is not itself a cover-art host.
- MobyGames API keys can be stored separately using the OS credential vault.
- Kept missing-cover bulk downloads conservative and preserved existing artwork.

---

## v0.9.14 — Accurate Roman numerals in imported game titles (23 October 2026)

- Fixed filename title-casing that incorrectly converted Roman numerals such as `II` to `Ii`.
- Corrected already-imported auto-generated titles without replacing custom titles.
- Added database migration and scanner regression coverage.

---

## v0.9.13 — Multi-disc support (23 October 2026)

- Group numbered PS1 and PS2 disc images into one GameShelf entry.
- Automatic safe matching during imports and one-click merge for existing libraries.
- Manual disc manager, persistent per-game disc list, and dedicated Switch Disc buttons.
- DuckStation M3U playlist generation and optional F8 next-disc hotkey handoff.
- PCSX2 native Change Disc workflow helper; no fake in-game restart.
- Preserves original images and aggregates merged playtime, favourites and covers.

---

## v0.9.12 — Automatic emulator/controller handoff

### Added
- Monitor GameShelf-launched emulator processes and detected child processes using `psutil`.
- Display a controller-paused status in the Big Picture footer while a launched emulator session is active.

### Changed
- Suspend **Big Picture's interpretation of controller input** while an emulator is running; the controller itself remains usable by the emulator.
- Automatically resume Big Picture controller navigation after all tracked emulator sessions end.
- Require buttons and sticks to return to neutral before accepting menu actions again, preventing an accidentally repeated launch when returning from a game.
- Preserve Desktop as the default startup mode and retain all game, artwork, emulator and user settings.

**Limitation:** If an emulator detaches outside the original launcher process tree, automatic tracking may not follow it.

---

## v0.9.11 — XInput, DirectInput-compatible devices and Big Picture status

### Fixed
- Big Picture no longer shows the Desktop status bar while in fullscreen mode; it reappears when Desktop mode returns.
- An idle controller on one input backend no longer prevents actions from another active controller from being read.
- Improved controller hot-plug, disconnect and reconnect handling.

### Changed
- Expanded controller polling to cover SDL2 mapped gamepads, SDL raw/DirectInput-compatible joysticks, native XInput slots 0–3, and Windows WinMM legacy joystick input.
- Kept directional hold-to-repeat and one-action-per-button-press behaviour.
- Added `TEST_CONTROLLERS.bat` to help identify which Windows input backend recognises a controller.

**Note:** Compatibility through SDL/WinMM does not mean GameShelf implements every device-specific DirectInput feature.

---

## v0.9.10 — Edge-to-edge cover regression repair

### Fixed
- Removed dark letterbox and pillarbox strips from the library grid and game-details posters.
- Stopped cover edges and logos being trimmed by source cropping.

### Changed
- Scale the **entire image** into its fixed-size poster rectangle. Covers with different proportions can be slightly stretched, by design, to show every edge without blank borders.
- Retained Desktop-first startup and all previously introduced library and emulator features.

---

## v0.9.9 — Desktop-first startup and verified updater

### Changed
- Set **Desktop mode** as the default on new installations.
- Migrate the older automatic Big Picture startup preference to Desktop once; subsequent deliberate startup selections remain saved.
- Keep F11 and the Big Picture sidebar button for switching modes.
- Updated version identifiers displayed by the window, launcher and version file.

### Improved
- Application updater targets a selected existing installation, preserves user data, and verifies copied application files with SHA-256.

**Historical note:** This version retained aspect-preserving cover fitting, which could leave dark strips; v0.9.10 superseded it.

---

## v0.9.8 — Cover preservation and installation verification

### Fixed
- Corrected application and launcher version text that had still shown v0.9.6.
- Replaced artwork clipping with full-image, aspect-preserving display in the grid and details panel.

### Added
- An existing-installation updater with destination validation and SHA-256 checks.

**Historical note:** Full-image fitting could leave unused border space; v0.9.10 later changed rendering to edge-to-edge scaling.

---

## v0.9.7 — Hybrid artwork scaling

### Changed
- Displayed near-matching cover proportions in full without cropping.
- Retained centred cropping for strongly mismatched aspect ratios.

**Historical note:** This interim approach did not satisfy the no-cropping/no-borders requirement and was superseded by v0.9.8 and v0.9.10.

---

## v0.9.6 — Remember SteamGridDB API keys

### Added
- **Save Key** and **Forget Key** controls in the online cover workflow.
- Persistent API-key retrieval for single-cover searches and missing-cover batch downloads.
- Automatic selection of SteamGridDB when a saved key is available.

### Security
- Store the key in **Windows Credential Manager** instead of plaintext `settings.json`.
- Support a working Python keyring backend on other operating systems, where available.
- Keep the key masked and out of logs, filenames and error messages.
- Preserve the `STEAMGRIDDB_API_KEY` environment-variable option.

---

## v0.9.5 — Cover layout, window sizing and controller support

### Added
- SDL controller support through `pygame-ce`, alongside a native XInput fallback on Windows.
- Support for mapped Xbox, PlayStation, Switch Pro and compatible USB/Bluetooth pads, plus basic raw joystick input.
- Big Picture controller connection status and controller name.

### Changed
- Open the Desktop window maximised by default and remember normal window bounds when switching modes.
- Repeat held directional input for navigation, without repeating launch/favourite actions.
- Allow hot-plugged controller detection.

### Fixed
- Prevented off-screen desktop window restoration.
- Replaced letterboxed covers with aspect-preserving centre-cropped full-bleed artwork. This crop approach was later superseded.

---

## v0.9.4 — Per-game PS3/RPCS3 launch settings

### Added
- **PS3 Game Settings** in Desktop and Big Picture.
- Custom RPCS3 launch arguments for individual PlayStation 3 library entries.
- Launch-command preview and a **Clear Arguments** action.
- Persistent `ps3_args` field in `data/library.sqlite3`, with migration for existing databases.

### Changed
- Pass custom arguments to RPCS3 before the selected game path using a direct argument list, without a shell.
- Leave other console configurations and default PS3 launch behaviour unchanged.

---

## v0.9.3 — Big Picture navigation and startup preferences

### Added
- Big Picture console selection in PlayStation, Nintendo and Xbox order.
- A startup-mode preference for choosing Desktop or Big Picture.

### Fixed
- Synchronised Desktop and Big Picture console filters.
- Cleared leftover Desktop searches when switching to All Games or Favourites in fullscreen mode.
- Restored visible game selection after changing collections.
- Prevented grid keyboard shortcuts from disrupting the console dropdown.
- Repaired a non-portable test that relied on a previous temporary directory.

**Historical note:** v0.9.3 initially made Big Picture the default; v0.9.9 reverted that default to Desktop.

---

## v0.9.2 — Large-library performance

### Improved
- Replaced per-game Qt widget creation with a virtualised `QListView` and lightweight card delegate in both display modes.
- Loaded and painted only visible artwork, with thumbnail decoding and a bounded cache.
- Debounced search input to reduce repeated filtering.
- Deferred rebuilding the hidden Big Picture library until it is opened.
- Limited artwork refreshes to changed game rows.

### Fixed
- Slow All Games loading and console-tab switching with large libraries.

---

## v0.9.1 — Console-family organisation

### Changed
- Grouped console filters under **PlayStation**, **Nintendo** and **Xbox** headings.
- Ordered PlayStation 1–5, PSP and Vita together; Nintendo systems together; and Original Xbox immediately before Xbox 360.
- Applied the same ordering to Add Game and Import Folder selectors.

---

## v0.9 — Expanded emulator and console support

### Added
- **shadPS4** for PlayStation 4, **Citron** for Nintendo Switch and **Xenia Canary** for Xbox 360, bringing the documented emulator integrations to **15**.
- Separate PlayStation 4 and PlayStation 5 library filters and import choices.
- Dedicated Xbox 360 filtering.
- Exact PS4 `CUSA` and PS5 `PPSA` title-ID lookup using local metadata and public PlayStation title mappings, with caching.
- Installation of the two-part *Emulators 4* archive with SHA-256 and extraction CRC checks.

### Fixed
- Reclassification of unambiguously identified PS4 entries previously grouped under PS5.
- Handling of certain title-ID-style names and archive filename variations without renaming game files.

---

## v0.8 — Artwork display and automatic game naming

### Added
- Automatic recognition of supported game title IDs on startup and after import.
- **ID → Names** action to retry unresolved entries.
- Cached metadata lookups from sources including PCSX2, DuckStation, RPCS3, Vita3K, Dolphin and Sony `PARAM.SFO` data.
- PSP `PARAM.SFO` reading from supported uncompressed ISO images.

### Fixed
- Removed duplicate/ghosted cover layers and unwanted outlines or shadows.
- Preserved manually selected game titles and original file paths while resolving IDs.

**Limitation:** Unrecognised IDs remain unchanged; online mappings depend on available sources.

---

## v0.7.1 — SteamGridDB connectivity

### Fixed
- Cleaned up pasted API keys, including quoted keys and `Bearer` prefixes.
- Improved HTTP and API error details for authentication, rate limits, malformed requests and server failures.
- Added a direct HTTPS retry for a malformed Windows system-proxy configuration.
- Prevented generic exceptions being incorrectly reported as connection failures.

---

## v0.7 — Online cover downloader

### Added
- **Find Online Cover** in game details, with searching, previews and image selection.
- Bulk downloading of missing covers.
- Wikipedia image lookup without an account and SteamGridDB cover lookup with an optional API key.
- Persistent downloaded covers under `data/covers` for later offline display.

### Improved
- Skipped valid existing artwork and uncertain matches during batch operations.
- Applied HTTPS, image-host checks, size limits and atomic file replacement for downloads.

---

## v0.6.1 — Restore one-click Kyty game launch

### Fixed
- Restored direct launching of a selected Kyty game using `kyty_emulator.exe --game <folder>`.
- Stopped the Kyty launcher window opening instead of the selected game when **Play** was clicked.
- Automatically migrated older `kyty_launch_mode=native` settings back to direct mode.
- Kept Kyty's native launcher accessible separately through Emulator Manager.

---

## v0.6 — PlayStation 1, PlayStation 2 and PSP support

### Added
- **DuckStation** for PlayStation 1.
- **PCSX2** for PlayStation 2.
- **PPSSPP** for PlayStation Portable.
- Integration workflow for the five-part *Emulators 3* archive.

### Changed
- Expanded supported emulator profiles from nine to **12** while retaining existing games, artwork, favourites, playtime and fullscreen features.

---

## v0.5 — Kyty launch compatibility

### Added
- Native Kyty launcher mode with access to its own game library and settings.
- Optional advanced direct-game launch mode with error reporting.
- `.zar` recognition for PS5 library scans.
- Migration tools to reuse older emulator and library folders.

### Fixed
- Preferred `kyty_launcher.exe` from the same Kyty installation over older or mismatched launchers.
- Avoided treating time spent in the native launcher GUI as game playtime.

**Historical note:** v0.6.1 subsequently made direct Kyty launch the default again.

---

## v0.4 — Complete original emulator installation

### Added
- A multi-archive installation package for the original **nine** emulator integrations.
- Archive-size and SHA-256 validation, plus per-file CRC32 and emulator-executable verification.
- A separate installation location so existing GameShelf installations and data would not be overwritten.

---

## v0.3 — Desktop layout repair

### Fixed
- Game-details artwork and controls overlapping in narrower windows.
- Long titles being cut off in library cards.
- Excessively long game paths cluttering the details panel.
- Unnecessary horizontal scrolling in the platform sidebar.
- Library-grid sizing on narrow screens.

### Improved
- Scrolling details panel, abbreviated displayed paths with hover-to-reveal, and disabling game actions when nothing is selected.

---

## v0.2 — Installer and archive-repair improvements

### Improved
- Rebuilt the emulator installation using the original *Emulators 1* and *Emulators 2* archives without requiring a large redistributed bundle.
- Added safer archive verification and Windows extended-length-path handling.
- Preserved original archives and existing emulator files during repair.

---

## v0.1 — Initial GameShelf frontend

### Added
- Steam-inspired Windows game frontend built with Python and PySide6.
- **Desktop** mode with game covers, search, favourites, console filters and game details.
- **Big Picture** fullscreen mode with basic keyboard and XInput controller navigation.
- Local SQLite game library and playtime tracking.
- Import Folder, Add Game, manual cover artwork, Emulator Manager and platform-aware scanning.
- Nine original emulator integrations: RPCS3, Vita3K, Kyty, Dolphin, Cemu, Azahar, Ryujinx, xemu and SharpEmu.
- Windows launcher, local Python environment installer, source distribution and portable EXE build script.

---
