"""The small main translation window, system tray and shortcut handling.

The visual design of the main translation window is intentionally preserved
from the original application (layout, sizes, colours, typography and icons).
The only behavioural change is a corrected, smoother Pin mode.
"""

from __future__ import annotations

import os
import time
import uuid

from PySide6.QtCore import QEvent, Qt, QTimer, Signal, QObject, QMimeData
from PySide6.QtGui import (
    QAction,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QColor,
    QPainter,
    QPainterPath,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core import APP_NAME, IS_WINDOWS_11, TEXT_DELAY
from database import ORIGIN_AUTO
from dictionary import DictionaryWindow
from learning import ReviewWindow
from localization import LocalizationManager
from core import LanguageManager, PathManager, ThemeManager
from database import Database
from settings import FirstRunWizard, PreferencesWindow, SettingsManager
from translator import TranslationService
from ui_components import get_app_icon

try:  # Optional: global shortcuts / clipboard access.
    import pyperclip
    from pynput import keyboard
    from pynput.keyboard import GlobalHotKeys

    GLOBAL_SHORTCUTS_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    GLOBAL_SHORTCUTS_AVAILABLE = False


class ShortcutManager:
    """Registers application-scoped keyboard shortcuts."""

    def __init__(self, app: "DictionaryApp") -> None:
        self.app = app
        self._actions: list[QAction] = []

    def setup(self, source_shortcuts: dict, target_shortcuts: dict,
              source_favorites: list, target_favorites: list,
              auto_detect_shortcut: str, save_shortcut: str) -> None:
        self.clear()
        for lang_key, shortcut in source_shortcuts.items():
            if lang_key in source_favorites:
                self._add(shortcut, lambda k=lang_key: self.app.set_source_language(k))
        for lang_key, shortcut in target_shortcuts.items():
            if lang_key in target_favorites:
                self._add(shortcut, lambda k=lang_key: self.app.set_target_language(k))
        if auto_detect_shortcut:
            self._add(auto_detect_shortcut, self.app.auto_detect_and_translate)
        if save_shortcut:
            self._add(save_shortcut, self.app.save_to_dictionary)

    def _add(self, shortcut: str, callback) -> None:
        if not shortcut:
            return
        action = QAction(self.app)
        action.setShortcut(QKeySequence(shortcut))
        action.setShortcutContext(Qt.ApplicationShortcut)
        # QAction.triggered emits a bool; swallow it so callbacks that take an
        # optional first argument (e.g. the captured language key) are not
        # called with ``checked=False`` instead of their real argument.
        action.triggered.connect(lambda _checked=False, cb=callback: cb())
        self.app.addAction(action)
        self._actions.append(action)

    def clear(self) -> None:
        for action in self._actions:
            self.app.removeAction(action)
        self._actions.clear()


class SystemTrayManager:
    """System tray icon and menu."""

    def __init__(self, app: "DictionaryApp") -> None:
        self.app = app
        self.loc = app.localization_manager
        self.icon = QSystemTrayIcon(app)
        self.icon.setIcon(app.windowIcon())
        self.icon.setToolTip(APP_NAME)

        menu = QMenu(app)
        self.show_action = QAction(self.loc.get("SHOW_WORDPOCKET"), app)
        self.show_action.triggered.connect(app.show_main_window)
        menu.addAction(self.show_action)

        self.dictionary_action = QAction(self.loc.get("DICTIONARY_TOOLTIP"), app)
        self.dictionary_action.triggered.connect(app.open_dictionary)
        menu.addAction(self.dictionary_action)

        self.learning_action = QAction(self.loc.get("LEARNING_TOOLTIP"), app)
        self.learning_action.triggered.connect(app.open_learning)
        menu.addAction(self.learning_action)

        self.settings_action = QAction(self.loc.get("SETTINGS_TOOLTIP"), app)
        self.settings_action.triggered.connect(app.open_settings)
        menu.addAction(self.settings_action)

        menu.addSeparator()
        self.quit_action = QAction(self.loc.get("EXIT"), app)
        self.quit_action.triggered.connect(app.quit_app)
        menu.addAction(self.quit_action)

        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._on_activated)
        self.icon.show()

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.app.show_main_window()

    def refresh_texts(self) -> None:
        self.show_action.setText(self.loc.get("SHOW_WORDPOCKET"))
        self.dictionary_action.setText(self.loc.get("DICTIONARY_TOOLTIP"))
        self.learning_action.setText(self.loc.get("LEARNING_TOOLTIP"))
        self.settings_action.setText(self.loc.get("SETTINGS_TOOLTIP"))
        self.quit_action.setText(self.loc.get("EXIT"))

    def hide(self) -> None:
        self.icon.hide()


