"""Safe, versioned updates for supported Windows emulator distributions.

Only official project release endpoints are used. Existing emulator folders are
never replaced: every update is staged, checked for its expected executable,
then installed into a new versioned directory. The caller switches the active
GameShelf path only after this function returns successfully.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlparse, urljoin, unquote, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from html.parser import HTMLParser
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import os
import re
import shutil
import tempfile
import time
import zipfile

try:
    import py7zr
except ImportError:  # Optional until a selected official release is a .7z archive.
    py7zr = None


@dataclass(frozen=True)
class UpdateTarget:
    key: str
    name: str
    official_page: str
    repo: str = ""
    executable_names: tuple[str, ...] = ()
    archive_kind: str = "github"


TARGETS: tuple[UpdateTarget, ...] = (
    UpdateTarget("duckstation", "DuckStation",
                 "https://github.com/stenzek/duckstation/releases",
                 "stenzek/duckstation", ("duckstation-qt-x64-ReleaseLTCG.exe",)),
    UpdateTarget("pcsx2", "PCSX2",
                 "https://github.com/PCSX2/pcsx2/releases",
                 "PCSX2/pcsx2", ("pcsx2-qt.exe",)),
    UpdateTarget("ppsspp", "PPSSPP",
                 "https://github.com/hrydgard/ppsspp/releases",
                 "hrydgard/ppsspp", ("PPSSPPWindows64.exe",)),
    UpdateTarget("dolphin", "Dolphin",
                 "https://dolphin-emu.org/download/",
                 "", ("Dolphin.exe",), "dolphin"),
    UpdateTarget("cemu", "Cemu",
                 "https://github.com/cemu-project/Cemu/releases",
                 "cemu-project/Cemu", ("Cemu.exe",)),
    UpdateTarget("azahar", "Azahar",
                 "https://github.com/azahar-emu/azahar/releases",
                 "azahar-emu/azahar", ("azahar.exe",)),
    UpdateTarget("flycast", "Flycast",
                 "https://github.com/flyinghead/flycast/releases",
                 "flyinghead/flycast", ("flycast.exe",)),
    UpdateTarget("vita3k", "Vita3K",
                 "https://github.com/Vita3K/Vita3K/releases",
                 "Vita3K/Vita3K", ("Vita3K.exe",)),
    UpdateTarget("lichii", "Lichii",
                 "https://github.com/zortos293/Lichii/releases",
                 "zortos293/Lichii", ("lichii.exe",)),
)
TARGET_BY_KEY = {item.key: item for item in TARGETS}
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024
MAX_EXTRACTED_BYTES = 5 * 1024 * 1024 * 1024


class UpdateError(RuntimeError):
    """An update could not be safely checked, downloaded, or installed."""


class GitHubRateLimitError(UpdateError):
    """GitHub refused an API request because its rate limit is active."""

    def __init__(self, message: str, retry_at: float):
        super().__init__(message)
        self.retry_at = float(retry_at)


# Release metadata is small and changes far less often than users tend to press
# the update button. Persist it so each check does not spend another API call.
CACHE_TTL_SECONDS = 60 * 60
STALE_CACHE_MAX_AGE_SECONDS = 14 * 24 * 60 * 60
DEFAULT_CACHE_PATH = Path(__file__).resolve().parent / "data" / "emulator_update_cache.json"
CACHE_SCHEMA = 1


def official_download_page(key: str) -> str:
    try:
        return TARGET_BY_KEY[key].official_page
    except KeyError as exc:
        raise UpdateError(f"No automatic updater is configured for {key}.") from exc


def _request(url: str, *, opener=None, accept: str = "application/vnd.github+json"):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UpdateError("Update source must use HTTPS.")
    if parsed.hostname not in {
        "api.github.com", "github.com", "dolphin-emu.org", "www.dolphin-emu.org", "dl.dolphin-emu.org",
        "objects.githubusercontent.com", "release-assets.githubusercontent.com",
    }:
        raise UpdateError("Update source is not an approved official host.")
    headers = {
        "User-Agent": "GameShelf-Emulator-Updater/0.9.40",
        "Accept": accept,
    }
    # An optional user-managed environment token increases the public API
    # allowance without storing a credential in GameShelf settings.
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if parsed.hostname == "api.github.com" and token:
        headers["Authorization"] = "Bearer " + token
    request = Request(url, headers=headers)
    try:
        return (opener or urlopen)(request, timeout=45)
    except HTTPError as exc:
        body = b""
        try:
            body = exc.read(8192)
        except Exception:
            pass
        message = body.decode("utf-8", errors="replace")
        headers = exc.headers or {}
        remaining = str(headers.get("X-RateLimit-Remaining", "")).strip()
        retry_after = str(headers.get("Retry-After", "")).strip()
        reset = str(headers.get("X-RateLimit-Reset", "")).strip()
        is_api = parsed.hostname == "api.github.com"
        looks_limited = (
            "rate limit" in message.casefold()
            or "secondary rate" in message.casefold()
            or "abuse detection" in message.casefold()
            or remaining == "0"
            or bool(retry_after)
        )
        if is_api and exc.code in (403, 429):
            # GitHub also uses 403 for secondary limits. If headers/body are
            # vague, still stop calling the API and switch to the public feed.
            now = time.time()
            if retry_after:
                try:
                    retry_at = now + max(60.0, float(retry_after))
                except ValueError:
                    try:
                        retry_at = max(now + 60.0, parsedate_to_datetime(retry_after).timestamp())
                    except (TypeError, ValueError, OverflowError):
                        retry_at = now + 60.0
            elif remaining == "0" and reset:
                try:
                    retry_at = max(now + 60.0, float(reset))
                except ValueError:
                    retry_at = now + 60.0
            else:
                retry_at = now + 60.0
            reason = "GitHub API rate limit reached" if looks_limited else "GitHub API temporarily refused requests"
            raise GitHubRateLimitError(f"{reason} (HTTP {exc.code}); using the official release webpage instead.", retry_at) from exc
        raise UpdateError(f"Official update source returned HTTP {exc.code}: {message[:240] or exc.reason}") from exc
    except Exception as exc:
        raise UpdateError(f"Could not contact the official update source: {exc}") from exc


def _read_json(url: str, *, opener=None):
    try:
        with _request(url, opener=opener) as response:
            data = json.loads(response.read(12 * 1024 * 1024).decode("utf-8"))
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"The official update service returned invalid data: {exc}") from exc
    return data


class _HrefParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag.casefold() == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def _read_html(url: str, *, opener=None) -> tuple[str, str]:
    try:
        with _request(url, opener=opener, accept="text/html,application/xhtml+xml") as response:
            body = response.read(16 * 1024 * 1024).decode("utf-8", errors="replace")
            final_url = response.geturl() if hasattr(response, "geturl") else url
            return body, final_url
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"Could not read the official release webpage: {exc}") from exc


def _select_github_release_html(key: str, channel: str, *, opener=None) -> dict:
    """Resolve a public GitHub release page without consuming REST API quota."""
    target = TARGET_BY_KEY[key]
    if channel not in ("stable", "preview"):
        raise UpdateError("Choose Stable or Preview.")
    repo = target.repo
    if channel == "stable":
        page = f"https://github.com/{repo}/releases/latest"
        html, final_url = _read_html(page, opener=opener)
        match = re.search(rf"/{re.escape(repo)}/releases/tag/([^/?#]+)", final_url)
        if not match:
            # Some test doubles and proxy frontends leave the redirect URL
            # unchanged; the canonical tag link remains present in the page.
            match = re.search(rf"href=[\"'](?:https://github\.com)?/{re.escape(repo)}/releases/tag/([^\"'?#]+)", html, re.I)
        if not match:
            raise UpdateError(f"Could not identify the latest stable {target.name} release from its official page.")
        tag = unquote(match.group(1))
        release_page = f"https://github.com/{repo}/releases/tag/{quote(tag, safe='')}"
    else:
        page = f"https://github.com/{repo}/releases"
        html, _ = _read_html(page, opener=opener)
        tag_pattern = re.compile(
            rf"href=[\"'](?:https://github\.com)?/{re.escape(repo)}/releases/tag/([^\"'?#]+)", re.I
        )
        tag = ""
        matches = list(tag_pattern.finditer(html))
        for index, match in enumerate(matches):
            previous_end = matches[index - 1].end() if index else 0
            segment = html[previous_end:match.start()]
            if re.search(r"\bPre-release\b", segment, re.I):
                tag = unquote(match.group(1))
                break
            candidate = unquote(match.group(1))
            if re.search(r"(nightly|continuous|alpha|beta|preview|dev)", candidate, re.I):
                tag = candidate
                break
        if not tag:
            raise UpdateError(f"No official preview release could be identified for {target.name}.")
        release_page = f"https://github.com/{repo}/releases/tag/{quote(tag, safe='')}"

    encoded_tag = quote(tag, safe="")
    assets_page = f"https://github.com/{repo}/releases/expanded_assets/{encoded_tag}"
    assets_html, _ = _read_html(assets_page, opener=opener)
    parser = _HrefParser()
    parser.feed(assets_html)
    matching = []
    expected_prefix = f"/{repo}/releases/download/{tag}/"
    for href in parser.hrefs:
        absolute = urljoin("https://github.com", href)
        parsed = urlparse(absolute)
        decoded_path = unquote(parsed.path)
        if parsed.scheme != "https" or parsed.hostname != "github.com" or not decoded_path.startswith(expected_prefix):
            continue
        asset_name = unquote(parsed.path.rsplit("/", 1)[-1])
        if _asset_matches(key, asset_name):
            # GitHub's expanded-assets page also displays the publisher's
            # SHA-256 beside each file. Capture it when the page exposes it.
            link_match = re.search(rf"href=[\"'](?:https://github\.com)?{re.escape(expected_prefix)}{re.escape(parsed.path.rsplit('/', 1)[-1])}[\"']", assets_html, re.I)
            digest = ""
            if link_match:
                tail = assets_html[link_match.end():link_match.end() + 5000]
                digest_match = re.search(r"sha256\s*[:=]?\s*([0-9a-f]{64})", tail, re.I)
                if digest_match:
                    digest = digest_match.group(1).lower()
            matching.append((asset_name, absolute, digest))
    if not matching:
        raise UpdateError(
            f"The official {target.name} release page did not expose a recognised Windows x64 portable archive."
        )
    asset_name, url, digest = matching[0]
    return {
        "key": key,
        "name": target.name,
        "version": tag,
        "release_name": tag,
        "published_at": "",
        "channel": channel,
        "asset_name": asset_name,
        "url": url,
        "size": 0,
        "sha256": digest,
        "release_page": release_page,
        "official_page": target.official_page,
        "metadata_source": "official release webpage",
    }

def _asset_matches(key: str, name: str) -> bool:
    value = name.casefold()
    if key == "duckstation":
        return value.endswith("duckstation-windows-x64-release.zip")
    if key == "pcsx2":
        return bool(re.fullmatch(r"pcsx2-v[^/]+-windows-x64-qt\.7z", value))
    if key == "ppsspp":
        return bool(re.fullmatch(r"ppsspp-v[^/]+-windows-x64\.zip", value))
    if key == "cemu":
        return bool(re.fullmatch(r"cemu-[^/]+-windows-x64\.zip", value))
    if key == "azahar":
        return bool(re.fullmatch(r"azahar-windows-msvc-[^/]+\.zip", value))
    if key == "flycast":
        return bool(re.fullmatch(r"flycast-win64-[^/]+\.zip", value))
    if key == "vita3k":
        return (
            "windows" in value and ("x86_64" in value or "x64" in value or "windows-latest" in value)
            and value.endswith((".7z", ".zip"))
            and "symbols" not in value and "source" not in value
        )
    if key == "lichii":
        return value == "lichii-windows-x86_64.zip"
    return False


def _select_github_release(key: str, channel: str, *, opener=None) -> dict:
    target = TARGET_BY_KEY[key]
    if channel not in ("stable", "preview"):
        raise UpdateError("Choose Stable or Preview.")
    releases = _read_json(
        f"https://api.github.com/repos/{target.repo}/releases?per_page=30",
        opener=opener,
    )
    if not isinstance(releases, list):
        raise UpdateError("The official release list was not a valid list.")
    chosen = None
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = str(release.get("tag_name", ""))
        is_preview = bool(release.get("prerelease")) or bool(
            re.search(r"(nightly|continuous|alpha|beta|preview|dev)", tag, re.I)
        )
        if channel == "stable" and not is_preview:
            chosen = release
            break
        if channel == "preview" and is_preview:
            chosen = release
            break
    if chosen is None:
        label = "preview" if channel == "preview" else "stable"
        raise UpdateError(f"No official {label} release is currently published for {target.name}.")
    assets = chosen.get("assets", [])
    if not isinstance(assets, list):
        assets = []
    matching = [a for a in assets if isinstance(a, dict) and _asset_matches(key, str(a.get("name", "")))]
    if not matching:
        raise UpdateError(
            f"The selected {target.name} release has no recognised Windows x64 portable archive. "
            "Nothing was downloaded or changed."
        )
    asset = matching[0]
    url = str(asset.get("browser_download_url", ""))
    if not url.startswith("https://github.com/"):
        raise UpdateError("The release asset URL was not an official GitHub download.")
    digest = str(asset.get("digest") or "")
    if digest and not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        digest = ""
    return {
        "key": key,
        "name": target.name,
        "version": str(chosen.get("tag_name") or chosen.get("name") or "unknown"),
        "release_name": str(chosen.get("name") or chosen.get("tag_name") or "Official release"),
        "published_at": str(chosen.get("published_at") or ""),
        "channel": channel,
        "asset_name": str(asset.get("name") or ""),
        "url": url,
        "size": int(asset.get("size") or 0),
        "sha256": digest.split(":", 1)[1].lower() if digest else "",
        "release_page": str(chosen.get("html_url") or target.official_page),
        "official_page": target.official_page,
    }


def _select_dolphin_release(channel: str, *, opener=None) -> dict:
    if channel not in ("stable", "preview"):
        raise UpdateError("Choose Stable or Preview.")
    page = "https://dolphin-emu.org/download/" if channel == "stable" else "https://dolphin-emu.org/download/dev/"
    try:
        with _request(page, opener=opener, accept="text/html") as response:
            html = response.read(8 * 1024 * 1024).decode("utf-8", errors="replace")
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"Could not read Dolphin's official download page: {exc}") from exc
    links = re.findall(
        r"""https://dl\.dolphin-emu\.org/(?:releases|builds)/[^"'<> ]+?dolphin-[^"'<> ]+?-x64\.7z""",
        html, flags=re.I,
    )
    if not links:
        links = [
            "https://dl.dolphin-emu.org" + item
            for item in re.findall(
                r"""href=["'](/(?:releases|builds)/[^"'<> ]+?dolphin-[^"'<> ]+?-x64\.7z)["']""",
                html, flags=re.I,
            )
        ]
    if not links:
        raise UpdateError("No official Windows x64 Dolphin archive was found on the selected download page.")
    url = links[0]
    filename = url.rsplit("/", 1)[-1]
    match = re.search(r"dolphin-(.+?)-x64\.7z$", filename, re.I)
    version = match.group(1) if match else filename
    return {
        "key": "dolphin",
        "name": "Dolphin",
        "version": version,
        "release_name": "Dolphin " + version,
        "published_at": "",
        "channel": channel,
        "asset_name": filename,
        "url": url,
        "size": 0,
        "sha256": "",
        "release_page": page,
        "official_page": "https://dolphin-emu.org/download/",
    }


