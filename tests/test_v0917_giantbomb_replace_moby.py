"""Provider retirement and credential migration checks."""
from pathlib import Path
import pytest
import cover_downloader as covers
import api_key_store as vault

ROOT=Path(__file__).resolve().parents[1]

def test_giantbomb_and_mobygames_not_active():
    assert 'Giant Bomb Tracker' not in covers.PROVIDERS
    assert 'Giant Bomb' not in covers.PROVIDERS
    assert 'MobyGames' not in covers.PROVIDERS
    assert 'SteamGridDB' in covers.PROVIDERS
    assert 'Redump-assisted' in covers.PROVIDERS
    interface=(ROOT/'cover_ui.py').read_text()
    assert "return provider == 'SteamGridDB'" in interface

def test_existing_credentials_are_preserved_not_used():
    # Avoid deleting a user's secrets as a side-effect of provider retirement.
    assert vault._provider_info('Giant Bomb')[-1]=='GIANTBOMB_API_KEY'
    assert vault._provider_info('SteamGridDB')[-1]=='STEAMGRIDDB_API_KEY'
    with pytest.raises(vault.KeyStoreError):
        vault._provider_info('MobyGames')
    with pytest.raises(vault.KeyStoreError):
        vault._provider_info('Giant Bomb Tracker')

def test_installer_contains_new_release_and_no_moby_provider():
    assert 'MobyGames' not in (ROOT/'cover_ui.py').read_text()
    assert 'MobyGames' not in (ROOT/'cover_downloader.py').read_text()
    installer=(ROOT.parent/'update_existing_gameshelf.py').read_text()
    assert 'RELEASE = "0.9.40"' in installer
    assert 'CHANGELOG.md' in installer
    assert 'v0.9.19' in (ROOT/'CHANGELOG.md').read_text(encoding='utf-8')
