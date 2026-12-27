"""Rate-limit resilience for the GameShelf emulator release checker."""
from __future__ import annotations

import io
import json
from email.message import Message
from pathlib import Path
import sys
import time
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

import emulator_updates as updates


class FakeResponse:
    def __init__(self, payload=b"", url="https://api.github.com/test"):
        self.stream = io.BytesIO(payload if isinstance(payload, bytes) else payload.encode())
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.stream.read(size)

    def geturl(self):
        return self.url


def rate_limit_error(url="https://api.github.com/repos/test/project/releases?per_page=30", reset=None):
    headers = Message()
    headers["X-RateLimit-Limit"] = "60"
    headers["X-RateLimit-Remaining"] = "0"
    headers["X-RateLimit-Reset"] = str(reset or (time.time() + 1800))
    body = json.dumps({"message": "API rate limit exceeded for shared public IP"}).encode()
    return HTTPError(url, 403, "Forbidden", headers, io.BytesIO(body))


def html_opener_for(target, channel="stable", tag="v9.8.7"):
    def opener(request, timeout):
        url = request.full_url
        if url.endswith("/releases/latest"):
            return FakeResponse(b"<html>latest release</html>", f"https://github.com/{target.repo}/releases/tag/{tag}")
        if url.endswith("/releases") and channel == "preview":
            page = (f'<span>Pre-release</span><a href="/{target.repo}/releases/tag/{tag}">{tag}</a>').encode()
            return FakeResponse(page, url)
        if url.endswith(f"/releases/expanded_assets/{tag}"):
            name = {
                "duckstation": "duckstation-windows-x64-release.zip",
                "pcsx2": "pcsx2-v9.8.7-windows-x64-Qt.7z",
                "ppsspp": "ppsspp-v9.8.7-windows-x64.zip",
                "cemu": "cemu-v9.8.7-windows-x64.zip",
                "azahar": "azahar-windows-msvc-v9.8.7.zip",
                "flycast": "flycast-win64-v9.8.7.zip",
                "vita3k": "Vita3K-windows-x86_64-v9.8.7.7z",
                "lichii": "lichii-windows-x86_64.zip",
            }[target.key]
            page = f'<a href="/{target.repo}/releases/download/{tag}/{name}">Download</a>'.encode()
            return FakeResponse(page, url)
        raise AssertionError(f"Unexpected request: {url}")
    return opener


def test_rate_limit_403_is_classified_and_uses_reset_header():
    target = updates.TARGET_BY_KEY["duckstation"]
    reset = time.time() + 2400
    with pytest.raises(updates.GitHubRateLimitError) as caught:
        updates.check_update("duckstation", opener=lambda request, timeout: (_ for _ in ()).throw(
            rate_limit_error(request.full_url, reset)
        ))
    assert caught.value.retry_at >= reset
    assert "rate limit" in str(caught.value).casefold()


def test_check_all_stops_api_requests_after_first_403_and_uses_official_pages(tmp_path):
    targets = (updates.TARGET_BY_KEY["duckstation"], updates.TARGET_BY_KEY["pcsx2"])
    api_calls = []

    def opener(request, timeout):
        url = request.full_url
        if url.startswith("https://api.github.com/"):
            api_calls.append(url)
            raise rate_limit_error(url)
        for target in targets:
            if url.endswith("/releases/latest") and f"/{target.repo}/" in url:
                tag = "v9.8.7"
                return FakeResponse(b"<html>latest</html>", f"https://github.com/{target.repo}/releases/tag/{tag}")
            if url.endswith(f"/{target.repo}/releases/expanded_assets/v9.8.7"):
                name = "duckstation-windows-x64-release.zip" if target.key == "duckstation" else "pcsx2-v9.8.7-windows-x64-Qt.7z"
                return FakeResponse(f'<a href="/{target.repo}/releases/download/v9.8.7/{name}">download</a>'.encode(), url)
        raise AssertionError(url)

    result = updates.check_all_updates("stable", cache_path=tmp_path / "cache.json", opener=opener, targets=targets)
    assert len(api_calls) == 1
    assert set(result["updates"]) == {"duckstation", "pcsx2"}
    assert result["api_rate_limited"] is True
    assert result["webpage_fallbacks"] == 2
    assert all(v["lookup_status"] == "web-fallback" for v in result["updates"].values())
    assert all(v["sha256"] == "" for v in result["updates"].values())


def test_release_cache_avoids_repeated_api_calls_for_one_hour(tmp_path):
    target = updates.TARGET_BY_KEY["lichii"]
    payload = [{
        "tag_name": "build-900", "name": "Lichii build 900", "draft": False,
        "prerelease": False, "published_at": "2026-12-25T00:00:00Z",
        "html_url": "https://github.com/zortos293/Lichii/releases/tag/build-900",
        "assets": [{
            "name": "lichii-windows-x86_64.zip",
            "browser_download_url": "https://github.com/zortos293/Lichii/releases/download/build-900/lichii-windows-x86_64.zip",
            "size": 123, "digest": "sha256:" + "a" * 64,
        }],
    }]
    calls = []

    def first(request, timeout):
        calls.append(request.full_url)
        return FakeResponse(json.dumps(payload).encode(), request.full_url)

    cache = tmp_path / "emulator_update_cache.json"
    first_result = updates.check_all_updates("stable", cache_path=cache, opener=first, targets=(target,))
    assert first_result["updates"]["lichii"]["version"] == "build-900"
    assert len(calls) == 1

    def must_not_call(request, timeout):
        raise AssertionError("Fresh cached metadata should prevent another network request")

    second_result = updates.check_all_updates("stable", cache_path=cache, opener=must_not_call, targets=(target,))
    assert second_result["cache_hits"] == 1
    assert second_result["updates"]["lichii"]["lookup_status"] == "cached"
    assert second_result["updates"]["lichii"]["version"] == "build-900"