def check_update(key: str, channel: str = "stable", *, opener=None) -> dict:
    if key not in TARGET_BY_KEY:
        raise UpdateError(f"No automatic updater is configured for {key}.")
    if TARGET_BY_KEY[key].archive_kind == "dolphin":
        return _select_dolphin_release(channel, opener=opener)
    return _select_github_release(key, channel, opener=opener)


def _load_release_cache(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("schema") == CACHE_SCHEMA and isinstance(data.get("entries"), dict):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return {"schema": CACHE_SCHEMA, "entries": {}, "github_api_retry_at": 0.0}


def _save_release_cache(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    except OSError:
        # A read-only portable install must still be able to check releases.
        pass


def _cache_key(key: str, channel: str) -> str:
    return f"{key}:{channel}"


def check_all_updates(channel: str = "stable", *, opener=None, cache_path: str | Path | None = None,
                      force_refresh: bool = False, targets: tuple[UpdateTarget, ...] | list[UpdateTarget] | None = None) -> dict:
    """Check every supported emulator without repeatedly exhausting GitHub's API quota.

    Successful metadata is cached for an hour. If GitHub returns 403/429, the
    API is put on cooldown and the public release pages are used instead. If
    those pages are also unavailable, recent saved metadata is returned with
    an explicit stale marker so the UI never presents it as a live check.
    """
    path = Path(cache_path) if cache_path is not None else DEFAULT_CACHE_PATH
    cache = _load_release_cache(path)
    entries = cache.setdefault("entries", {})
    now = time.time()
    api_retry_at = float(cache.get("github_api_retry_at", 0.0) or 0.0)
    api_rate_limited = api_retry_at > now
    results: dict[str, dict] = {}
    errors: dict[str, str] = {}
    cache_hits = 0
    webpage_fallbacks = 0
    stale_fallbacks = 0
    selected_targets = tuple(targets) if targets is not None else TARGETS

    for target in selected_targets:
        key = _cache_key(target.key, channel)
        entry = entries.get(key, {})
        cached_release = entry.get("release") if isinstance(entry, dict) else None
        fetched_at = float(entry.get("fetched_at", 0.0) or 0.0) if isinstance(entry, dict) else 0.0
        age = max(0.0, now - fetched_at) if fetched_at else float("inf")

        if not force_refresh and isinstance(cached_release, dict) and age <= CACHE_TTL_SECONDS:
            release = dict(cached_release)
            release["lookup_status"] = "cached"
            release["lookup_message"] = f"Saved official release metadata, checked {int(age // 60)} minute(s) ago."
            release["cache_age_seconds"] = int(age)
            results[target.key] = release
            cache_hits += 1
            continue

        release = None
        failure = ""
        use_webpage = api_rate_limited and target.archive_kind != "dolphin"
        if target.archive_kind == "dolphin":
            try:
                release = check_update(target.key, channel, opener=opener)
            except UpdateError as exc:
                failure = str(exc)
        elif use_webpage:
            failure = f"GitHub API is cooling down until {datetime.fromtimestamp(api_retry_at, timezone.utc).strftime('%H:%M UTC')}."
            try:
                release = _select_github_release_html(target.key, channel, opener=opener)
                webpage_fallbacks += 1
            except UpdateError as exc:
                failure += " Official webpage fallback failed: " + str(exc)
        else:
            try:
                release = check_update(target.key, channel, opener=opener)
            except GitHubRateLimitError as exc:
                api_rate_limited = True
                failures = int(cache.get("github_api_failures", 0) or 0) + 1
                cache["github_api_failures"] = failures
                # Secondary limits may omit Retry-After/reset headers. Back off
                # exponentially across checks, capped at one hour, rather than
                # retrying every minute if the user keeps pressing the button.
                backoff = min(60.0 * (2 ** min(failures - 1, 6)), 3600.0)
                api_retry_at = max(api_retry_at, exc.retry_at, time.time() + backoff)
                cache["github_api_retry_at"] = api_retry_at
                failure = str(exc)
                try:
                    release = _select_github_release_html(target.key, channel, opener=opener)
                    webpage_fallbacks += 1
                except UpdateError as page_exc:
                    failure += " Official webpage fallback failed: " + str(page_exc)
            except UpdateError as exc:
                failure = str(exc)
                # A non-rate-limit API failure can still be a transient GitHub
                # edge issue. The public release page is a safe read-only fallback.
                try:
                    release = _select_github_release_html(target.key, channel, opener=opener)
                    webpage_fallbacks += 1
                except UpdateError as page_exc:
                    failure += " Official webpage fallback failed: " + str(page_exc)

        if release is not None:
            release = dict(release)
            release["lookup_status"] = "web-fallback" if release.get("metadata_source") else "live"
            if release["lookup_status"] == "web-fallback":
                checksum_note = "Publisher SHA-256 found on the release page." if release.get("sha256") else "Publisher checksum metadata was not available on the release page."
                release["lookup_message"] = "Resolved from the official GitHub release page. " + checksum_note
            else:
                release["lookup_message"] = "Checked against the official release service."
            release["cache_age_seconds"] = 0
            entries[key] = {"fetched_at": now, "release": release}
            if target.archive_kind != "dolphin" and release.get("lookup_status") == "live":
                cache["github_api_failures"] = 0
                cache["github_api_retry_at"] = 0.0
            results[target.key] = release
            continue

        if isinstance(cached_release, dict) and age <= STALE_CACHE_MAX_AGE_SECONDS:
            release = dict(cached_release)
            release["lookup_status"] = "stale-cache"
            release["lookup_message"] = (
                f"Live check failed. Showing saved official metadata from {int(age // 3600)} hour(s) ago. "
                "This saved result is display-only; check the official page before installing. " + failure
            ).strip()
            release["cache_age_seconds"] = int(age)
            results[target.key] = release
            stale_fallbacks += 1
        else:
            errors[target.key] = failure or "No current release metadata is available."

    _save_release_cache(path, cache)
    return {
        "updates": results,
        "errors": errors,
        "channel": channel,
        "cache_hits": cache_hits,
        "webpage_fallbacks": webpage_fallbacks,
        "stale_fallbacks": stale_fallbacks,
        "api_rate_limited": api_rate_limited,
        "rate_limit_retry_at": api_retry_at if api_retry_at > now else 0.0,
    }


def _safe_member(name: str) -> str:
    normal = name.replace("\\", "/")
    raw_parts = normal.split("/")
    if (not normal or normal.startswith("/") or
            re.match(r"^[A-Za-z]:", normal) or
            any(part in ("", ".", "..") for part in raw_parts) or
            ":" in normal):
        raise UpdateError(f"Unsafe path in emulator archive: {name!r}")
    if any(re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)
           for part in raw_parts):
        raise UpdateError(f"Windows-reserved filename in emulator archive: {name!r}")
    return normal


def _download(url: str, destination: Path, *, expected_size: int = 0,
              expected_sha256: str = "", opener=None) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in (
        "github.com", "dl.dolphin-emu.org",
    ):
        raise UpdateError("The emulator archive URL is not from an approved official download host.")
    digest = sha256()
    total = 0
    try:
        with _request(url, opener=opener, accept="application/octet-stream") as response:
            with destination.open("wb") as out:
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    total += len(block)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise UpdateError("The emulator archive exceeds the 2 GB safety limit.")
                    out.write(block)
                    digest.update(block)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"Emulator download failed: {exc}") from exc
    if total == 0:
        raise UpdateError("The official server returned an empty emulator archive.")
    if expected_size and total != expected_size:
        raise UpdateError(f"Downloaded size mismatch (expected {expected_size:,} bytes, received {total:,}).")
    result = digest.hexdigest()
    if expected_sha256 and result.casefold() != expected_sha256.casefold():
        raise UpdateError("The downloaded archive failed the publisher's SHA-256 check.")
    return result


