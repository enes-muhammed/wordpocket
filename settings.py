"""Settings storage plus the redesigned preferences and first-run windows."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from core import HELP_URL
from localization import DEFAULT_LANGUAGE
from translator import PROVIDERS, PROVIDER_NAMES
from ai import MODELS, PROVIDER_LABELS
from ui_components import (
    HintLabel,
    PageHeader,
    SideDragListWidget,
    make_button,
    warn,
)

DEFAULT_SETTINGS: dict = {
    "theme_mode": "system",
    "display_language": DEFAULT_LANGUAGE,
    "source_favorite_languages": ["ENG", "TUR", "ARA", "FRE"],
    "target_favorite_languages": ["ENG", "TUR", "ARA", "FRE", "SPA"],
    "current_source_lang": "ENG",
    "current_target_lang": "TUR",
    "auto_detect_shortcut": "Ctrl+D",
    "save_shortcut": "Ctrl+S",
    "global_translate_shortcut": "Ctrl+Alt+T",
    "restore_clipboard": True,
    "first_run_completed": False,
    "translation_provider": "google",
    "deepl_api_type": "free",
    "ai_provider": "openai",
    "ai_openai_model": "gpt-4o-mini",
    "ai_gemini_model": "gemini-2.5-flash",
}


class SettingsManager:
    """Settings persisted in SQLite with sensible defaults."""

    def __init__(self, database) -> None:
        self.database = database
        self._cache = dict(DEFAULT_SETTINGS)
        self._cache.update(database.all_settings())
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        stored = self.database.all_settings()
        for key, value in DEFAULT_SETTINGS.items():
            if key not in stored:
                self.database.set_setting(key, value)

    def get(self, key: str, default=None):
        return self._cache.get(key, default)

    def set(self, key: str, value) -> None:
        self._cache[key] = value
        self.database.set_setting(key, value)

    def update(self, values: dict) -> None:
        for key, value in values.items():
            self.set(key, value)

    def save(self) -> None:
        """Kept for API symmetry; values are written immediately."""
        return None


# --------------------------------------------------------------------------- #
# Settings panel (embedded in the Dashboard)
# --------------------------------------------------------------------------- #

class SettingsPanel(QWidget):
    """All application settings, designed to be embedded in the Dashboard."""

    settings_saved = Signal(dict)

    def __init__(self, app, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SettingsPanel")
        self.app = app
        self.settings = app.settings_manager
        self.language_manager = app.language_manager
        self.localization = app.localization_manager
        self.theme_manager = app.theme_manager
        self.colors = self.theme_manager.colors

        self._source_checked = SideDragListWidget()
        self._target_checked = SideDragListWidget()
        self._source_order = QListWidget()
        self._target_order = QListWidget()

        self._build_ui()

    # -- construction ---------------------------------------------------- #

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        self.header = PageHeader(
            self.localization.get("SETTINGS_TITLE"),
            self.localization.get("SETTINGS_SUBTITLE"),
        )
        layout.addWidget(self.header)

        pages = []
        pages.append((self._build_display_tab(), self.localization.get("DISPLAY_THEME_TAB")))
        pages.append((self._build_translation_tab(), self.localization.get("TRANSLATION_SETTINGS")))
        pages.append((self._build_ai_tab(), self.localization.get("AI_SETTINGS")))
        pages.append((
            self._build_language_tab(
                self.localization.get("SOURCE_LANGUAGES_TAB"),
                self.localization.get("SOURCE_LANGUAGES_DESC"),
                self.settings.get("source_favorite_languages", []),
                self._source_checked, self._source_order, is_source=True,
            ),
            self.localization.get("SOURCE_LANGUAGES_TAB"),
        ))
        pages.append((
            self._build_language_tab(
                self.localization.get("TARGET_LANGUAGES_TAB"),
                self.localization.get("TARGET_LANGUAGES_DESC"),
                self.settings.get("target_favorite_languages", []),
                self._target_checked, self._target_order, is_source=False,
            ),
            self.localization.get("TARGET_LANGUAGES_TAB"),
        ))
        pages.append((self._build_shortcuts_tab(), self.localization.get("SHORTCUTS_TAB")))
        pages.append((self._build_help_tab(), self.localization.get("HELP_TAB")))
        body = QHBoxLayout()
        body.setSpacing(18)
        self.category_list = QListWidget()
        self.category_list.setObjectName("SettingsCategories")
        self.category_list.setFixedWidth(150)
        self.category_list.setSpacing(2)
        self.category_stack = QStackedWidget()
        for page, title in pages:
            self.category_list.addItem(title)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            self.category_stack.addWidget(scroll)
        self.category_list.currentRowChanged.connect(self.category_stack.setCurrentIndex)
        self.category_list.setCurrentRow(0)
        body.addWidget(self.category_list)
        body.addWidget(self.category_stack, 1)
        layout.addLayout(body, 1)

        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer.addWidget(
            HintLabel(self.localization.get("SETTINGS_FOOTER_HINT"), self.colors), 1
        )
        save_button = QPushButton(self.localization.get("SAVE"))
        save_button.setObjectName("PrimaryAction")
        save_button.setCursor(Qt.PointingHandCursor)
        save_button.setMinimumHeight(36)
        save_button.clicked.connect(self._save)
        footer.addWidget(save_button)
        layout.addLayout(footer)

    def _build_display_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(14)

        display_group = QGroupBox(self.localization.get("DISPLAY_LANGUAGE_GROUP"))
        form = QFormLayout(display_group)
        form.addRow(HintLabel(self.localization.get("DISPLAY_LANGUAGE_INFO"), self.colors))
        self.display_language_combo = QComboBox()
        for code in self.localization.available_languages():
            self.display_language_combo.addItem(
                self.localization.language_name(code), code
            )
        current = self.settings.get("display_language", DEFAULT_LANGUAGE)
        index = self.display_language_combo.findData(current)
        if index >= 0:
            self.display_language_combo.setCurrentIndex(index)
        form.addRow(self.localization.get("LANGUAGE_LABEL"), self.display_language_combo)
        layout.addWidget(display_group)

        theme_group = QGroupBox(self.localization.get("THEME_GROUP"))
        theme_layout = QVBoxLayout(theme_group)
        theme_layout.addWidget(HintLabel(self.localization.get("THEME_INFO"), self.colors))

        self.theme_buttons = QButtonGroup(self)
        current_theme = self.settings.get("theme_mode", "system")
        for value, key in (("system", "THEME_SYSTEM"), ("light", "THEME_LIGHT"),
                           ("dark", "THEME_DARK")):
            radio = QRadioButton(self.localization.get(key))
            radio.setProperty("theme_value", value)
            radio.setChecked(value == current_theme)
            self.theme_buttons.addButton(radio)
            theme_layout.addWidget(radio)
        layout.addWidget(theme_group)
        layout.addStretch()
        return tab

    def _build_translation_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        group = QGroupBox(self.localization.get("TRANSLATION_SETTINGS"))
        form = QFormLayout(group)
        self.provider_combo = QComboBox()
        for provider in PROVIDERS:
            self.provider_combo.addItem(PROVIDER_NAMES[provider], provider)
        self.provider_combo.setCurrentIndex(max(0, self.provider_combo.findData(
            self.settings.get("translation_provider", "google"))))
        form.addRow(self.localization.get("TRANSLATION_PROVIDER"), self.provider_combo)
        self.deepl_fields = QWidget()
        fields = QFormLayout(self.deepl_fields)
        fields.setContentsMargins(0, 0, 0, 0)
        self.deepl_key_edit = QLineEdit(self.app.translation_service.deepl_key)
        self.deepl_key_edit.setEchoMode(QLineEdit.Password)
        fields.addRow(self.localization.get("DEEPL_KEY"), self.deepl_key_edit)
        self.deepl_type = QComboBox()
        self.deepl_type.addItem("DeepL API Free", "free")
        self.deepl_type.addItem("DeepL API Pro", "pro")
        self.deepl_type.setCurrentIndex(max(0, self.deepl_type.findData(
            self.settings.get("deepl_api_type", "free"))))
        fields.addRow(self.localization.get("DEEPL_PLAN"), self.deepl_type)
        fields.addRow(HintLabel(self.localization.get("DEEPL_KEY_SESSION"), self.colors))
        self.deepl_warning = HintLabel(self.localization.get("TRANSLATION_MISSING_KEY"), self.colors)
        fields.addRow(self.deepl_warning)
        form.addRow(self.deepl_fields)
        def update_fields():
            self.deepl_fields.setVisible(self.provider_combo.currentData() == "deepl")
            self.deepl_warning.setVisible(not self.deepl_key_edit.text().strip())
        self.provider_combo.currentIndexChanged.connect(update_fields)
        self.deepl_key_edit.textChanged.connect(update_fields)
        update_fields()
        layout.addWidget(group)
        layout.addStretch()
        return tab

    def _build_ai_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        group = QGroupBox(self.localization.get("AI_SETTINGS"))
        form = QFormLayout(group)
        self.ai_provider_combo = QComboBox()
        for provider in MODELS:
            self.ai_provider_combo.addItem(PROVIDER_LABELS[provider], provider)
        self.ai_provider_combo.setCurrentIndex(max(0, self.ai_provider_combo.findData(
            self.settings.get("ai_provider", "openai"))))
        form.addRow(self.localization.get("TRANSLATION_PROVIDER"), self.ai_provider_combo)
        self.ai_models = {}
        self.ai_keys = {}
        for provider, models in MODELS.items():
            model = QComboBox()
            model.setEditable(True)
            model.addItems(models)
            model.setCurrentText(self.settings.get(f"ai_{provider}_model", models[0]))
            self.ai_models[provider] = model
            form.addRow(f"{PROVIDER_LABELS[provider]} · {self.localization.get('AI_MODEL')}", model)
            key = QLineEdit(self.app.ai_service.keys[provider])
            key.setEchoMode(QLineEdit.Password)
            self.ai_keys[provider] = key
            form.addRow(f"{PROVIDER_LABELS[provider]} · API key", key)
        form.addRow(HintLabel(self.localization.get("AI_KEY_SESSION"), self.colors))
        layout.addWidget(group)
        layout.addStretch()
        return tab

    def _build_language_tab(self, title: str, description: str, favorites: list,
                            checked_list: QListWidget, order_list: QListWidget,
                            is_source: bool) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setSpacing(14)

        favorites_group = QGroupBox(title)
        fav_layout = QVBoxLayout(favorites_group)
        fav_layout.addWidget(HintLabel(description, self.colors))

        for key in self.language_manager.all():
            item = QListWidgetItem(self.language_manager.name(key))
            item.setData(Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if key in favorites else Qt.Unchecked)
            checked_list.addItem(item)
        checked_list.setMinimumHeight(200)
        fav_layout.addWidget(checked_list)

        order_group = QGroupBox(self.localization.get("LANGUAGE_SHORTCUTS_TITLE"))
        order_layout = QVBoxLayout(order_group)
        self._populate_order(order_list, favorites, is_source)
        order_list.setMinimumHeight(160)
        order_layout.addWidget(order_list)

        move_row = QHBoxLayout()
        up_button = make_button("↑", self.colors, "ghost")
        down_button = make_button("↓", self.colors, "ghost")
        up_button.setMaximumWidth(60)
        down_button.setMaximumWidth(60)
        up_button.clicked.connect(lambda: self._move_order(order_list, -1, is_source))
        down_button.clicked.connect(lambda: self._move_order(order_list, 1, is_source))
        move_row.addWidget(up_button)
        move_row.addWidget(down_button)
        move_row.addStretch()
        order_layout.addLayout(move_row)

        checked_list.itemChanged.connect(
            lambda _: self._sync_order(checked_list, order_list, is_source)
        )

        layout.addWidget(favorites_group)
        layout.addWidget(order_group)
        layout.addStretch()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return tab

    def _build_shortcuts_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(14)

        detect_group = QGroupBox(self.localization.get("AUTO_DETECT_SHORTCUT_TITLE"))
        detect_form = QFormLayout(detect_group)
        detect_form.addRow(HintLabel(self.localization.get("AUTO_DETECT_INFO"), self.colors))
        self.auto_detect_edit = QLineEdit(self.settings.get("auto_detect_shortcut", "Ctrl+D"))
        self.auto_detect_edit.setPlaceholderText(
            self.localization.get("AUTO_DETECT_PLACEHOLDER")
        )
        detect_form.addRow(self.localization.get("AUTO_DETECT_SHORTCUT_LABEL"), self.auto_detect_edit)
        layout.addWidget(detect_group)

        save_group = QGroupBox(self.localization.get("SAVE_SHORTCUT_TITLE"))
        save_form = QFormLayout(save_group)
        save_form.addRow(HintLabel(self.localization.get("SAVE_SHORTCUT_INFO"), self.colors))
        self.save_shortcut_edit = QLineEdit(self.settings.get("save_shortcut", "Ctrl+S"))
        self.save_shortcut_edit.setPlaceholderText(
            self.localization.get("SAVE_SHORTCUT_PLACEHOLDER")
        )
        save_form.addRow(self.localization.get("AUTO_DETECT_SHORTCUT_LABEL"),
                         self.save_shortcut_edit)
        layout.addWidget(save_group)

        global_group = QGroupBox(self.localization.get("GLOBAL_SHORTCUT_TITLE"))
        global_form = QFormLayout(global_group)
        global_form.addRow(HintLabel(self.localization.get("GLOBAL_SHORTCUT_INFO"), self.colors))
        self.global_shortcut_edit = QLineEdit(
            self.settings.get("global_translate_shortcut", "Ctrl+Alt+T")
        )
        self.global_shortcut_edit.setPlaceholderText(
            self.localization.get("GLOBAL_SHORTCUT_PLACEHOLDER")
        )
        global_form.addRow(self.localization.get("GLOBAL_SHORTCUT_LABEL"),
                           self.global_shortcut_edit)
        self.restore_clipboard_check = QCheckBox(
            self.localization.get("RESTORE_CLIPBOARD")
        )
        self.restore_clipboard_check.setChecked(self.settings.get("restore_clipboard", True))
        global_form.addRow(self.restore_clipboard_check)
        global_form.addRow(HintLabel(self.localization.get("GLOBAL_SHORTCUT_HELP"), self.colors))
        layout.addWidget(global_group)

        layout.addStretch()
        return tab

    def _build_help_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        group = QGroupBox(self.localization.get("HELP_GROUP"))
        group_layout = QVBoxLayout(group)
        button = make_button(self.localization.get("HELP_WIZARD_BUTTON"), self.colors)
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(HELP_URL)))
        group_layout.addWidget(button)
        layout.addWidget(group)
        layout.addStretch()
        return tab

    # -- order list helpers ---------------------------------------------- #

    def _shortcut_text(self, lang_key: str, index: int, is_source: bool) -> str:
        shortcut = f"Ctrl+{index + 1}" if is_source else f"Ctrl+Shift+{index + 1}"
        return f"{self.language_manager.name(lang_key)}   —   {shortcut}"

    def _populate_order(self, order_list: QListWidget, favorites: list, is_source: bool) -> None:
        order_list.clear()
        for index, lang_key in enumerate(favorites):
            if not self.language_manager.exists(lang_key):
                continue
            item = QListWidgetItem(self._shortcut_text(lang_key, index, is_source))
            item.setData(Qt.UserRole, lang_key)
            order_list.addItem(item)

    def _refresh_order_labels(self, order_list: QListWidget, is_source: bool) -> None:
        for index in range(order_list.count()):
            item = order_list.item(index)
            item.setText(self._shortcut_text(item.data(Qt.UserRole), index, is_source))

    def _move_order(self, order_list: QListWidget, direction: int, is_source: bool) -> None:
        row = order_list.currentRow()
        new_row = row + direction
        if row < 0 or not (0 <= new_row < order_list.count()):
            return
        item = order_list.takeItem(row)
        order_list.insertItem(new_row, item)
        order_list.setCurrentRow(new_row)
        self._refresh_order_labels(order_list, is_source)

    def _sync_order(self, checked_list: QListWidget, order_list: QListWidget,
                    is_source: bool) -> None:
        favorites = [
            checked_list.item(i).data(Qt.UserRole)
            for i in range(checked_list.count())
            if checked_list.item(i).checkState() == Qt.Checked
        ]
        current = [order_list.item(i).data(Qt.UserRole) for i in range(order_list.count())]
        remaining = [k for k in current if k in favorites]
        added = [k for k in favorites if k not in current]
        new_order = remaining + added

        order_list.clear()
        for index, lang_key in enumerate(new_order):
            item = QListWidgetItem(self._shortcut_text(lang_key, index, is_source))
            item.setData(Qt.UserRole, lang_key)
            order_list.addItem(item)

    def _checked(self, checked_list: QListWidget) -> list[str]:
        return [
            checked_list.item(i).data(Qt.UserRole)
            for i in range(checked_list.count())
            if checked_list.item(i).checkState() == Qt.Checked
        ]

    def _order_of(self, order_list: QListWidget, favorites: list[str]) -> list[str]:
        current = [order_list.item(i).data(Qt.UserRole) for i in range(order_list.count())]
        ordered = [k for k in current if k in favorites]
        ordered += [k for k in favorites if k not in ordered]
        return ordered

    # -- result ---------------------------------------------------------- #

    def _save(self) -> None:
        settings = self.result_settings()
        if not settings["source_favorite_languages"] or not settings["target_favorite_languages"]:
            warn(self, self.localization.get("WARNING"),
                 self.localization.get("SELECT_LANGUAGES_WARNING"))
            return
        self.app.translation_service.deepl_key = self.deepl_key_edit.text().strip()
        for provider, edit in self.ai_keys.items():
            self.app.ai_service.keys[provider] = edit.text().strip()
        self.settings_saved.emit(settings)

    def result_settings(self) -> dict:
        source_favorites = self._checked(self._source_checked)
        target_favorites = self._checked(self._target_checked)
        source_order = self._order_of(self._source_order, source_favorites)
        target_order = self._order_of(self._target_order, target_favorites)

        theme = "system"
        for button in self.theme_buttons.buttons():
            if button.isChecked():
                theme = button.property("theme_value")
                break

        return {
            "ai_provider": self.ai_provider_combo.currentData(),
            **{f"ai_{provider}_model": model.currentText().strip() or MODELS[provider][0]
               for provider, model in self.ai_models.items()},
            "translation_provider": self.provider_combo.currentData(),
            "deepl_api_type": self.deepl_type.currentData(),
            "theme_mode": theme,
            "display_language": self.display_language_combo.currentData(),
            "source_favorite_languages": source_order,
            "target_favorite_languages": target_order,
            "source_language_shortcuts": {k: f"Ctrl+{i + 1}" for i, k in enumerate(source_order)},
            "target_language_shortcuts": {k: f"Ctrl+Shift+{i + 1}" for i, k in enumerate(target_order)},
            "source_language_orders": {k: i for i, k in enumerate(source_order)},
            "target_language_orders": {k: i for i, k in enumerate(target_order)},
            "auto_detect_shortcut": self.auto_detect_edit.text().strip() or "Ctrl+D",
            "save_shortcut": self.save_shortcut_edit.text().strip() or "Ctrl+S",
            "global_translate_shortcut": self.global_shortcut_edit.text().strip() or "Ctrl+Alt+T",
            "restore_clipboard": self.restore_clipboard_check.isChecked(),
        }


# --------------------------------------------------------------------------- #
# First-run wizard
# --------------------------------------------------------------------------- #

class FirstRunWizard(QWizard):
    """Simplified, better looking first-run experience.

    Only useful configuration is requested: the languages the user intends to
    translate between. Keyboard shortcuts are derived automatically.
    """

    def __init__(self, app) -> None:
        super().__init__(app)
        self.app = app
        self.localization = app.localization_manager
        self.language_manager = app.language_manager
        self.settings = app.settings_manager
        self.colors = app.theme_manager.wizard_colors

        self.setWindowTitle(f"{app.windowTitle()} — {self.localization.get('FIRST_SETUP_TITLE')}")
        self.setOption(QWizard.NoBackButtonOnStartPage, True)
        self.setOption(QWizard.NoBackButtonOnLastPage, True)
        self.setWizardStyle(QWizard.ModernStyle)
        self.setMinimumSize(520, 460)
        self.setStyleSheet(self._qss())

        self.source_page, self.source_list = self._build_language_page(
            self.localization.get("WIZARD_SOURCE_TITLE"),
            self.localization.get("WIZARD_SOURCE_SUBTITLE"),
            preselect=["ENG"],
        )
        self.target_page, self.target_list = self._build_language_page(
            self.localization.get("WIZARD_TARGET_TITLE"),
            self.localization.get("WIZARD_TARGET_SUBTITLE"),
            preselect=["TUR"],
        )

        page_help = QWizardPage()
        page_help.setTitle(self.localization.get("WIZARD_HELP_TITLE"))
        page_help.setSubTitle(self.localization.get("WIZARD_HELP_SUBTITLE"))
        help_layout = QVBoxLayout(page_help)
        help_layout.addWidget(QLabel(self.localization.get("WIZARD_HELP_INFO")))
        help_layout.addStretch()

        self.addPage(self.source_page)
        self.addPage(self.target_page)
        self.addPage(page_help)

        self.setButtonText(QWizard.NextButton, self.localization.get("WIZARD_NEXT"))
        self.setButtonText(QWizard.BackButton, self.localization.get("WIZARD_BACK"))
        self.setButtonText(QWizard.FinishButton, self.localization.get("WIZARD_FINISH"))
        self.setButtonText(QWizard.CancelButton, self.localization.get("CANCEL"))

        self.finished.connect(self._on_finished)

    def _qss(self) -> str:
        c = self.colors
        return f"""
            QWizard, QWizardPage {{ background-color: {c['background']}; color: {c['text']}; }}
            QWidget {{ background-color: {c['background']}; }}
            QLabel {{ color: {c['text']}; background: transparent; }}
            QListWidget {{
                background-color: {c['language_list']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 4px;
                padding: 4px;
            }}
            QListWidget::item {{ padding: 5px 6px; }}
            QListWidget::item:selected {{ background-color: {c['list_selected_bg']};
                                          color: {c['list_selected_text']}; }}
            QPushButton {{
                background-color: {c['button']};
                color: #FFFFFF;
                border: none;
                border-radius: 4px;
                padding: 7px 16px;
                min-width: 80px;
            }}
            QPushButton:hover {{ background-color: {c['button_hover']}; }}
            QPushButton:pressed {{ background-color: {c['button_pressed']}; }}
            QPushButton:disabled {{ background-color: {c['language_list']}; color: #999999; }}
        """

    def _build_language_page(self, title: str, subtitle: str,
                             preselect: list[str]) -> tuple[QWizardPage, QListWidget]:
        page = QWizardPage()
        page.setTitle(title)
        page.setSubTitle(subtitle)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 0, 0)

        listing = QListWidget()
        for key in self.language_manager.all():
            item = QListWidgetItem(self.language_manager.name(key))
            item.setData(Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if key in preselect else Qt.Unchecked)
            listing.addItem(item)
        layout.addWidget(listing)
        return page, listing

    @staticmethod
    def _checked(listing: QListWidget) -> list[str]:
        return [
            listing.item(i).data(Qt.UserRole)
            for i in range(listing.count())
            if listing.item(i).checkState() == Qt.Checked
        ]

    def _on_finished(self, result: int) -> None:
        if result != QWizard.Accepted:
            return
        source_langs = self._checked(self.source_list) or ["ENG"]
        target_langs = self._checked(self.target_list) or ["TUR"]

        self.settings.set("source_favorite_languages", source_langs)
        self.settings.set("target_favorite_languages", target_langs)
        self.settings.set("source_language_shortcuts",
                          {k: f"Ctrl+{i + 1}" for i, k in enumerate(source_langs)})
        self.settings.set("target_language_shortcuts",
                          {k: f"Ctrl+Shift+{i + 1}" for i, k in enumerate(target_langs)})
        self.settings.set("source_language_orders", {k: i for i, k in enumerate(source_langs)})
        self.settings.set("target_language_orders", {k: i for i, k in enumerate(target_langs)})
        self.settings.set("current_source_lang", source_langs[0])
        self.settings.set("current_target_lang", target_langs[0])
        self.settings.set("first_run_completed", True)

        self.app.update_after_first_run()