def _to_pynput(combo: str) -> str:
    mapping = {
        "ctrl": "<ctrl>", "control": "<ctrl>", "alt": "<alt>", "shift": "<shift>",
        "win": "<cmd>", "cmd": "<cmd>", "super": "<cmd>", "meta": "<cmd>",
    }
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    return "+".join(mapping.get(p, p) for p in parts)


class GlobalShortcutManager(QObject):
    """Captures the selected text of any application via a configurable hotkey.

    The hotkey callback only signals the GUI thread; the clipboard work then
    runs there in short, timer-driven steps, so the interface never freezes and
    the source application keeps its focus (and its selection) until the text
    has been copied. A unique marker is written first so an unsuccessful copy
    can be detected, and the clipboard is snapshotted so it can be restored
    afterwards.
    """

    triggered = Signal()

    _INITIAL_DELAY_MS = 90    # let the user release the hotkey modifiers
    _POLL_INTERVAL_MS = 55
    _MAX_POLLS = 14           # ~770 ms worst case
    _RESTORE_DELAY_MS = 150
    _DEBOUNCE_S = 0.4         # ignore duplicate hotkey events

    def __init__(self, app: "DictionaryApp") -> None:
        super().__init__(app)
        self.app = app
        self.available = GLOBAL_SHORTCUTS_AVAILABLE
        self.listener = None
        self._controller = None
        self._saved_mime = None
        self._saved_text = ""
        self._produced = None
        self._sentinel = None
        self._attempts = 0
        self._busy = False
        self._last_trigger = 0.0
        self.triggered.connect(self._capture_selection)  # queued to the GUI thread

    def start(self, shortcut: str) -> None:
        if not self.available or not shortcut:
            return
        self.stop()
        try:
            self.listener = GlobalHotKeys({_to_pynput(shortcut): self.triggered.emit})
            self.listener.daemon = True
            self.listener.start()
            print(f"[SHORTCUT] Global shortcut registered: {shortcut}")
        except Exception as exc:
            print(f"[SHORTCUT] Could not register global shortcut: {exc}")
            self.available = False

    def stop(self) -> None:
        if self.listener:
            try:
                self.listener.stop()
            except Exception:
                pass
            self.listener = None

    # -- clipboard handling (runs on the GUI thread) ---------------------- #

    def _capture_selection(self) -> None:
        if self._busy or not self.available:
            return
        now = time.monotonic()
        if now - self._last_trigger < self._DEBOUNCE_S:
            return
        self._last_trigger = now
        self._busy = True

        # 1. Snapshot the clipboard (all formats) so it can be restored later.
        self._snapshot_clipboard()

        # 2. Write a unique marker so a failed copy can be told apart from a
        #    real (possibly empty) selection.
        self._sentinel = f"__wordpocket_sel_{uuid.uuid4().hex}__"
        try:
            pyperclip.copy(self._sentinel)
        except Exception as exc:
            print(f"[SHORTCUT] Clipboard unavailable: {exc}")

        # 3. Simulate Ctrl+C after a short, non-blocking delay.
        QTimer.singleShot(self._INITIAL_DELAY_MS, self._send_copy)

    def _ensure_controller(self):
        if self._controller is None:
            self._controller = keyboard.Controller()
        return self._controller

    def _send_copy(self) -> None:
        try:
            controller = self._ensure_controller()
            # The hotkey modifiers may still be logically held; release them so
            # the target application receives a clean Ctrl+C (and not, for
            # example, Ctrl+Alt+C).
            for key in (
                keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r,
                keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r,
                keyboard.Key.cmd, keyboard.Key.ctrl, keyboard.Key.ctrl_l,
                keyboard.Key.ctrl_r,
            ):
                try:
                    controller.release(key)
                except Exception:
                    pass
            controller.press(keyboard.Key.ctrl)
            controller.press("c")
            controller.release("c")
            controller.release(keyboard.Key.ctrl)
        except Exception as exc:
            print(f"[SHORTCUT] Could not copy selection: {exc}")
            self._finish("")
            return

        self._attempts = 0
        QTimer.singleShot(self._POLL_INTERVAL_MS, self._poll_selection)

    def _poll_selection(self) -> None:
        text = self._read_text()
        if text and text != self._sentinel:
            self._finish(text)
            return
        self._attempts += 1
        if self._attempts >= self._MAX_POLLS:
            self._finish("")
            return
        QTimer.singleShot(self._POLL_INTERVAL_MS, self._poll_selection)

    @staticmethod
    def _read_text() -> str:
        try:
            return pyperclip.paste() or ""
        except Exception:
            return ""

    def _finish(self, text: str) -> None:
        text = (text or "").strip()
        # Remember exactly what our capture left on the clipboard so the
        # restoration step can detect (and avoid clobbering) newer content.
        self._produced = self._read_text()

        if text:
            self.app.show_and_translate(text)
            self.app.flash_status()
        else:
            # Could not capture a selection: behave gracefully.
            self.app.show_main_window()
            self.app.word_entry.setFocus()
            self.app.flash_status(
                self.app.localization_manager.get("GLOBAL_TRANSLATE_FAILED"))

        if self.app.settings_manager.get("restore_clipboard", True):
            QTimer.singleShot(self._RESTORE_DELAY_MS, self._restore_clipboard)
        else:
            self._busy = False

    def _snapshot_clipboard(self) -> None:
        self._saved_mime = None
        self._saved_text = ""
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return
        try:
            self._saved_text = clipboard.text()
        except Exception:
            self._saved_text = ""
        mime = clipboard.mimeData()
        if mime is None:
            return
        snapshot = QMimeData()
        for fmt in mime.formats():
            try:  # copy every format eagerly into our own detached container
                snapshot.setData(fmt, mime.data(fmt))
            except Exception:
                pass
        self._saved_mime = snapshot

    def _restore_clipboard(self) -> None:
        try:
            current = pyperclip.paste()
        except Exception:
            current = None
        # Restore only while the clipboard still holds what our capture left
        # there, so newer user/third-party content is never overwritten.
        if current is None or current == self._produced:
            clipboard = QGuiApplication.clipboard()
            if (clipboard is not None and self._saved_mime is not None
                    and self._saved_mime.formats()):
                clipboard.setMimeData(self._saved_mime)
                self._saved_mime = None
            else:
                try:
                    pyperclip.copy(self._saved_text or "")
                except Exception:
                    pass
        self._busy = False

    def cleanup(self) -> None:
        self.stop()