def _extract_archive(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    suffix = archive.suffix.casefold()
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(archive) as zf:
                infos = zf.infolist()
                if len(infos) > 100000:
                    raise UpdateError("The emulator archive contains too many files.")
                total = sum(item.file_size for item in infos)
                if total > MAX_EXTRACTED_BYTES:
                    raise UpdateError("The emulator archive exceeds the 5 GB extraction safety limit.")
                seen: set[str] = set()
                files: set[str] = set()
                directories: set[str] = set()
                normalized_infos = []
                for item in infos:
                    normalized = _safe_member(item.filename.rstrip("/\\"))
                    key = normalized.casefold()
                    if key in seen:
                        raise UpdateError(f"Duplicate or case-colliding path in emulator archive: {item.filename!r}")
                    seen.add(key)
                    if item.is_dir() or item.filename.endswith(("/", "\\")):
                        directories.add(key)
                    else:
                        files.add(key)
                    mode = (item.external_attr >> 16) & 0xFFFF
                    if (mode & 0o170000) == 0o120000:
                        raise UpdateError("Symbolic links are not accepted in emulator update archives.")
                    normalized_infos.append((item, normalized))
                if files & directories:
                    raise UpdateError("A path is declared as both a file and a directory in the emulator archive.")
                for file_name in files:
                    parts = file_name.split("/")
                    if any("/".join(parts[:index]) in files for index in range(1, len(parts))):
                        raise UpdateError("A file path conflicts with a parent directory in the emulator archive.")
                for item, normalized in normalized_infos:
                    parts = normalized.split("/")
                    output = root.joinpath(*parts)
                    resolved = output.resolve(strict=False)
                    if not resolved.is_relative_to(root):
                        raise UpdateError(f"Unsafe path in emulator archive: {item.filename!r}")
                    if item.is_dir() or item.filename.endswith(("/", "\\")):
                        output.mkdir(parents=True, exist_ok=True)
                        continue
                    output.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        with zf.open(item, "r") as source, output.open("xb") as target:
                            shutil.copyfileobj(source, target, length=1024 * 1024)
                    except FileExistsError as exc:
                        raise UpdateError(f"Duplicate output path in emulator archive: {item.filename!r}") from exc
                    if output.stat().st_size != item.file_size:
                        raise UpdateError(f"Extracted file size mismatch: {item.filename!r}")
        except zipfile.BadZipFile as exc:
            raise UpdateError("The downloaded ZIP archive is damaged.") from exc
        return
    if suffix == ".7z":
        if py7zr is None:
            raise UpdateError("This release uses a .7z archive. Install the included py7zr dependency, then retry.")
        try:
            with py7zr.SevenZipFile(archive, mode="r") as zf:
                names = zf.getnames()
                if len(names) > 100000:
                    raise UpdateError("The emulator archive contains too many files.")
                seen: set[str] = set()
                for name in names:
                    normalized = _safe_member(name.rstrip("/\\"))
                    key = normalized.casefold()
                    if key in seen:
                        raise UpdateError(f"Duplicate or case-colliding path in emulator archive: {name!r}")
                    seen.add(key)
                info = zf.list()
                for item in info:
                    if bool(getattr(item, "is_symlink", False)):
                        raise UpdateError("Symbolic links are not accepted in emulator update archives.")
                total = sum(int(getattr(item, "uncompressed", 0) or 0) for item in info)
                if total > MAX_EXTRACTED_BYTES:
                    raise UpdateError("The emulator archive exceeds the 5 GB extraction safety limit.")
                zf.extractall(path=destination)
        except UpdateError:
            raise
        except Exception as exc:
            raise UpdateError(f"The downloaded 7z archive could not be extracted: {exc}") from exc
        return
    raise UpdateError(f"Unsupported official archive format: {archive.name}")


def _find_executable(root: Path, names: tuple[str, ...]) -> Path:
    wanted = {name.casefold() for name in names}
    matches = [p for p in root.rglob("*") if p.is_file() and p.name.casefold() in wanted]
    if not matches:
        raise UpdateError("The extracted archive does not contain the expected emulator executable: "
                          + ", ".join(names))
    matches.sort(key=lambda p: (len(p.relative_to(root).parts), p.as_posix().casefold()))
    return matches[0]


def _safe_version(value: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-")
    return (clean or "unknown")[:90]


def install_update(key: str, release: dict, base: str | Path, *,
                   opener=None) -> tuple[str, str]:
    """Download and stage an official release; return (absolute exe path, version).

    No existing emulator directory or user-data folder is modified. The active
    GameShelf settings path is deliberately left to the caller to switch only
    after this function returns successfully.
    """
    if key not in TARGET_BY_KEY or release.get("key") != key:
        raise UpdateError("The selected release does not match the requested emulator.")
    target = TARGET_BY_KEY[key]
    base = Path(base).resolve()
    managed_root = base / "Emulators" / "Managed" / key
    managed_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".gameshelf_download_", dir=managed_root) as temp_text:
        temp = Path(temp_text)
        asset_name = str(release.get("asset_name") or "emulator.archive")
        if Path(asset_name).name != asset_name or "/" in asset_name or "\\" in asset_name:
            raise UpdateError("The official release returned an unsafe archive filename.")
        archive = temp / asset_name
        checksum = _download(
            str(release.get("url") or ""), archive,
            expected_size=int(release.get("size") or 0),
            expected_sha256=str(release.get("sha256") or ""),
            opener=opener,
        )
        stage = temp / "extracted"
        _extract_archive(archive, stage)
        _find_executable(stage, target.executable_names)
        safe_version = _safe_version(str(release.get("version") or "unknown"))
        install_name = safe_version + "-" + checksum[:10]
        destination = managed_root / install_name
        if destination.exists():
            existing = _find_executable(destination, target.executable_names)
            return str(existing.resolve()), str(release.get("version") or safe_version)
        metadata = {
            "key": key,
            "name": target.name,
            "version": str(release.get("version") or safe_version),
            "asset_name": str(release.get("asset_name") or ""),
            "sha256": checksum,
            "source": str(release.get("url") or ""),
        }
        (stage / "gameshelf-install.json").write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )
        try:
            stage.replace(destination)
        except FileExistsError:
            pass
        installed = _find_executable(destination, target.executable_names)
        return str(installed.resolve()), metadata["version"]


