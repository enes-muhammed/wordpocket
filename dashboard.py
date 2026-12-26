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

from PySide6.QtCore import Qt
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
from database import utcnow
from dictionary import DictionaryWindow
from learning import ReviewWindow
from settings import SettingsPanel
from ui_components import (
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
        layout.addWidget(PageHeader(
            self.loc.get("OVERVIEW_TITLE"), self.loc.get("OVERVIEW_SUBTITLE")
        ))

        self.overview_empty = QLabel(self.loc.get("OVERVIEW_EMPTY"))
        self.overview_empty.setObjectName("Muted")
        self.overview_empty.setWordWrap(True)
        layout.addWidget(self.overview_empty)

        layout.addWidget(self._heading("OVERVIEW_STATS_TITLE"))
        stats_grid = QGridLayout()
        stats_grid.setSpacing(14)
        self.stat_cards: dict[str, StatCard] = {}
        for index, (key, label_key) in enumerate((
            ("total", "STAT_TOTAL"),
            ("due", "STAT_DUE"),
            ("mastered", "STAT_MASTERED"),
            ("learning", "STAT_LEARNING"),
        )):
            card = StatCard(self.loc.get(label_key))
            self.stat_cards[key] = card
            stats_grid.addWidget(card, 0, index)
        layout.addLayout(stats_grid)

        layout.addWidget(self._heading("OVERVIEW_PROGRESS_TITLE"))
        progress_panel = QFrame()
        progress_panel.setObjectName("CardPanel")
        progress_layout = QVBoxLayout(progress_panel)
        progress_layout.setContentsMargins(18, 16, 18, 16)
        progress_layout.setSpacing(10)
        self.progress_caption = QLabel()
        self.progress_caption.setObjectName("Caption")
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("StatProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        progress_layout.addWidget(self.progress_caption)
        progress_layout.addWidget(self.progress_bar)
        layout.addWidget(progress_panel)

        layout.addWidget(self._heading("OVERVIEW_USAGE_TITLE"))
        usage_grid = QGridLayout()
        usage_grid.setSpacing(14)
        self.usage_cards: dict[str, StatCard] = {}
        for index, (key, label_key) in enumerate((
            ("reviews", "STAT_REVIEWS"),
            ("accuracy", "STAT_ACCURACY"),
            ("pair", "OVERVIEW_PAIR_LABEL"),
            ("pairs", "OVERVIEW_PAIRS_USED"),
        )):
            card = StatCard(self.loc.get(label_key))
            self.usage_cards[key] = card
            usage_grid.addWidget(card, 0, index)
        layout.addLayout(usage_grid)

        layout.addStretch()
        return page

    def _refresh_overview(self) -> None:
        stats = self._gather_stats()
        loc = self.loc
        self.overview_empty.setVisible(stats["total"] == 0)

        self.stat_cards["total"].set_value(str(stats["total"]))
        self.stat_cards["due"].set_value(str(stats["due"]))
        self.stat_cards["mastered"].set_value(str(stats["mastered"]))
        self.stat_cards["learning"].set_value(str(stats["learning"]))

        self.usage_cards["reviews"].set_value(str(stats["reviews"]))
        self.usage_cards["accuracy"].set_value(
            loc.get("PERCENT", value=f"{stats['accuracy']:.0f}")
        )
        source = self.app.settings_manager.get("current_source_lang", "ENG")
        target = self.app.settings_manager.get("current_target_lang", "TUR")
        self.usage_cards["pair"].set_value(f"{source} → {target}")
        self.usage_cards["pairs"].set_value(str(stats["pairs"]))

        total = stats["total"]
        mastered = stats["mastered"]
        self.progress_bar.setValue(int(round(mastered / total * 100)) if total else 0)
        if total:
            self.progress_caption.setText(
                loc.get("OVERVIEW_PROGRESS_CAPTION", mastered=mastered, total=total)
            )
        else:
            self.progress_caption.setText(loc.get("OVERVIEW_PROGRESS_EMPTY"))

    def _gather_stats(self) -> dict:
        """Aggregate the statistics of every language pair."""
        now = utcnow()
        pairs = self.database.language_pairs()
        aggregate = {"total": 0, "due": 0, "reviews": 0,
                     "mastered": 0, "learning": 0, "review": 0}
        good = 0.0
        for source, target in pairs:
            pair_stats = self.database.stats(source, target, now)
            for key in aggregate:
                aggregate[key] += pair_stats[key]
            good += pair_stats["accuracy"] * pair_stats["reviews"] / 100.0
        aggregate["accuracy"] = (
            good / aggregate["reviews"] * 100 if aggregate["reviews"] else 0.0
        )
        aggregate["pairs"] = len(pairs)
        return aggregate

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
        page, layout = self._scroll_page()
        layout.addWidget(PageHeader(
            self.loc.get("LEARNING_PANEL_TITLE"), self.loc.get("LEARNING_PANEL_SUBTITLE")
        ))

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
        pair_row.addStretch()
        layout.addLayout(pair_row)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        self.learning_due_card = StatCard(self.loc.get("LEARNING_DUE_CARD"))
        self.learning_total_card = StatCard(self.loc.get("LEARNING_TOTAL_CARD"))
        cards_row.addWidget(self.learning_due_card)
        cards_row.addWidget(self.learning_total_card)
        cards_row.addStretch()
        layout.addLayout(cards_row)

        self.learning_start_button = QPushButton(self.loc.get("LEARNING_START_SESSION"))
        self.learning_start_button.setObjectName("PrimaryAction")
        self.learning_start_button.setCursor(Qt.PointingHandCursor)
        self.learning_start_button.setMinimumHeight(38)
        self.learning_start_button.clicked.connect(self._start_learning)
        start_row = QHBoxLayout()
        start_row.addWidget(self.learning_start_button)
        start_row.addStretch()
        layout.addLayout(start_row)

        hint = QLabel(self.loc.get("LEARNING_SESSION_HINT"))
        hint.setObjectName("Caption")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.learning_status = QLabel("")
        self.learning_status.setObjectName("Muted")
        self.learning_status.setWordWrap(True)
        layout.addWidget(self.learning_status)

        layout.addStretch()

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

    def _refresh_learning(self, *_args) -> None:
        source = self.learning_source_combo.currentData()
        target = self.learning_target_combo.currentData()
        if not source or not target:
            return
        due = self.database.due_count(source, target, utcnow())
        total = self.database.count_words(source, target)
        self.learning_due_card.set_value(str(due))
        self.learning_total_card.set_value(str(total))
        self.learning_start_button.setEnabled(due > 0)
        if due == 0:
            self.learning_status.setText(
                self.loc.get("LEARNING_NO_DUE") if total
                else self.loc.get("LEARNING_EMPTY_TEXT")
            )
        else:
            self.learning_status.setText("")

    def _start_learning(self) -> None:
        source = self.learning_source_combo.currentData()
        target = self.learning_target_combo.currentData()
        if not source or not target:
            return
        window = ReviewWindow(
            self, self.database, self.language_manager, self.loc,
            self.theme_manager.colors, source, target,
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
