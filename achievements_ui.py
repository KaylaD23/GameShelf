"""RetroAchievements account progress viewer for Desktop and Big Picture.

Never uses emulator login tokens. All user data comes from the official read-only
RetroAchievements Web API; network work happens outside the GUI thread.
"""
from __future__ import annotations

from collections import deque
from functools import partial

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, QUrl, QSize
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QLabel, QPushButton,
    QLineEdit, QComboBox, QListWidget, QListWidgetItem, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QAbstractItemView, QProgressBar,
)

from achievements_api import (
    RetroAchievementsClient, AchievementsError, GameProgress, GameDetails,
    platform_options, platform_totals, badge_url, image_url, valid_username,
)
from ra_account import load_key, save_key, forget_key
from achievement_filters import VISIBILITY_OPTIONS, ORDER_OPTIONS, display_achievements

# Neutral, uniform grey for RA rows, regardless of the selected application theme.
# The light-grey selection is still visible for mouse/keyboard/controller navigation.
ACHIEVEMENT_ROWS_STYLE = """
QListWidget#raGamesList, QTableWidget#raAchievementTable {
    background-color: #30343b;
    alternate-background-color: #30343b;
    color: #f3f4f6;
    border: 1px solid #50555e;
}
QListWidget#raGamesList::item, QTableWidget#raAchievementTable::item {
    background-color: #30343b;
}
QListWidget#raGamesList::item:selected, QTableWidget#raAchievementTable::item:selected {
    background-color: #505862;
    color: #ffffff;
}
QTableWidget#raAchievementTable QHeaderView::section {
    background-color: #3a3e46;
    color: #f3f4f6;
    border: 1px solid #50555e;
}
"""


class TaskSignals(QObject):
    success = Signal(str, object, int)
    failure = Signal(str, str, int)
    progress = Signal(int, int, int)


class AchievementTask(QRunnable):
    def __init__(self, operation: str, username: str, key: str, game_id: int, generation: int):
        super().__init__()
        self.operation = operation
        self.username = username
        self.key = key
        self.game_id = game_id
        self.generation = generation
        self.signals = TaskSignals()

    def run(self):
        try:
            client = RetroAchievementsClient(self.username, self.key)
            if self.operation == 'completion':
                games = client.completion(lambda count, total:
                                          self.signals.progress.emit(count, total, self.generation))
                try:
                    catalog = client.systems()
                except AchievementsError:
                    # A systems catalogue outage must not hide actual unlocks.
                    catalog = []
                result = (games, catalog)
            else:
                result = client.game(self.game_id)
            self.signals.success.emit(self.operation, result, self.generation)
        except AchievementsError as exc:
            self.signals.failure.emit(self.operation, str(exc), self.generation)
        except Exception:
            # Do not print exceptions: raw HTTP errors can contain the secret query.
            self.signals.failure.emit(self.operation, 'Could not load RetroAchievements data.', self.generation)
        finally:
            self.key = ''


