"""Achievement sorting/filtering and neutral-grey styling regressions."""
from __future__ import annotations

import ast
from pathlib import Path
import pytest

from achievements_api import Achievement, GameDetails
from achievement_filters import display_achievements, VISIBILITY_OPTIONS, ORDER_OPTIONS

ROOT = Path(__file__).resolve().parents[1]
UI = (ROOT / 'achievements_ui.py').read_text(encoding='utf-8')
MAIN = (ROOT / 'main.py').read_text(encoding='utf-8')


def achievements():
    return [
        Achievement(100,'Locked A', 'Hidden',3,'','','', 10),
        Achievement(101,'Unlocked', 'Earned',15,'2026-02-03','','', 20),
        Achievement(102,'Locked B', 'Hidden',9,'','','', 30),
        Achievement(103,'Hardcore', 'Earned HC',25,'2026-02-01','2026-02-02','', 40),
        Achievement(104,'Unlocked 2', 'Earned',7,'2026-02-05','','', 50),
    ]


def test_visibility_filters_correctly_count_hardcore_as_unlocked():
    source = achievements()
    assert [a.id for a in display_achievements(source, 'all')]==[100,101,102,103,104]
    assert [a.id for a in display_achievements(source, 'locked')]==[100,102]
    assert [a.id for a in display_achievements(source, 'unlocked')]==[101,103,104]
    assert [a.id for a in display_achievements(source, 'hardcore')]==[103]
    assert len(source)==5 and source[0].status=='Locked'


def test_sort_is_stable_and_never_mutates_cache():
    source=achievements()
    assert [a.id for a in display_achievements(source, 'all','locked_first')]==[100,102,101,103,104]
    assert [a.id for a in display_achievements(source, 'all','unlocked_first')]==[101,103,104,100,102]
    assert [a.id for a in display_achievements(source, 'all','points_desc')]==[103,101,102,104,100]
    assert [a.id for a in display_achievements(source, 'unlocked','points_desc')]==[103,101,104]
    assert [a.id for a in source]==[100,101,102,103,104]


@pytest.mark.parametrize('visibility,order', [
    ('broken','original'),('all','broken'),('', 'original'),('all', ''),
])
def test_reject_invalid_options(visibility,order):
    with pytest.raises(ValueError):display_achievements(achievements(),visibility,order)


def test_filter_options_for_ui_are_unique_and_intuitive():
    assert {key for _, key in VISIBILITY_OPTIONS}=={'all','locked','unlocked','hardcore'}
    assert {key for _, key in ORDER_OPTIONS}=={'original','locked_first','unlocked_first','points_desc'}


def test_grey_rows_do_not_alternate_and_selection_is_still_visible():
    assert 'self.games_list.setAlternatingRowColors(False)' in UI
    assert 'self.achievements.setAlternatingRowColors(False)' in UI
    assert 'setAlternatingRowColors(True)' not in UI
    assert 'background-color: #30343b' in UI
    assert 'alternate-background-color: #30343b' in UI
    assert 'background-color: #505862' in UI
    assert 'self.setStyleSheet(ACHIEVEMENT_ROWS_STYLE)' in UI
    assert "self.games_list.setObjectName('raGamesList')" in UI
    assert "self.achievements.setObjectName('raAchievementTable')" in UI
    assert '::item:selected' in UI


def test_preferences_persist_and_repaint_locally_for_both_panels():
    assert "self.settings.values['ra_achievement_visibility']" in UI
    assert "self.settings.values['ra_achievement_order']" in UI
    assert 'self.details_cache.get(self._requested_game)' in UI
    assert 'self.show_details(details)' in UI
    assert "self.achievement_visibility.currentIndexChanged.connect(self.change_achievement_display)" in UI
    assert "self.achievement_order.currentIndexChanged.connect(self.change_achievement_display)" in UI
    assert 'self._restore_display_preferences()' in UI
    assert MAIN.count('AchievementsPanel(self.settings,') >= 2


def test_big_picture_can_toggle_status_and_sort_with_controller():
    assert 'self.big_achievements_panel.cycle_achievement_visibility()' in MAIN
    assert 'self.big_achievements_panel.cycle_achievement_order()' in MAIN
    assert 'if self.sessions:' in MAIN
    assert 'X / □   Show' in MAIN
    assert 'Y / △   Sort' in MAIN


def test_release_files_track_new_filter_and_readme():
    from version_info import APP_VERSION
    assert APP_VERSION == '0.9.40'
    assert (ROOT/'VERSION.txt').read_text().strip() == APP_VERSION
    updater=(ROOT.parent/'update_existing_gameshelf.py').read_text()
    assert 'RELEASE = "0.9.40"' in updater
    assert '"achievement_filters.py"' in updater
    assert '"CHANGELOG.md"' in updater
    assert 'v0.9.36' in (ROOT/'CHANGELOG.md').read_text(encoding='utf-8')
    assert 'v0.9.36' in (ROOT/'CHANGELOG.md').read_text()
