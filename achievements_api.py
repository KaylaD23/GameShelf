"""Read-only RetroAchievements web API client for GameShelf.

This is not an emulator login or unlock mechanism. It reads progress already
published by RetroAchievements for an explicitly configured user.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from version_info import APP_VERSION

API_ROOT = 'https://retroachievements.org/API/'
WEBSITE = 'https://retroachievements.org'
PAGE_SIZE = 500  # Official maximum for API_GetUserCompletionProgress
MAX_PAGES = 40  # Prevent pathological requests on malformed responses


class AchievementsError(RuntimeError):
    """Safe display message. NEVER include a query string or API key."""


def valid_username(value: str) -> str:
    name = str(value).strip()
    if not 1 <= len(name) <= 64 or any(ord(char) < 32 for char in name):
        raise AchievementsError('Enter your RetroAchievements username (1–64 characters).')
    return name


def valid_web_key(value: str) -> str:
    token = str(value).strip()
    if not re.fullmatch(r'[A-Za-z0-9]{20,128}', token):
        raise AchievementsError('Enter a valid RetroAchievements Web API key from your account settings.')
    return token


def _integer(value, default=0) -> int:
    try:
        return max(0, int(value))
    except (ValueError, TypeError, OverflowError):
        return default


def _text(value) -> str:
    return str(value or '').strip()


def _date(value) -> str:
    return _text(value).replace('T', ' ').split('+')[0].replace('Z', '')


@dataclass(frozen=True)
class GameProgress:
    id: int
    title: str
    console_id: int
    console_name: str
    possible: int
    unlocked: int
    hardcore: int
    image: str
    last_unlock: str
    award: str

    @property
    def percent(self) -> int:
        return round(100 * min(self.unlocked, self.possible) / self.possible) if self.possible else 0


@dataclass(frozen=True)
class Achievement:
    id: int
    title: str
    description: str
    points: int
    earned: str
    hardcore_date: str
    badge: str
    order: int

    @property
    def status(self) -> str:
        return 'Hardcore' if self.hardcore_date else ('Unlocked' if self.earned else 'Locked')

    @property
    def earned_date(self) -> str:
        return _date(self.hardcore_date or self.earned)


@dataclass(frozen=True)
class GameDetails:
    game_id: int
    title: str
    console_id: int
    achievements: tuple[Achievement, ...]
    unlocked: int
    hardcore: int


def parse_games(payload: object) -> tuple[list[GameProgress], int]:
    if not isinstance(payload, dict) or not isinstance(payload.get('Results'), list):
        raise AchievementsError('RetroAchievements returned an unexpected completion-progress response.')
    total = _integer(payload.get('Total'))
    games = []
    for entry in payload['Results']:
        if not isinstance(entry, dict):
            continue
        game_id = _integer(entry.get('GameID'))
        if not game_id:
            continue
        games.append(GameProgress(
            id=game_id, title=_text(entry.get('Title')) or f'Game {game_id}',
            console_id=_integer(entry.get('ConsoleID')),
            console_name=_text(entry.get('ConsoleName')) or 'Other',
            possible=_integer(entry.get('MaxPossible')),
            unlocked=_integer(entry.get('NumAwarded')),
            hardcore=_integer(entry.get('NumAwardedHardcore')),
            image=_text(entry.get('ImageIcon')),
            last_unlock=_text(entry.get('MostRecentAwardedDate')),
            award=_text(entry.get('HighestAwardKind')),
        ))
    return games, total


def parse_details(payload: object) -> GameDetails:
    if not isinstance(payload, dict):
        raise AchievementsError('RetroAchievements returned an unexpected game response.')
    game_id = _integer(payload.get('ID'))
    if not game_id or not isinstance(payload.get('Achievements'), dict):
        raise AchievementsError('The selected game has no valid achievement response.')
    result = []
    for key, item in payload['Achievements'].items():
        if not isinstance(item, dict):
            continue
        achievement_id = _integer(item.get('ID') or key)
        if not achievement_id:
            continue
        result.append(Achievement(
            id=achievement_id,
            title=_text(item.get('Title')) or f'Achievement {achievement_id}',
            description=_text(item.get('Description')),
            points=_integer(item.get('Points')),
            earned=_text(item.get('DateEarned')),
            hardcore_date=_text(item.get('DateEarnedHardcore')),
            badge=_text(item.get('BadgeName')),
            order=_integer(item.get('DisplayOrder')),
        ))
    result.sort(key=lambda a: (a.order, a.id))
    return GameDetails(game_id, _text(payload.get('Title')) or f'Game {game_id}',
                       _integer(payload.get('ConsoleID')), tuple(result),
                       _integer(payload.get('NumAwardedToUser')),
                       _integer(payload.get('NumAwardedToUserHardcore')))


def platform_options(games: list[GameProgress], catalog=None) -> list[tuple[str, int]]:
    """Use official ConsoleID values; never confuse similarly named consoles."""
    systems = {game.console_id: game.console_name for game in games if game.console_id}
    # Show compatible frontend platforms even when the account has no unlocks yet.
    # Official IDs come from GetConsoleIDs instead of guessed platform constants.
    for console_id, name in (catalog or []):
        if name.casefold() in {
            'playstation', 'playstation 2', 'playstation portable', 'psp',
            'nintendo 64', 'gamecube', 'nintendo gamecube', 'wii',
            'dreamcast', 'sega dreamcast',
        } and console_id and console_id not in systems:
            systems[console_id] = name
    # Helpful labels without guessing a platform's ID or grouping similarly named systems.
    display_aliases = {
        'playstation': 'PlayStation 1 (PS1)',
        'playstation 2': 'PlayStation 2 (PS2)',
        'playstation portable': 'PlayStation Portable (PSP)',
        'psp': 'PlayStation Portable (PSP)',
        'dreamcast': 'Sega Dreamcast',
    }
    preferred = ('PlayStation 1 (PS1)', 'PlayStation 2 (PS2)',
                 'PlayStation Portable (PSP)', 'Nintendo 64',
                 'GameCube', 'Nintendo GameCube', 'Wii', 'Sega Dreamcast')
    return sorted(((display_aliases.get(label.casefold(), label), sid)
                   for sid, label in systems.items()),
                  key=lambda row: (preferred.index(row[0]) if row[0] in preferred else len(preferred),
                                   row[0].casefold(), row[1]))


def platform_totals(games: list[GameProgress]) -> tuple[int, int, int]:
    return (sum(g.unlocked for g in games), sum(g.hardcore for g in games),
            sum(g.possible for g in games))


def image_url(path: str) -> str:
    """Restrict image references to official RA images, not arbitrary URLs."""
    if not isinstance(path, str):
        return ''
    if re.fullmatch(r'/Images/[A-Za-z0-9_.-]+\.(?:png|jpg|jpeg|webp)', path, re.I):
        return WEBSITE + path
    return ''


def badge_url(name: str, *, earned: bool = True) -> str:
    """Achievement badges use the official media host and documented badge names."""
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', name):
        return ''
    # Locked badges have a _lock variant on RA's media CDN.
    return f'https://media.retroachievements.org/Badge/{name}{"" if earned else "_lock"}.png'


class RetroAchievementsClient:
    def __init__(self, username: str, api_key: str, opener=None, timeout: float = 12):
        self.username = valid_username(username)
        self.api_key = valid_web_key(api_key)
        self.opener = opener or urlopen
        self.timeout = timeout

    def _get(self, endpoint: str, **params):
        # Whitelisted endpoints only; never allow a remote URL to receive the key.
        if endpoint not in ('API_GetUserCompletionProgress.php', 'API_GetGameInfoAndUserProgress.php',
                            'API_GetConsoleIDs.php'):
            raise AchievementsError('Unsupported RetroAchievements endpoint.')
        query = urlencode({'y': self.api_key, 'u': self.username, **params})
        request = Request(API_ROOT + endpoint + '?' + query,
                          headers={'User-Agent': f'GameShelf/{APP_VERSION} (RetroAchievements viewer)',
                                   'Accept': 'application/json'})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                if response.headers.get('Content-Length') and _integer(response.headers.get('Content-Length')) > 6_000_000:
                    raise AchievementsError('RetroAchievements response was unexpectedly large.')
                content = response.read(6_000_001)
                if len(content) > 6_000_000:
                    raise AchievementsError('RetroAchievements response was unexpectedly large.')
            data = json.loads(content)
        except HTTPError as exc:
            # HTTPError.reason and URL may contain sensitive request information.
            if exc.code in (401, 403):
                raise AchievementsError('RetroAchievements rejected the API key or denied access.') from None
            if exc.code == 429:
                raise AchievementsError('RetroAchievements rate limit reached. Retry later.') from None
            raise AchievementsError(f'RetroAchievements returned HTTP {exc.code}.') from None
        except (URLError, TimeoutError, OSError):
            raise AchievementsError('Cannot reach RetroAchievements. Check the connection and retry.') from None
        except (UnicodeError, ValueError):
            raise AchievementsError('RetroAchievements returned invalid JSON.') from None
        if isinstance(data, dict) and (data.get('Error') or data.get('Success') is False):
            # Never relay arbitrary remote error strings that may echo our query.
            raise AchievementsError('RetroAchievements rejected the request. Verify your username and Web API key.')
        return data

    def systems(self) -> list[tuple[int, str]]:
        payload = self._get('API_GetConsoleIDs.php', a=1, g=1)
        if not isinstance(payload, list):
            raise AchievementsError('RetroAchievements returned an invalid system catalogue.')
        return [(_integer(entry.get('ID')), _text(entry.get('Name')))
                for entry in payload if isinstance(entry, dict) and _integer(entry.get('ID'))]

    def completion(self, progress=None) -> list[GameProgress]:
        records: list[GameProgress] = []
        seen: set[int] = set()
        offset = 0
        for _ in range(MAX_PAGES):
            chunk, total = parse_games(self._get('API_GetUserCompletionProgress.php', c=PAGE_SIZE, o=offset))
            if not chunk and offset < total:
                raise AchievementsError('RetroAchievements returned an incomplete completion-progress list.')
            for game in chunk:
                if game.id not in seen:
                    records.append(game)
                    seen.add(game.id)
            offset += len(chunk)
            if progress is not None:
                progress(len(records), total)
            if offset >= total:
                return records
        raise AchievementsError('Too many RetroAchievements pages. Refresh later to avoid excessive requests.')

    def game(self, game_id: int) -> GameDetails:
        if not isinstance(game_id, int) or not 0 < game_id <= 2**31 - 1:
            raise AchievementsError('Invalid RetroAchievements game ID.')
        details = parse_details(self._get('API_GetGameInfoAndUserProgress.php', g=game_id))
        if details.game_id != game_id:
            raise AchievementsError('RetroAchievements returned a different game than requested.')
        return details