def test_rate_limit_cooldown_persists_and_fresh_cache_remains_usable(tmp_path):
    target = updates.TARGET_BY_KEY["duckstation"]
    cache = tmp_path / "cache.json"
    seed = {
        "schema": updates.CACHE_SCHEMA,
        "github_api_retry_at": time.time() + 1800,
        "entries": {},
    }
    cache.write_text(json.dumps(seed), encoding="utf-8")
    calls = []

    def opener(request, timeout):
        calls.append(request.full_url)
        return html_opener_for(target)(request, timeout)

    result = updates.check_all_updates("stable", cache_path=cache, opener=opener, targets=(target,))
    assert not any(url.startswith("https://api.github.com/") for url in calls)
    assert result["api_rate_limited"] is True
    assert result["webpage_fallbacks"] == 1


def test_stale_cache_is_display_only_when_both_github_paths_fail(tmp_path):
    target = updates.TARGET_BY_KEY["duckstation"]
    cache = tmp_path / "cache.json"
    old_release = {
        "key": "duckstation", "name": "DuckStation", "version": "old-tag",
        "asset_name": "duckstation-windows-x64-release.zip",
        "url": "https://github.com/stenzek/duckstation/releases/download/old-tag/duckstation-windows-x64-release.zip",
        "size": 0, "sha256": "", "channel": "stable", "release_page": target.official_page,
        "official_page": target.official_page,
    }
    cache.write_text(json.dumps({
        "schema": updates.CACHE_SCHEMA,
        "github_api_retry_at": 0,
        "entries": {"duckstation:stable": {"fetched_at": time.time() - 7200, "release": old_release}},
    }), encoding="utf-8")

    def offline(request, timeout):
        if request.full_url.startswith("https://api.github.com/"):
            raise rate_limit_error(request.full_url)
        raise HTTPError(request.full_url, 503, "Unavailable", Message(), io.BytesIO(b"offline"))

    result = updates.check_all_updates("stable", cache_path=cache, opener=offline, targets=(target,))
    release = result["updates"]["duckstation"]
    assert release["version"] == "old-tag"
    assert release["lookup_status"] == "stale-cache"
    assert result["stale_fallbacks"] == 1
    assert "display-only" in release["lookup_message"]


def test_preview_html_fallback_selects_prerelease_tag(tmp_path):
    target = updates.TARGET_BY_KEY["lichii"]
    result = updates._select_github_release_html(
        "lichii", "preview", opener=html_opener_for(target, channel="preview", tag="nightly-2026-12-25")
    )
    assert result["version"] == "nightly-2026-12-25"
    assert result["channel"] == "preview"
    assert result["asset_name"] == "lichii-windows-x86_64.zip"


def test_ui_explains_cache_rate_limit_and_blocks_stale_install():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "emulator_update_cache.json" in source
    assert "GitHub API rate limit active" in source
    assert "stale-cache" in source
    assert "will not install from stale cached metadata" in source


def test_webpage_fallback_captures_publisher_sha256_when_present():
    target = updates.TARGET_BY_KEY["duckstation"]
    digest = "b" * 64

    def opener(request, timeout):
        url = request.full_url
        if url.endswith("/releases/latest"):
            return FakeResponse(b"<html>latest</html>", f"https://github.com/{target.repo}/releases/tag/latest")
        if url.endswith("/releases/expanded_assets/latest"):
            return FakeResponse(
                f'<a href="/{target.repo}/releases/download/latest/duckstation-windows-x64-release.zip">ZIP</a>'
                f'<span>sha256:{digest}</span>'.encode(), url
            )
        raise AssertionError(url)

    release = updates._select_github_release_html("duckstation", "stable", opener=opener)
    assert release["sha256"] == digest


def test_update_manifest_includes_new_readme_and_does_not_touch_release_cache(tmp_path):
    from update_existing_gameshelf import APP_FILES, install
    assert "CHANGELOG.md" in APP_FILES
    target = tmp_path / "existing"
    target.mkdir()
    data = target / "data"
    data.mkdir()
    cache = data / "emulator_update_cache.json"
    cache.write_text('{"schema":1,"entries":{"user:stable":{"keep":true}}}', encoding="utf-8")
    install(target, ROOT)
    assert cache.read_text(encoding="utf-8") == '{"schema":1,"entries":{"user:stable":{"keep":true}}}'
    assert (target / "CHANGELOG.md").is_file()
    assert (target / "VERSION.txt").read_text(encoding="utf-8").strip() == "0.9.40"
    assert not list(target.glob("README_V*.txt"))
    assert not list(target.glob("RELEASE_NOTES*.txt"))
