"""v0.9.19 regression checks: a broken provider must not remain selectable."""
from pathlib import Path
from unittest.mock import patch
import pytest
import cover_downloader as covers

ROOT=Path(__file__).resolve().parents[1]

def test_giant_bomb_removed_from_cover_provider_options():
    for name in ('Giant Bomb Tracker', 'Giant Bomb', 'MobyGames'):
        assert name not in covers.PROVIDERS
    assert covers.PROVIDERS == (
        'All Free Sources', 'Libretro Thumbnails', 'PS Covers (Standard)', 'PS Covers (3D)',
        'Redump-assisted', 'SteamGridDB', 'GOG', 'Steam Store', 'Wikipedia')

def test_old_provider_selection_is_rejected_without_network():
    with patch.object(covers, '_get', side_effect=AssertionError('network access attempted')):
        with pytest.raises(covers.CoverError,match='Unknown cover provider'):
            covers.find_covers('A Train 6','Giant Bomb Tracker')

def test_no_tracker_scraper_or_ui_references_remain():
    assert not hasattr(covers, 'search_giantbomb_tracker')
    assert not hasattr(covers, 'parse_giantbomb_tracker')
    assert not hasattr(covers, 'GIANT_BOMB_TRACKER_URL')
    assert 'Giant Bomb Tracker' not in (ROOT/'cover_ui.py').read_text(encoding='utf-8')
    assert 'Giant Bomb Tracker' not in (ROOT/'cover_downloader.py').read_text(encoding='utf-8')

def test_remaining_providers_are_available():
    assert covers._valid_host('https://images.gog-statics.com/cover.png','GOG')
    assert covers._valid_host('https://redump.info/disc/123','Redump')
    assert covers._valid_host('https://cdn.cloudflare.steamstatic.com/a.jpg','Steam Store')
    assert covers._valid_host('https://upload.wikimedia.org/wikipedia/commons/a.jpg','Wikipedia')
    assert covers._valid_host('https://www.steamgriddb.com/a.jpg','SteamGridDB')
