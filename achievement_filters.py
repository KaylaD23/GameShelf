"""Pure achievement visibility and ordering rules for GameShelf.

No Qt/network dependency; filters only the selected game's already-loaded details.
An achievement earned in Hardcore also counts as Unlocked.
"""
from __future__ import annotations

from typing import Sequence, TypeVar

A = TypeVar('A')

VISIBILITY_OPTIONS = (
    ('All achievements', 'all'),
    ('Locked only', 'locked'),
    ('Unlocked only', 'unlocked'),
    ('Hardcore only', 'hardcore'),
)
ORDER_OPTIONS = (
    ('Original order', 'original'),
    ('Locked first', 'locked_first'),
    ('Unlocked first', 'unlocked_first'),
    ('Highest points first', 'points_desc'),
)


def display_achievements(achievements: Sequence[A], visibility: str = 'all', order: str = 'original') -> list[A]:
    """Filter and order achievement data without mutating original/cache objects.

    A.status has one of Locked, Unlocked, Hardcore. Unlike naive string checks,
    Hardcore earns count as Unlocked. Sorting is stable on original order.
    """
    allowed_visibility = {key for _, key in VISIBILITY_OPTIONS}
    allowed_order = {key for _, key in ORDER_OPTIONS}
    if visibility not in allowed_visibility:
        raise ValueError('Unknown achievement filter')
    if order not in allowed_order:
        raise ValueError('Unknown achievement sort order')

    items = list(achievements)
    if visibility == 'locked':
        items = [achievement for achievement in items if achievement.status == 'Locked']
    elif visibility == 'unlocked':
        items = [achievement for achievement in items if achievement.status != 'Locked']
    elif visibility == 'hardcore':
        items = [achievement for achievement in items if achievement.status == 'Hardcore']

    if order == 'locked_first':
        items.sort(key=lambda a: 0 if a.status == 'Locked' else 1)
    elif order == 'unlocked_first':
        items.sort(key=lambda a: 0 if a.status != 'Locked' else 1)
    elif order == 'points_desc':
        items.sort(key=lambda a: -a.points)
    return items