def record_active_path(settings, key: str, new_path: str, version: str,
                       current_path: str = "") -> None:
    """Record rollback target and switch active settings after a verified install."""
    current = (current_path or settings.values.get("emulators", {}).get(key, "")).strip()
    new_value = str(new_path)
    history = settings.values.setdefault("emulator_update_history", {})
    if not isinstance(history, dict):
        history = {}
        settings.values["emulator_update_history"] = history
    stack = history.setdefault(key, [])
    if not isinstance(stack, list):
        stack = []
        history[key] = stack
    if current and os.path.normcase(os.path.abspath(current)) != os.path.normcase(os.path.abspath(new_value)):
        if current not in stack:
            stack.append(current)
    settings.values.setdefault("emulators", {})[key] = new_value
    versions = settings.values.setdefault("emulator_versions", {})
    if not isinstance(versions, dict):
        versions = {}
        settings.values["emulator_versions"] = versions
    versions[key] = version
    settings.save()


def restore_previous_path(settings, key: str, base: str | Path | None = None) -> str:
    """Switch back to the most recent existing path without deleting any install."""
    history = settings.values.get("emulator_update_history", {})
    stack = history.get(key, []) if isinstance(history, dict) else []
    base_path = Path(base).resolve() if base is not None else Path.cwd()
    while stack:
        candidate = str(stack.pop())
        candidate_path = Path(candidate)
        if not candidate_path.is_absolute():
            candidate_path = base_path / candidate_path
        if candidate_path.is_file():
            settings.values.setdefault("emulators", {})[key] = candidate
            versions = settings.values.setdefault("emulator_versions", {})
            versions.pop(key, None)
            settings.save()
            return candidate
    settings.save()
    raise UpdateError("There is no previous emulator executable available to restore.")


def current_version_label(settings, key: str, base: str | Path | None = None) -> str:
    path = str(settings.values.get("emulators", {}).get(key, "") or "")
    if not path:
        return "Not configured"
    version = settings.values.get("emulator_versions", {}).get(key, "")
    if version:
        return str(version)
    candidate = Path(path)
    if not candidate.is_absolute() and base is not None:
        candidate = Path(base) / candidate
    for parent in (candidate.parent, *candidate.parents):
        marker = parent / "gameshelf-install.json"
        if marker.is_file():
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
                if data.get("key") == key:
                    return str(data.get("version") or "Unknown")
            except (OSError, ValueError):
                pass
        if parent.name.casefold() == "emulators":
            break
    return "Unknown (existing install)"