class DictionaryApp(QWidget):
    """Main translation window."""

    def __init__(self) -> None:
        super().__init__()
        
        # Native window oluşturulmadan önce etkinleştir.
        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True
        )
        self.setAutoFillBackground(False)
        
        # -- infrastructure ------------------------------------------------ #
        self.path_manager = PathManager()
        self.database = Database(self.path_manager.database_path)
        self.database.migrate_legacy(self.path_manager)
        self.settings_manager = SettingsManager(self.database)
        self.language_manager = LanguageManager()
        self.theme_manager = ThemeManager(self.settings_manager.get("theme_mode", "system"))
        self.localization_manager = LocalizationManager(
            self.settings_manager.get("display_language", "tr")
        )
        self.translation_service = TranslationService(
            self.database, self.language_manager, self
        )

        # -- window state --------------------------------------------------- #
        self.setWindowTitle(APP_NAME)
        self.setGeometry(1210, 100, 300, 120)
        self.setWindowIcon(get_app_icon(self.path_manager.icons_dir))
        self.always_on_top = False
        self._radius = 7 if IS_WINDOWS_11 else 0
        self._pre_pin_geometry = None
        self._drag_offset = None

        self.current_source_lang = self.settings_manager.get("current_source_lang", "ENG")
        self.current_target_lang = self.settings_manager.get("current_target_lang", "TUR")

        self.dictionary_window: DictionaryWindow | None = None
        self.learning_window: ReviewWindow | None = None

        self.translation_timer = QTimer(self)
        self.translation_timer.setSingleShot(True)
        self.translation_timer.timeout.connect(self.translate_word)

        # Long-press on the source language button triggers auto-detection
        # (preserved behaviour from the original application).
        self.source_press_timer = QTimer(self)
        self.source_press_timer.setSingleShot(True)
        self.source_press_timer.timeout.connect(self.auto_detect_and_translate)

        self._build_ui()

        # -- subsystems ----------------------------------------------------- #
        self.tray = SystemTrayManager(self)
        self.shortcuts = ShortcutManager(self)
        self.global_shortcuts = GlobalShortcutManager(self)
        self.translation_service.finished.connect(self._on_translation_finished)
        self.setup_shortcuts()
        self._restart_global_shortcut()

        if not self.settings_manager.get("first_run_completed", False):
            QTimer.singleShot(150, self.show_first_run_wizard)
                

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing,
            True
        )

        rect = self.rect().adjusted(1, 1, -1, -1)

        radius = 12 if self.always_on_top else self._radius

        path = QPainterPath()
        path.addRoundedRect(
            rect,
            radius,
            radius
        )

        background = QColor(
            self.theme_manager.colors["background"]
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawPath(path)
        # ------------------------------------------------------------------ #
        # Main window UI (design preserved)
        # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setSizeConstraint(QVBoxLayout.SetFixedSize)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        self.content_widget = QWidget(self)
        self.content_widget.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground,
            False
        )
        self.content_widget.setAutoFillBackground(False)
        self.content_widget.installEventFilter(self)

        self._apply_content_style()
        outer_layout.addWidget(self.content_widget)

        main_layout = QVBoxLayout(self.content_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # -- source row ----------------------------------------------------- #
        source_row = QHBoxLayout()
        source_row.setSpacing(6)

        self.word_entry = QLineEdit()
        self.word_entry.setPlaceholderText(self.localization_manager.get("WORD_PLACEHOLDER"))
        self.word_entry.setStyleSheet(self._input_style("input_border"))
        self.word_entry.textChanged.connect(self.on_text_changed)
        self.word_entry.returnPressed.connect(self.translate_word)

        self.source_lang_button = self._create_language_button(self.current_source_lang, True)
        source_row.addWidget(self.word_entry, 1)
        source_row.addWidget(self.source_lang_button, 0)

        # -- translation row ------------------------------------------------ #
        translation_row = QHBoxLayout()
        translation_row.setSpacing(6)

        self.translation_entry = QLineEdit()
        self.translation_entry.setReadOnly(True)
        self.translation_entry.setPlaceholderText(
            self.localization_manager.get("TRANSLATION_PLACEHOLDER")
        )
        self.translation_entry.setStyleSheet(self._input_style("translation_border"))

        self.target_lang_button = self._create_language_button(self.current_target_lang, False)
        translation_row.addWidget(self.translation_entry, 1)
        translation_row.addWidget(self.target_lang_button, 0)

        # -- action row ----------------------------------------------------- #
        button_row = QHBoxLayout()
        button_row.setSpacing(6)

        self.save_button = self._action_button("💾", "button_save",
                                               self.localization_manager.get("SAVE_TOOLTIP"))
        self.save_button.clicked.connect(self.save_to_dictionary)

        self.table_button = self._action_button("📄", "button_table",
                                                self.localization_manager.get("DICTIONARY_TOOLTIP"))
        self.table_button.clicked.connect(self.open_dictionary)

        self.learning_button = self._action_button("🎓", "button_table",
                                                   self.localization_manager.get("LEARNING_TOOLTIP"))
        self.learning_button.clicked.connect(self.open_learning)

        self.settings_button = self._action_button("⚙", "button_settings",
                                                   self.localization_manager.get("SETTINGS_TOOLTIP"))
        self.settings_button.clicked.connect(self.open_settings)

        self.pin_button = self._action_button("📌", "button_pin",
                                              self.localization_manager.get("PIN_TOOLTIP"))
        self.pin_button.clicked.connect(self.toggle_pin)

        button_row.addWidget(self.save_button)
        button_row.addWidget(self.table_button)
        button_row.addWidget(self.learning_button)
        button_row.addWidget(self.settings_button)
        button_row.addWidget(self.pin_button)
        button_row.addStretch()

        main_layout.addLayout(source_row)
        main_layout.addLayout(translation_row)
        main_layout.addLayout(button_row)

    def _apply_content_style(self) -> None:
        self.content_widget.setStyleSheet("""
            background-color: transparent;
            border: none;
        """)

        self.update()

    def _input_style(self, border_key: str) -> str:
        c = self.theme_manager.colors
        return f"""
            font-size: 12pt;
            padding: 6px;
            border-radius: 4px;
            border: 1px solid {c[border_key]};
            background-color: {c['background']};
            color: {c['text']};
            min-height: 30px;
            max-height: 30px;
        """

    def _create_language_button(self, lang_key: str, is_source: bool) -> QPushButton:
        button = QPushButton(lang_key)
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedSize(52, 44)
        button.setStyleSheet(self._language_button_style(is_source))
        if is_source:
            # Short press opens the menu, long press auto-detects the language.
            button.pressed.connect(self._on_source_pressed)
            button.released.connect(self._on_source_released)
        else:
            button.clicked.connect(self.show_target_language_menu)
        return button

    def _on_source_pressed(self) -> None:
        self.source_lang_button.setCursor(Qt.ClosedHandCursor)
        self.source_press_timer.start(1000)

    def _on_source_released(self) -> None:
        if self.source_press_timer.isActive():
            self.source_press_timer.stop()
            self.show_source_language_menu()
        self.source_lang_button.setCursor(Qt.PointingHandCursor)

    def _language_button_style(self, is_source: bool) -> str:
        c = self.theme_manager.colors
        base = "button_source" if is_source else "button_target"
        return f"""
            QPushButton {{
                background-color: {c[base]};
                color: white;
                border: none;
                border-radius: 4px;
                font-weight: bold;
                font-size: 10pt;
                min-width: 52px;
                max-width: 52px;
                min-height: 44px;
                max-height: 44px;
            }}
            QPushButton:hover {{ background-color: {c[base + '_hover']}; }}
            QPushButton:pressed {{ background-color: {c[base + '_pressed']}; }}
        """

    def _action_button(self, glyph: str, color_key: str, tooltip: str) -> QPushButton:
        button = QPushButton(glyph)
        button.setCursor(Qt.PointingHandCursor)
        button.setToolTip(tooltip)
        button.setStyleSheet(self._action_button_style(color_key))
        return button

    def _action_button_style(self, color_key: str) -> str:
        c = self.theme_manager.colors
        text_color = "black" if color_key == "button_settings" else "white"
        return f"""
        QPushButton {{
            background-color: {c[color_key]};
            color: {text_color};
            border: none;
            border-radius: 4px;
            font-size: 14pt;
            padding: 6px;
            min-width: 40px;
            max-width: 40px;
            min-height: 30px;
            max-height: 30px;
        }}
        QPushButton:hover {{ background-color: {c[color_key + '_hover']}; }}
        QPushButton:pressed {{ background-color: {c[color_key + '_pressed']}; }}
        """

    # ------------------------------------------------------------------ #
    # Translation
    # ------------------------------------------------------------------ #

    def on_text_changed(self) -> None:
        self.translation_timer.start(TEXT_DELAY)

    def translate_word(self) -> None:
        text = self.word_entry.text().strip()
        if not text:
            self.translation_entry.clear()
            return
        self.translation_entry.setText(self.localization_manager.get("TRANSLATING"))
        self.translation_service.translate_async(
            text, self.current_source_lang, self.current_target_lang
        )

    def _on_translation_finished(self, result) -> None:
        # Ignore stale results (input or language changed meanwhile).
        if result.source_text.strip() != self.word_entry.text().strip():
            return
        if (result.source_lang != self.current_source_lang
                or result.target_lang != self.current_target_lang):
            return

        if result.ok:
            self.translation_entry.setText(result.text)
        elif result.error == "empty":
            self.translation_entry.clear()
        else:
            self.translation_entry.setText(self.localization_manager.get("TRANSLATION_NOT_FOUND"))

    def auto_detect_and_translate(self) -> None:
        text = self.word_entry.text().strip()
        if not text or not self.language_manager.detection_available:
            return
        favorites = self.settings_manager.get("source_favorite_languages", [])
        detected = self.language_manager.detect(text, favorites)
        if detected and detected != self.current_source_lang and detected in favorites:
            self.current_source_lang = detected
            self.source_lang_button.setText(detected)
            self.settings_manager.set("current_source_lang", detected)
            self.translate_word()

    def save_to_dictionary(self) -> None:
        word_text = self.word_entry.text().strip()
        if not word_text:
            return
        meaning_text = self.translation_entry.text().strip()
        if meaning_text == self.localization_manager.get("TRANSLATING"):
            meaning_text = ""

        _, created = self.database.save_word(
            word_text, self.current_source_lang, self.current_target_lang,
            [meaning_text] if meaning_text else [], origin=ORIGIN_AUTO,
        )

        if created:
            self.word_entry.clear()
            self.translation_entry.clear()
            self.word_entry.setFocus()
        elif self.dictionary_window and self.dictionary_window.isVisible():
            self.dictionary_window.reload()

    # ------------------------------------------------------------------ #
    # Language menus
    # ------------------------------------------------------------------ #

    def _language_menu(self, favorites: list, callback) -> None:
        menu = QMenu(self)
        c = self.theme_manager.colors
        menu.setStyleSheet(f"""
            QMenu {{ background-color: {c['menu_bg']}; color: {c['text']};
                     border: 1px solid {c['border']}; }}
            QMenu::item {{ padding: 5px 10px; }}
            QMenu::item:selected {{ background-color: {c['menu_item_hover']}; }}
        """)
        for lang_key in favorites:
            if self.language_manager.exists(lang_key):
                action = menu.addAction(self.language_manager.name(lang_key))
                action.triggered.connect(lambda _=False, k=lang_key: callback(k))
        return menu

    def show_source_language_menu(self) -> None:
        favorites = self.settings_manager.get("source_favorite_languages", [])
        menu = self._language_menu(favorites, self.set_source_language)
        menu.exec(self.source_lang_button.mapToGlobal(
            self.source_lang_button.rect().bottomLeft()))

    def show_target_language_menu(self) -> None:
        favorites = self.settings_manager.get("target_favorite_languages", [])
        menu = self._language_menu(favorites, self.set_target_language)
        menu.exec(self.target_lang_button.mapToGlobal(
            self.target_lang_button.rect().bottomLeft()))

    def set_source_language(self, lang_key: str) -> None:
        favorites = self.settings_manager.get("source_favorite_languages", [])
        if lang_key != self.current_source_lang and lang_key in favorites:
            self.current_source_lang = lang_key
            self.source_lang_button.setText(lang_key)
            self.settings_manager.set("current_source_lang", lang_key)
            if self.word_entry.text().strip():
                self.translate_word()

    def set_target_language(self, lang_key: str) -> None:
        favorites = self.settings_manager.get("target_favorite_languages", [])
        if lang_key != self.current_target_lang and lang_key in favorites:
            self.current_target_lang = lang_key
            self.target_lang_button.setText(lang_key)
            self.settings_manager.set("current_target_lang", lang_key)
            if self.word_entry.text().strip():
                self.translate_word()

    # ------------------------------------------------------------------ #
    # Pin mode
    # ------------------------------------------------------------------ #

    def toggle_pin(self) -> None:
        if self.always_on_top:
            self._unpin()
        else:
            self._pin()
                
    def _pin(self) -> None:
        if self.always_on_top:
            return

        geometry = self.geometry()
        self._pre_pin_geometry = geometry

        self.hide()
        self.always_on_top = True

        # Önce pencere bayraklarını ayarla.
        self.setWindowFlags(
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
        )

        self.setAutoFillBackground(False)

        self._apply_content_style()

        self.pin_button.setText("📍")
        self.pin_button.setToolTip(
            self.localization_manager.get("UNPIN_TOOLTIP")
        )

        self.setFixedSize(geometry.width(), geometry.height())
        self.show()

        self.update()
        self.repaint()

        QTimer.singleShot(
            0,
            lambda: self._restore_window_geometry(geometry)
        )

    def _unpin(self) -> None:
        if not self.always_on_top:
            return

        geometry = self._pre_pin_geometry or self.geometry()

        self.hide()
        self.always_on_top = False

        # Önce pencere bayraklarını normale döndür.
        self.setWindowFlags(Qt.Window)

        self.setAutoFillBackground(True)

        self._apply_content_style()

        self.pin_button.setText("📌")
        self.pin_button.setToolTip(
            self.localization_manager.get("PIN_TOOLTIP")
        )

        self.setFixedSize(geometry.width(), geometry.height())
        self.show()

        self.update()
        self.repaint()

        QTimer.singleShot(
            0,
            lambda: self._restore_window_geometry(geometry)
        )

    def _restore_window_geometry(self, geometry) -> None:
        if not self.isVisible():
            return

        self.setFixedSize(
            geometry.width(),
            geometry.height()
        )

        self.setGeometry(geometry)

        layout = self.layout()
        if layout is not None:
            layout.activate()

        self.content_widget.updateGeometry()
        self.content_widget.update()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.content_widget and self.always_on_top:

            if (
                event.type() == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
            ):
                self._drag_offset = (
                    event.globalPosition().toPoint()
                    - self.frameGeometry().topLeft()
                )
                return True

            if (
                event.type() == QEvent.MouseMove
                and self._drag_offset is not None
            ):
                self.move(
                    event.globalPosition().toPoint()
                    - self._drag_offset
                )
                return True

            if event.type() == QEvent.MouseButtonRelease:
                self._drag_offset = None
                return True

        return super().eventFilter(obj, event)
    # ------------------------------------------------------------------ #
    # Secondary windows
    # ------------------------------------------------------------------ #

    def open_dictionary(self) -> None:
        if self.dictionary_window is None:
            self.dictionary_window = DictionaryWindow(self)
        self.dictionary_window.reload()
        self.dictionary_window.show()
        self.dictionary_window.raise_()
        self.dictionary_window.activateWindow()

    def open_learning(self) -> None:
        window = ReviewWindow(
            self, self.database, self.language_manager, self.localization_manager,
            self.theme_manager.colors, self.current_source_lang, self.current_target_lang,
        )
        window.exec()

    def open_settings(self) -> None:
        dialog = PreferencesWindow(self)
        if dialog.exec() != PreferencesWindow.Accepted:
            return
        settings = dialog.result_settings()
        self.settings_manager.update(settings)
        self.localization_manager.set_language(settings["display_language"])
        self.theme_manager.set_theme_mode(settings["theme_mode"])

        source_langs = settings["source_favorite_languages"]
        target_langs = settings["target_favorite_languages"]
        if self.current_source_lang not in source_langs:
            self.current_source_lang = source_langs[0]
            self.settings_manager.set("current_source_lang", self.current_source_lang)
        if self.current_target_lang not in target_langs:
            self.current_target_lang = target_langs[0]
            self.settings_manager.set("current_target_lang", self.current_target_lang)

        self.apply_new_theme()
        self.refresh_language_buttons()
        self.setup_shortcuts()
        self._restart_global_shortcut()

    def show_first_run_wizard(self) -> None:
        wizard = FirstRunWizard(self)
        wizard.exec()

    def update_after_first_run(self) -> None:
        self.current_source_lang = self.settings_manager.get("current_source_lang", "ENG")
        self.current_target_lang = self.settings_manager.get("current_target_lang", "TUR")
        self.refresh_language_buttons()
        self.setup_shortcuts()
        self._restart_global_shortcut()

    # ------------------------------------------------------------------ #
    # Theme / texts
    # ------------------------------------------------------------------ #

    def apply_new_theme(self) -> None:
        self._apply_content_style()
        self.word_entry.setStyleSheet(self._input_style("input_border"))
        self.translation_entry.setStyleSheet(self._input_style("translation_border"))
        self.source_lang_button.setStyleSheet(self._language_button_style(True))
        self.target_lang_button.setStyleSheet(self._language_button_style(False))
        for button, key in ((self.save_button, "button_save"),
                            (self.table_button, "button_table"),
                            (self.learning_button, "button_table"),
                            (self.settings_button, "button_settings"),
                            (self.pin_button, "button_pin")):
            button.setStyleSheet(self._action_button_style(key))
        self.update_ui_texts()

    def update_ui_texts(self) -> None:
        loc = self.localization_manager
        self.word_entry.setPlaceholderText(loc.get("WORD_PLACEHOLDER"))
        self.translation_entry.setPlaceholderText(loc.get("TRANSLATION_PLACEHOLDER"))
        self.save_button.setToolTip(loc.get("SAVE_TOOLTIP"))
        self.table_button.setToolTip(loc.get("DICTIONARY_TOOLTIP"))
        self.learning_button.setToolTip(loc.get("LEARNING_TOOLTIP"))
        self.settings_button.setToolTip(loc.get("SETTINGS_TOOLTIP"))
        self.pin_button.setToolTip(loc.get("UNPIN_TOOLTIP") if self.always_on_top
                                   else loc.get("PIN_TOOLTIP"))
        self.tray.refresh_texts()

    def refresh_language_buttons(self) -> None:
        self.source_lang_button.setText(self.current_source_lang)
        self.target_lang_button.setText(self.current_target_lang)

    def setup_shortcuts(self) -> None:
        self.shortcuts.setup(
            self.settings_manager.get("source_language_shortcuts", {}),
            self.settings_manager.get("target_language_shortcuts", {}),
            self.settings_manager.get("source_favorite_languages", []),
            self.settings_manager.get("target_favorite_languages", []),
            self.settings_manager.get("auto_detect_shortcut", "Ctrl+D"),
            self.settings_manager.get("save_shortcut", "Ctrl+S"),
        )

    def _restart_global_shortcut(self) -> None:
        if self.global_shortcuts.available:
            self.global_shortcuts.start(
                self.settings_manager.get("global_translate_shortcut", "Ctrl+Alt+T")
            )

    # ------------------------------------------------------------------ #
    # Window / tray lifecycle
    # ------------------------------------------------------------------ #

    def show_main_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def show_and_translate(self, text: str) -> None:
        if not self.isVisible():
            self.show_main_window()
        self.word_entry.setText(text)
        self.word_entry.setFocus()
        self.translate_word()

    def flash_status(self, message: str | None = None) -> None:
        if message:
            self.translation_entry.setText(message)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        event.ignore()
        self.hide()

    def quit_app(self) -> None:
        self.global_shortcuts.cleanup()
        self.translation_service.shutdown()
        if self.dictionary_window:
            self.dictionary_window.close()
        self.tray.hide()
        self.database.close()
        QApplication.quit()
