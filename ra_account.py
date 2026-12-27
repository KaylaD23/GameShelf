"""Separate secure vault entry for the RetroAchievements read-only Web API key."""
from __future__ import annotations
import os
from api_key_store import KeyStoreError, _read_windows, _write_windows, _delete_windows, _keyring_module, _on_windows
from achievements_api import valid_web_key

TARGET = 'GameShelf/RetroAchievements Web API Key'
SERVICE = 'GameShelf - RetroAchievements Web API'
ENV_NAME = 'RETROACHIEVEMENTS_WEB_API_KEY'


def load_key() -> str:
    try:
        if _on_windows():
            key = _read_windows(TARGET)
        else:
            key = _keyring_module().get_password(SERVICE, 'RetroAchievements') or ''
    except Exception:
        key = ''
    return key or os.environ.get(ENV_NAME, '')


def save_key(value: str) -> None:
    key = valid_web_key(value)
    try:
        if _on_windows():
            _write_windows(key, TARGET)
        else:
            _keyring_module().set_password(SERVICE, 'RetroAchievements', key)
    except Exception as exc:
        raise KeyStoreError('Unable to save RetroAchievements key securely in the system credential store.') from exc


def forget_key() -> None:
    try:
        if _on_windows():
            _delete_windows(TARGET)
        else:
            vault = _keyring_module()
            if vault.get_password(SERVICE, 'RetroAchievements') is not None:
                vault.delete_password(SERVICE, 'RetroAchievements')
    except Exception as exc:
        raise KeyStoreError('Unable to remove the RetroAchievements key from secure storage.') from exc