class AchievementsPanel(QWidget):
    """Full-page, native Qt achievements browser with a per-console selector."""
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.games: list[GameProgress] = []
        self.catalog = []
        self.details_cache: dict[int, GameDetails] = {}
        self._active_tasks = {}
        self._generation = 0
        self._detail_generation = 0
        self._loading = False
        self._requested_game = None
        self._visible_game_id = None
        self._loaded_account = None
        self._loaded_key_revision = None
        self._badge_cache: dict[str, QIcon] = {}
        self._badge_requests = deque()
        self._badge_inflight = set()
        self._net = QNetworkAccessManager(self)
        self._make_ui()

    def _make_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(12)
        header = QHBoxLayout()
        name = QLabel('🏆  RetroAchievements')
        name.setObjectName('headline')
        header.addWidget(name)
        header.addStretch()
        self.refresh_btn = QPushButton('↻  Sync achievements')
        self.refresh_btn.clicked.connect(self.sync)
        header.addWidget(self.refresh_btn)
        outer.addLayout(header)
        intro = QLabel('Your earned achievements and progress, grouped by platform. Read-only account viewer.')
        intro.setObjectName('muted')
        intro.setWordWrap(True)
        outer.addWidget(intro)

        account = QHBoxLayout()
        account.addWidget(QLabel('RA username'))
        self.username = QLineEdit()
        self.username.setPlaceholderText('RetroAchievements username')
        self.username.setText(str(self.settings.values.get('ra_username') or ''))
        self.username.setMinimumWidth(145)
        account.addWidget(self.username, 2)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText('Web API key (stored securely)')
        self.key.setToolTip('This is the separate RetroAchievements Web API key, not an emulator login token.')
        account.addWidget(self.key, 2)
        outer.addLayout(account)
        account_actions = QHBoxLayout()
        account_actions.addStretch(1)
        self.save_btn = QPushButton('Save account')
        self.save_btn.clicked.connect(self.save_account)
        account_actions.addWidget(self.save_btn)
        self.forget_btn = QPushButton('Forget key')
        self.forget_btn.clicked.connect(self.forget_account)
        account_actions.addWidget(self.forget_btn)
        outer.addLayout(account_actions)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel('Platform'))
        self.platform = QComboBox()
        self.platform.setMinimumWidth(200)
        self.platform.addItem('All platforms', 0)
        self.platform.currentIndexChanged.connect(self.apply_platform)
        filter_row.addWidget(self.platform)
        self.stats = QLabel('Connect an account to view your achievements.')
        self.stats.setObjectName('muted')
        filter_row.addWidget(self.stats, 1)
        self.web_btn = QPushButton('View on RetroAchievements')
        self.web_btn.clicked.connect(self.open_web)
        filter_row.addWidget(self.web_btn)
        outer.addLayout(filter_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.hide()
        outer.addWidget(self.progress)
        self.notice = QLabel('Enter your RetroAchievements username and Web API key, then Save account and Sync.')
        self.notice.setObjectName('muted')
        self.notice.setWordWrap(True)
        outer.addWidget(self.notice)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.games_list = QListWidget()
        self.games_list.setObjectName('raGamesList')
        self.games_list.setUniformItemSizes(True)
        self.games_list.setMinimumWidth(275)
        self.games_list.setAlternatingRowColors(False)
        self.games_list.currentItemChanged.connect(self.select_game)
        self.splitter.addWidget(self.games_list)

        details = QWidget()
        right = QVBoxLayout(details)
        right.setContentsMargins(10, 0, 0, 0)
        self.game_title = QLabel('Choose a game to see its achievements')
        self.game_title.setObjectName('section')
        self.game_title.setWordWrap(True)
        right.addWidget(self.game_title)
        self.game_progress = QLabel('')
        self.game_progress.setObjectName('muted')
        right.addWidget(self.game_progress)

        achievement_controls = QHBoxLayout()
        achievement_controls.addWidget(QLabel('Show'))
        self.achievement_visibility = QComboBox()
        self.achievement_visibility.setToolTip('Filter individual achievements by unlock status')
        for label, value in VISIBILITY_OPTIONS:
            self.achievement_visibility.addItem(label, value)
        saved_visibility = self.settings.values.get('ra_achievement_visibility', 'all')
        selected_visibility = self.achievement_visibility.findData(saved_visibility)
        self.achievement_visibility.setCurrentIndex(max(0, selected_visibility))
        achievement_controls.addWidget(self.achievement_visibility)
        achievement_controls.addWidget(QLabel('Sort'))
        self.achievement_order = QComboBox()
        self.achievement_order.setToolTip('Choose whether locked or unlocked achievements appear first')
        for label, value in ORDER_OPTIONS:
            self.achievement_order.addItem(label, value)
        saved_order = self.settings.values.get('ra_achievement_order', 'original')
        selected_order = self.achievement_order.findData(saved_order)
        self.achievement_order.setCurrentIndex(max(0, selected_order))
        achievement_controls.addWidget(self.achievement_order)
        achievement_controls.addStretch()
        right.addLayout(achievement_controls)
        self.achievement_visibility.currentIndexChanged.connect(self.change_achievement_display)
        self.achievement_order.currentIndexChanged.connect(self.change_achievement_display)

        self.achievements = QTableWidget(0, 4)
        self.achievements.setObjectName('raAchievementTable')
        self.achievements.setHorizontalHeaderLabels(['Achievement', 'Description', 'Points', 'Status / Earned'])
        self.achievements.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.achievements.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.achievements.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.achievements.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.achievements.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.achievements.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.achievements.setWordWrap(True)
        self.achievements.setAlternatingRowColors(False)
        # All achievement rows use the same neutral grey: never alternate purple.
        self.setStyleSheet(ACHIEVEMENT_ROWS_STYLE)
        right.addWidget(self.achievements, 1)
        self.splitter.addWidget(details)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        outer.addWidget(self.splitter, 1)
        self._update_key_hint()

    def _update_key_hint(self):
        self.key.setPlaceholderText('Key saved securely' if load_key() else 'Web API key (account settings)')

    def _restore_display_preferences(self):
        """Keep Desktop and Big Picture panels aligned to shared preferences."""
        changed = False
        for combo, setting, default in (
                (self.achievement_visibility, 'ra_achievement_visibility', 'all'),
                (self.achievement_order, 'ra_achievement_order', 'original')):
            target = combo.findData(self.settings.values.get(setting, default))
            if target < 0:
                target = 0
            if combo.currentIndex() != target:
                combo.blockSignals(True)
                combo.setCurrentIndex(target)
                combo.blockSignals(False)
                changed = True
        if changed:
            details = self.details_cache.get(self._requested_game)
            if details is not None:
                self.show_details(details)

    def activate(self):
        self._restore_display_preferences()
        configured_user = str(self.settings.values.get('ra_username') or '')
        if (self.username.text() != configured_user or
                (self._loaded_account and self._loaded_account != configured_user) or
                (self._loaded_key_revision is not None and
                 self._loaded_key_revision != self.settings.values.get('ra_key_revision', 0))):
            self.username.setText(configured_user)
            self.clear_data()
        self._update_key_hint()
        if not self.games and not self._loading and configured_user and load_key():
            self.sync()

    def save_account(self):
        try:
            user = valid_username(self.username.text())
            key_changed = bool(self.key.text().strip())
            if key_changed:
                save_key(self.key.text())
                self.key.clear()
            if not load_key():
                raise AchievementsError('Enter your Web API key to connect RetroAchievements.')
            previous = self.settings.values.get('ra_username', '')
            self.settings.values['ra_username'] = user
            if key_changed:
                self.settings.values['ra_key_revision'] = int(self.settings.values.get('ra_key_revision') or 0) + 1
            self.settings.save()
            if previous != user or key_changed:
                self.clear_data()
            self._update_key_hint()
            self.notice.setText('Account saved. Click Sync achievements to retrieve current progress.')
            return True
        except (AchievementsError, Exception) as exc:
            # Do not expose arbitrary exception strings from credential storage.
            if isinstance(exc, AchievementsError):
                message = str(exc)
            else:
                message = 'Unable to save the account. Check that Windows Credential Manager is available.'
            QMessageBox.warning(self, 'RetroAchievements', message)
            return False

    def forget_account(self):
        answer = QMessageBox.question(self, 'Forget RetroAchievements key',
             'Remove the stored Web API key from this Windows account? Existing achievements on the website are unaffected.',
             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            forget_key()
        except Exception:
            QMessageBox.warning(self, 'RetroAchievements', 'The secure key could not be removed.')
            return
        self.key.clear()
        self.settings.values['ra_key_revision'] = int(self.settings.values.get('ra_key_revision') or 0) + 1
        self.settings.save()
        self.clear_data()
        self._update_key_hint()
        self.notice.setText('Web API key removed. Enter a new key to reconnect.')

    def clear_data(self):
        self._generation += 1
        self._detail_generation += 1
        self._loading = False
        self.games.clear()
        self.catalog.clear()
        self.details_cache.clear()
        self.games_list.clear()
        self.achievements.setRowCount(0)
        self.game_title.setText('Choose a game to see its achievements')
        self.game_progress.clear()
        self._visible_game_id = None
        self._loaded_account = None
        self._loaded_key_revision = None
        self._badge_requests.clear()
        self.progress.hide()
        self.refresh_btn.setEnabled(True)
        self.platform.blockSignals(True)
        self.platform.clear()
        self.platform.addItem('All platforms', 0)
        self.platform.blockSignals(False)
        self.stats.setText('No achievement data loaded.')

    def _start(self, operation: str, game_id: int, generation: int):
        try:
            user = valid_username(self.settings.values.get('ra_username', ''))
            key = load_key()
            if not key:
                raise AchievementsError('Save your RetroAchievements Web API key first.')
            task = AchievementTask(operation, user, key, game_id, generation)
        except AchievementsError as exc:
            self.notice.setText(str(exc))
            return False
        self._active_tasks[id(task)] = task
        task.signals.success.connect(self._finished)
        task.signals.failure.connect(self._failed)
        task.signals.progress.connect(self._progressed)
        # Clean up only after a result arrives, never while the worker is running.
        task.signals.success.connect(lambda *_args, ident=id(task): self._active_tasks.pop(ident, None))
        task.signals.failure.connect(lambda *_args, ident=id(task): self._active_tasks.pop(ident, None))
        QThreadPool.globalInstance().start(task)
        return True

    def sync(self):
        if self._loading:
            return
        if self.key.text().strip() or self.username.text().strip() != self.settings.values.get('ra_username', ''):
            if not self.save_account():
                return
        self._generation += 1
        self._detail_generation += 1
        self._loading = True
        self.refresh_btn.setEnabled(False)
        self.notice.setText('Syncing RetroAchievements progress…')
        self.progress.setRange(0, 0)
        self.progress.show()
        if not self._start('completion', 0, self._generation):
            self._loading = False
            self.refresh_btn.setEnabled(True)
            self.progress.hide()

    def _progressed(self, count: int, total: int, generation: int):
        if generation != self._generation:
            return
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(min(count, total))
        self.notice.setText(f'Loading games: {count} of {total}…')

    def _finished(self, operation: str, result: object, generation: int):
        if operation == 'completion':
            if generation != self._generation:
                return
            self._loading = False
            self.refresh_btn.setEnabled(True)
            self.progress.hide()
            self.games, self.catalog = result
            self.games = list(self.games)
            self._loaded_account = str(self.settings.values.get('ra_username') or '')
            self._loaded_key_revision = self.settings.values.get('ra_key_revision', 0)
            self.details_cache.clear()
            self._populate_platforms()
            self.apply_platform()
            self.notice.setText(f'Loaded {len(self.games)} games from RetroAchievements. Select a game for individual achievements.' if self.games
                                else 'No achievement progress was reported for this account.')
            return
        if generation != self._detail_generation or not isinstance(result, GameDetails):
            return
        if result.game_id != self._requested_game:
            return
        self.details_cache[result.game_id] = result
        self.show_details(result)

    def _failed(self, operation: str, message: str, generation: int):
        if operation == 'completion':
            if generation != self._generation:
                return
            self._loading = False
            self.refresh_btn.setEnabled(True)
            self.progress.hide()
            self.notice.setText(message + ' The previous loaded results, if any, remain visible.')
        elif generation == self._detail_generation:
            self.game_progress.setText(message)

    def _populate_platforms(self):
        chosen = self.platform.currentData()
        self.platform.blockSignals(True)
        self.platform.clear()
        self.platform.addItem('All platforms', 0)
        for name, console_id in platform_options(self.games, self.catalog):
            self.platform.addItem(name, console_id)
        index = self.platform.findData(chosen)
        if index < 0:
            index = self.platform.findData(self.settings.values.get('ra_platform', 0))
        self.platform.setCurrentIndex(max(0, index))
        self.platform.blockSignals(False)

    def apply_platform(self, _index=None):
        selected = self.platform.currentData() or 0
        self.settings.values['ra_platform'] = selected
        self.settings.save()
        items = [game for game in self.games if not selected or game.console_id == selected]
        self.games_list.blockSignals(True)
        self.games_list.clear()
        for game in items:
            summary = (f'{game.unlocked}/{game.possible}  ·  {game.hardcore} hardcore' if game.possible else 'No achievements in set')
            item = QListWidgetItem(f'{game.title}\n{summary}')
            item.setData(Qt.ItemDataRole.UserRole, game.id)
            item.setSizeHint(QSize(0, 56))
            item.setToolTip(f'{game.console_name} · {game.title} · {summary}')
            self.games_list.addItem(item)
        self.games_list.blockSignals(False)
        earned, hardcore, possible = platform_totals(items)
        self.stats.setText(f'{len(items)} games  ·  {earned}/{possible} unlocked  ·  {hardcore} hardcore')
        if items:
            self.games_list.setCurrentRow(0)
        else:
            self.achievements.setRowCount(0)
            self.game_title.setText('No games found for this platform')
            self.game_progress.clear()
            self._requested_game = None
            self._visible_game_id = None

    def select_game(self, current, _previous=None):
        if current is None:
            return
        game_id = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(game_id, int):
            return
        game = next((game for game in self.games if game.id == game_id), None)
        if game is None:
            return
        self._detail_generation += 1
        self._requested_game = game_id
        self._visible_game_id = game_id
        self._badge_requests.clear()
        self.game_title.setText(game.title)
        self.game_progress.setText(f'{game.console_name}  ·  {game.unlocked}/{game.possible} unlocked  ·  {game.hardcore} hardcore')
        self.achievements.setRowCount(0)
        if game_id in self.details_cache:
            self.show_details(self.details_cache[game_id])
        else:
            self.game_progress.setText('Loading individual achievements…')
            self._start('game', game_id, self._detail_generation)

    def change_achievement_display(self, _index=None):
        self.settings.values['ra_achievement_visibility'] = self.achievement_visibility.currentData() or 'all'
        self.settings.values['ra_achievement_order'] = self.achievement_order.currentData() or 'original'
        self.settings.save()
        # Filter already-loaded details locally; never refetch when changing order.
        details = self.details_cache.get(self._requested_game)
        if details is not None:
            self.show_details(details)

    def cycle_achievement_visibility(self, step: int = 1):
        if self.achievement_visibility.count():
            self.achievement_visibility.setCurrentIndex(
                (self.achievement_visibility.currentIndex() + step) % self.achievement_visibility.count())

    def cycle_achievement_order(self, step: int = 1):
        if self.achievement_order.count():
            self.achievement_order.setCurrentIndex(
                (self.achievement_order.currentIndex() + step) % self.achievement_order.count())

    def show_details(self, details: GameDetails):
        if details.game_id != self._requested_game:
            return
        self.game_title.setText(details.title)
        visible = display_achievements(details.achievements,
            self.achievement_visibility.currentData() or 'all',
            self.achievement_order.currentData() or 'original')
        self.game_progress.setText(
            f'{details.unlocked} unlocked  ·  {details.hardcore} hardcore  ·  '
            f'Showing {len(visible)} of {len(details.achievements)} achievements')
        self.achievements.setRowCount(len(visible))
        self._badge_requests.clear()
        for row, achievement in enumerate(visible):
            title = QTableWidgetItem(achievement.title)
            title.setData(Qt.ItemDataRole.UserRole, achievement.id)
            title.setToolTip(achievement.description)
            status = achievement.status
            if status == 'Hardcore':
                title.setForeground(Qt.GlobalColor.green)
            elif status == 'Unlocked':
                title.setForeground(Qt.GlobalColor.cyan)
            self.achievements.setItem(row, 0, title)
            self.achievements.setItem(row, 1, QTableWidgetItem(achievement.description))
            self.achievements.setItem(row, 2, QTableWidgetItem(str(achievement.points)))
            self.achievements.setItem(row, 3, QTableWidgetItem(status + (f' · {achievement.earned_date}' if achievement.earned_date else '')))
            url = badge_url(achievement.badge, earned=status!='Locked')
            if url:
                if url in self._badge_cache:
                    title.setIcon(self._badge_cache[url])
                elif row < 48:
                    self._badge_requests.append((details.game_id, achievement.id, url))
        # Show full multi-line descriptions instead of cutting them off.
        self.achievements.resizeRowsToContents()
        self._pump_badges()

    def _pump_badges(self):
        while self._badge_requests and len(self._badge_inflight) < 4:
            game_id, achievement_id, url = self._badge_requests.popleft()
            if game_id != self._visible_game_id:
                continue
            req = QNetworkRequest(QUrl(url))
            req.setTransferTimeout(9000)
            reply = self._net.get(req)
            self._badge_inflight.add(reply)
            reply.finished.connect(partial(self._badge_finished, reply, game_id, achievement_id, url))

    def _badge_finished(self, reply, game_id, achievement_id, url):
        self._badge_inflight.discard(reply)
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                raw = bytes(reply.readAll())
                if len(raw) <= 300_000:
                    pix = QPixmap()
                    if pix.loadFromData(raw):
                        icon = QIcon(pix)
                        self._badge_cache[url] = icon
                        if game_id == self._visible_game_id:
                            for row in range(self.achievements.rowCount()):
                                item = self.achievements.item(row, 0)
                                if item and item.data(Qt.ItemDataRole.UserRole) == achievement_id:
                                    item.setIcon(icon)
                                    break
        finally:
            reply.deleteLater()
            self._pump_badges()

    def open_web(self):
        user = self.settings.values.get('ra_username', '')
        if not user:
            url = 'https://retroachievements.org/'
        else:
            from urllib.parse import quote
            url = 'https://retroachievements.org/user/' + quote(user, safe='')
        QDesktopServices.openUrl(QUrl(url))

    def cycle_platform(self, step: int):
        if self.platform.count():
            self.platform.setCurrentIndex((self.platform.currentIndex() + step) % self.platform.count())

    def move_game(self, step: int):
        if self.games_list.count():
            self.games_list.setCurrentRow(max(0, min(self.games_list.count()-1,
                                    self.games_list.currentRow() + step)))
