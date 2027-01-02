"""The Dashboard: the central management and learning hub.

The window groups everything that is not part of the small translation window
in one place, reachable from a modern sidebar:

* **Genel Bakış** – learning progress and translation statistics.
* **Sözlük** – the saved vocabulary (the embedded dictionary).
* **Kelime Çalışmaları** – spaced-repetition review sessions.
* **Ayarlar** – all application settings.

Every visual style is addressed by object name so a theme change is applied by
re-setting a single stylesheet (see :func:`ui_components.dashboard_qss`).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core import APP_NAME, APP_VERSION
from database import utcnow, local_day_bounds
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from dictionary import DictionaryWindow
from learning import ReviewWindow
from settings import SettingsPanel
from ui_components import (
    CardGridLayout,
    DeckPreviewCard,
    NavButton,
    PageHeader,
    StatCard,
    dashboard_qss,
    window_qss,
)


class DashboardWindow(QWidget):
    """Sidebar-based window that hosts the overview, dictionary, learning and
    settings pages."""

    def __init__(self, app) -> None:
        super().__init__()
        self.app = app
        self.database = app.database
        self.language_manager = app.language_manager
        self.loc = app.localization_manager
        self.theme_manager = app.theme_manager
        self.colors = self.theme_manager.colors

        self.setWindowTitle(self.loc.get("DASHBOARD_TITLE"))
        self.setWindowIcon(app.windowIcon())
        self.resize(1040, 700)
        self.setMinimumSize(880, 560)

        self._nav_buttons: dict[str, NavButton] = {}
        self._pages: dict[str, QWidget] = {}

        self._build_ui()
        self.apply_theme()
        self.show_page("overview")
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(60000)
        self.refresh_timer.timeout.connect(self._refresh_visible)
        self.refresh_timer.start()

    def _refresh_visible(self) -> None:
        if self.isVisible():
            if self.stack.currentWidget() is self._pages["overview"]:
                self._refresh_overview()
            elif self.stack.currentWidget() is self._pages["learning"]:
                self._refresh_learning()

    # ------------------------------------------------------------------ #
    # Shell
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        root.addWidget(self._build_content(), 1)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 22, 18, 18)
        layout.setSpacing(6)

        title = QLabel(APP_NAME)
        title.setObjectName("SidebarTitle")
        tagline = QLabel(self.loc.get("DASHBOARD_TAGLINE"))
        tagline.setObjectName("SidebarTagline")
        tagline.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(tagline)
        layout.addSpacing(12)

        layout.addWidget(self._section_label("NAV_MENU"))
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        for key, label_key in (
            ("overview", "NAV_OVERVIEW"),
            ("dictionary", "NAV_DICTIONARY"),
            ("learning", "NAV_LEARNING"),
        ):
            layout.addWidget(self._nav_button(key, label_key))

        layout.addSpacing(12)
        layout.addWidget(self._section_label("NAV_SYSTEM"))
        layout.addWidget(self._nav_button("settings", "NAV_SETTINGS"))

        layout.addStretch()
        version = QLabel(f"{APP_NAME} · v{APP_VERSION}")
        version.setObjectName("SidebarVersion")
        layout.addWidget(version)
        return sidebar

    def _nav_button(self, key: str, label_key: str) -> NavButton:
        button = NavButton(self.loc.get(label_key))
        button.clicked.connect(lambda _=False, k=key: self.show_page(k))
        self._nav_group.addButton(button)
        self._nav_buttons[key] = button
        return button

    def _build_content(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(18)

        self.stack = QStackedWidget()
        self._pages["overview"] = self._build_overview_page()
        self._pages["dictionary"] = self._build_dictionary_page()
        self._pages["learning"] = self._build_learning_page()
        self._pages["settings"] = self._build_settings_page()
        for page in self._pages.values():
            self.stack.addWidget(page)

        layout.addWidget(self.stack, 1)
        return content

    # ------------------------------------------------------------------ #
    # Overview page
    # ------------------------------------------------------------------ #

    def _build_overview_page(self) -> QWidget:
        page, layout = self._scroll_page()
        header_row = QHBoxLayout()
        header_row.addWidget(PageHeader(self.loc.get("OVERVIEW_TITLE"),
                                        self.loc.get("OVERVIEW_SUBTITLE")), 1)
        self.period_combo = QComboBox()
        for key in ("PERIOD_TODAY", "PERIOD_WEEK", "PERIOD_MONTH", "PERIOD_QUARTER", "PERIOD_ALL"):
            self.period_combo.addItem(self.loc.get(key), key)
        self.period_combo.setCurrentIndex(1)
        header_row.addWidget(self.period_combo, alignment=Qt.AlignTop)
        layout.addLayout(header_row)

        daily = QFrame()
        daily.setObjectName("DashboardHero")
        daily_layout = QVBoxLayout(daily)
        daily_layout.setContentsMargins(20, 18, 20, 18)
        daily_layout.setSpacing(10)
        daily_layout.addWidget(self._heading("DASH_DAILY"))
        self.daily_caption = QLabel()
        self.daily_caption.setObjectName("Caption")
        daily_layout.addWidget(self.daily_caption)
        self.daily_progress = QProgressBar()
        self.daily_progress.setObjectName("StatProgress")
        self.daily_progress.setTextVisible(False)
        daily_layout.addWidget(self.daily_progress)
        self.daily_button = QPushButton(self.loc.get("DASH_START"))
        self.daily_button.setObjectName("PrimaryAction")
        self.daily_button.clicked.connect(self._start_daily)
        daily_layout.addWidget(self.daily_button, alignment=Qt.AlignLeft)
        layout.addWidget(daily)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.stat_cards = {}
        for col, (key, label) in enumerate((("total", "DASH_TOTAL"), ("added", "DASH_ADDED"),
                                            ("streak", "DASH_STREAK"))):
            card = StatCard(self.loc.get(label))
            self.stat_cards[key] = card
            grid.addWidget(card, 0, col)
        layout.addLayout(grid)
        layout.addWidget(self._heading("DASH_ACTIVITY"))
        detail = QGridLayout()
        detail.setSpacing(12)
        self.usage_cards = {}
        for col, (key, label) in enumerate((("reviews", "STAT_REVIEWS"), ("accuracy", "DASH_ACCURACY"))):
            card = StatCard(self.loc.get(label))
            self.usage_cards[key] = card
            detail.addWidget(card, 0, col)
        layout.addLayout(detail)
        layout.addStretch()
        self.period_combo.currentIndexChanged.connect(self._refresh_overview)
        return page

    def _refresh_overview(self, *_args) -> None:
        now = datetime.now(timezone.utc)
        local = now.astimezone()
        day = local.date()
        today_start, today_end = local_day_bounds(day)
        period = self.period_combo.currentData()
        if period == "PERIOD_TODAY":
            start = today_start
        elif period == "PERIOD_WEEK":
            start = local_day_bounds(day - timedelta(days=day.weekday()))[0]
        elif period == "PERIOD_MONTH":
            start = local_day_bounds(day.replace(day=1))[0]
        elif period == "PERIOD_QUARTER":
            month_index = day.year * 12 + day.month - 1 - 3
            year, month = month_index // 12, month_index % 12 + 1
            start = local_day_bounds(day.replace(year=year, month=month,
                                                 day=min(day.day, monthrange(year, month)[1])))[0]
        else:
            start = None
        stats = self.database.dashboard_stats(start, today_end, today_start, today_end, now.isoformat())
        self.stat_cards["total"].set_value(str(stats["total"]))
        self.stat_cards["added"].set_value(str(stats["added"]))
        self.stat_cards["streak"].set_value(self.loc.get("DASH_DAYS", days=stats["streak"]))
        self.usage_cards["reviews"].set_value(str(stats["reviews"]))
        accuracy = stats["accuracy"]
        self.usage_cards["accuracy"].set_value(
            self.loc.get("PERCENT", value=f"{accuracy:.0f}") if accuracy is not None else "—")
        done, remaining = stats["done"], stats["due"]
        total = done + remaining
        self.daily_caption.setText(
            self.loc.get("DASH_DAILY_PROGRESS", done=done, total=total, remaining=remaining)
            if remaining else self.loc.get("DASH_DAILY_DONE"))
        self.daily_progress.setRange(0, max(1, total))
        self.daily_progress.setValue(done if remaining else max(1, total))
        self.daily_button.setEnabled(stats["ready"] > 0)
        self.daily_button.setToolTip(self.loc.get("DASH_WAIT") if remaining and not stats["ready"] else "")

    def _start_daily(self) -> None:
        window = ReviewWindow(self, self.database, self.language_manager, self.loc,
                              self.theme_manager.colors, None, None,
                              settings_manager=self.app.settings_manager)
        window.exec()
        self._refresh_overview()

    # ------------------------------------------------------------------ #
    # Dictionary page
    # ------------------------------------------------------------------ #

    def _build_dictionary_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(PageHeader(
            self.loc.get("NAV_DICTIONARY"), self.loc.get("DICTIONARY_PAGE_SUBTITLE")
        ))
        self.dictionary_page = DictionaryWindow(self.app, embedded=True)
        layout.addWidget(self.dictionary_page, 1)
        return page

    # ------------------------------------------------------------------ #
    # Learning page
    # ------------------------------------------------------------------ #

    def _build_learning_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(PageHeader(
            self.loc.get("LEARNING_PANEL_TITLE"), self.loc.get("LEARNING_PANEL_SUBTITLE")
        ))

        # Setup bar: the language pair to study, the due/new hint and the action
        # that opens a session, all on one line above the preview.
        pair_row = QHBoxLayout()
        pair_row.setSpacing(10)
        pair_row.addWidget(self._caption(self.loc.get("LEARNING_PAIR_LABEL")))
        self.learning_source_combo = QComboBox()
        self.learning_target_combo = QComboBox()
        pair_row.addWidget(self.learning_source_combo)
        arrow = QLabel("→")
        arrow.setObjectName("Muted")
        pair_row.addWidget(arrow)
        pair_row.addWidget(self.learning_target_combo)
        pair_row.addSpacing(12)
        self.learning_hint = QLabel("")
        self.learning_hint.setObjectName("Muted")
        pair_row.addWidget(self.learning_hint, 1)
        self.learning_start_button = QPushButton(self.loc.get("LEARNING_START_SESSION"))
        self.learning_start_button.setObjectName("PrimaryAction")
        self.learning_start_button.setCursor(Qt.PointingHandCursor)
        self.learning_start_button.setMinimumHeight(36)
        self.learning_start_button.clicked.connect(self._start_learning)
        pair_row.addWidget(self.learning_start_button)
        layout.addLayout(pair_row)

        # Deck preview: a header with the live card count above a scrollable,
        # equal-column grid of preview tiles.
        head_row = QHBoxLayout()
        preview_title = QLabel(self.loc.get("LEARNING_DECK_PREVIEW"))
        preview_title.setObjectName("SectionHeading")
        self.learning_count = QLabel("")
        self.learning_count.setObjectName("Muted")
        head_row.addWidget(preview_title)
        head_row.addStretch(1)
        head_row.addWidget(self.learning_count)
        layout.addLayout(head_row)

        self.learning_scroll = QScrollArea()
        self.learning_scroll.setWidgetResizable(True)
        self.learning_scroll.setFrameShape(QFrame.NoFrame)
        self.learning_scroll.viewport().setAutoFillBackground(False)
        self.learning_content = QWidget()
        self.learning_content.setAutoFillBackground(False)
        self.learning_flow = CardGridLayout(self.learning_content, min_item_width=250,
                                            h_spacing=14, v_spacing=14)
        self.learning_scroll.setWidget(self.learning_content)
        layout.addWidget(self.learning_scroll, 1)

        self.learning_status = QLabel("")
        self.learning_status.setObjectName("Muted")
        self.learning_status.setWordWrap(True)
        layout.addWidget(self.learning_status)

        self._populate_learning_combos()
        self.learning_source_combo.currentIndexChanged.connect(self._refresh_learning)
        self.learning_target_combo.currentIndexChanged.connect(self._refresh_learning)
        return page

    def _populate_learning_combos(self) -> None:
        settings = self.app.settings_manager
        for combo, favorites_key, current_key in (
            (self.learning_source_combo, "source_favorite_languages", "current_source_lang"),
            (self.learning_target_combo, "target_favorite_languages", "current_target_lang"),
        ):
            combo.blockSignals(True)
            combo.clear()
            for lang_key in settings.get(favorites_key, []):
                if self.language_manager.exists(lang_key):
                    combo.addItem(self.language_manager.name(lang_key), lang_key)
            index = combo.findData(settings.get(current_key))
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.blockSignals(False)

    def _status_names(self) -> dict:
        return {
            "new": self.loc.get("STATUS_NEW"),
            "to learn": self.loc.get("STATUS_TO_LEARN"),
            "reviewing": self.loc.get("STATUS_REVIEWING"),
            "learning": self.loc.get("STATUS_LEARNING"),
            "mastered": self.loc.get("STATUS_MASTERED"),
            "ignored": self.loc.get("STATUS_IGNORED"),
        }

    def _preview_due(self, word: dict) -> tuple[str, str]:
        """(badge text, tint key) for a word's SM-2 schedule, as on the tiles."""
        if not int(word.get("review_count") or 0):
            return self.loc.get("LEARNING_NEW_BADGE"), "new"
        next_review = word.get("next_review")
        days = 0
        if next_review:
            try:
                due = datetime.fromisoformat(next_review)
                if due.tzinfo is None:
                    due = due.replace(tzinfo=timezone.utc)
                days = (due.astimezone().date() - datetime.now(timezone.utc).astimezone().date()).days
            except Exception:
                days = 0
        if days <= 0:
            return self.loc.get("DUE_TODAY"), "due"
        return self.loc.get("LEARNING_DUE_IN_DAYS", n=days), "later"

    def _clear_learning_grid(self) -> None:
        while self.learning_flow.count():
            item = self.learning_flow.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _speak_word(self, word: dict) -> None:
        try:
            from services import speak_word
            speak_word(word.get("text", ""), word.get("source_lang", ""),
                       self.language_manager, self.app.settings_manager)
        except Exception:
            pass

    def _refresh_learning(self, *_args) -> None:
        source = self.learning_source_combo.currentData()
        target = self.learning_target_combo.currentData()
        if not source or not target:
            return
        self._clear_learning_grid()
        words = self.database.review_queue(source, target, utcnow())
        total = self.database.count_words(source, target)
        status_names = self._status_names()
        for word in words:
            due_text, due_key = self._preview_due(word)
            card = DeckPreviewCard(word, self.colors, speak_cb=self._speak_word,
                                   due_text=due_text, due_key=due_key,
                                   status_names=status_names)
            card.clicked.connect(self._start_learning)
            self.learning_flow.addWidget(card)
        self.learning_count.setText(
            self.loc.get("LEARNING_CARDS_COUNT", n=len(words)) if words else "")
        self.learning_scroll.setVisible(bool(words))
        self.learning_start_button.setEnabled(bool(words))
        if words:
            self.learning_hint.setText(self.loc.get("LEARNING_SESSION_HINT"))
            self.learning_status.setText("")
        else:
            self.learning_hint.setText("")
            self.learning_status.setText(
                self.loc.get("LEARNING_NO_DUE") if total
                else self.loc.get("LEARNING_EMPTY_TEXT")
            )

    def _start_learning(self) -> None:
        source = self.learning_source_combo.currentData()
        target = self.learning_target_combo.currentData()
        if not source or not target:
            return
        window = ReviewWindow(
            self, self.database, self.language_manager, self.loc,
            self.theme_manager.colors, source, target,
            settings_manager=self.app.settings_manager,
        )
        window.exec()
        self._refresh_learning()
        self._refresh_overview()

    # ------------------------------------------------------------------ #
    # Settings page
    # ------------------------------------------------------------------ #

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.settings_panel = SettingsPanel(self.app)
        self.settings_panel.settings_saved.connect(self._on_settings_saved)
        layout.addWidget(self.settings_panel)
        return page

    def _on_settings_saved(self, settings: dict) -> None:
        self.app.apply_settings(settings)

    # ------------------------------------------------------------------ #
    # Navigation & theming
    # ------------------------------------------------------------------ #

    def show_page(self, key: str) -> None:
        if key not in self._pages:
            key = "overview"
        self.stack.setCurrentWidget(self._pages[key])
        button = self._nav_buttons.get(key)
        if button is not None and not button.isChecked():
            button.setChecked(True)
        self._refresh_page(key)

    def _refresh_page(self, key: str) -> None:
        if key == "overview":
            self._refresh_overview()
        elif key == "learning":
            self._refresh_learning()
        elif key == "dictionary":
            self.dictionary_page.reload()

    def apply_theme(self) -> None:
        self.colors = self.theme_manager.colors
        self.setStyleSheet(window_qss(self.colors) + dashboard_qss(self.colors))

    # ------------------------------------------------------------------ #
    # Small helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _scroll_page() -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        scroll.setWidget(inner)
        return scroll, layout

    def _heading(self, key: str) -> QLabel:
        label = QLabel(self.loc.get(key))
        label.setObjectName("SectionHeading")
        return label

    def _section_label(self, key: str) -> QLabel:
        label = QLabel(self.loc.get(key))
        label.setObjectName("SidebarSection")
        return label

    @staticmethod
    def _caption(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Caption")
        return label
