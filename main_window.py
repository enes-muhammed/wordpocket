""" YENİ KOD!! The compact translation window, system tray and shortcut handling."""

from __future__ import annotations

import os
import time
import uuid

from PySide6.QtCore import QEvent, Qt, QTimer, Signal, QObject, QMimeData, QSize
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
from ai import AIService
from dictionary import WordEditDialog
from database import ORIGIN_AUTO
from localization import LocalizationManager
from core import LanguageManager, PathManager, ThemeManager
from database import Database
from dashboard import DashboardWindow
from settings import FirstRunWizard, SettingsManager
from translator import TranslationService
from ui_components import get_app_icon, tinted_icon, window_qss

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
    """Captures the selected text of any application via a configurable hotkey."""

    triggered = Signal()

    _INITIAL_DELAY_MS = 90
    _POLL_INTERVAL_MS = 55
    _MAX_POLLS = 14
    _RESTORE_DELAY_MS = 120
    _DEBOUNCE_S = 0.4

    def __init__(self, app: "DictionaryApp") -> None:
        super().__init__(app)
        self.app = app
        self.available = GLOBAL_SHORTCUTS_AVAILABLE
        self.listener = None
        self._controller = None
        self._saved_mime = None
        self._saved_text = ""
        self._had_clipboard_data = False
        self._produced = None
        self._sentinel = None
        self._attempts = 0
        self._busy = False
        self._last_trigger = 0.0
        self.triggered.connect(self._capture_selection)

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

    def _capture_selection(self) -> None:
        if self._busy or not self.available:
            return
        now = time.monotonic()
        if now - self._last_trigger < self._DEBOUNCE_S:
            return
        self._last_trigger = now
        self._busy = True

        # Panonun anlık yedeğini al
        self._snapshot_clipboard()

        self._sentinel = f"__wordpocket_sel_{uuid.uuid4().hex}__"
        try:
            pyperclip.copy(self._sentinel)
        except Exception as exc:
            print(f"[SHORTCUT] Clipboard unavailable: {exc}")

        QTimer.singleShot(self._INITIAL_DELAY_MS, self._send_copy)

    def _ensure_controller(self):
        if self._controller is None:
            self._controller = keyboard.Controller()
        return self._controller

    def _send_copy(self) -> None:
        try:
            controller = self._ensure_controller()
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
        self._produced = self._read_text()

        if text:
            self.app.show_and_translate(text)
            self.app.flash_status()
        else:
            self.app.show_main_window()
            self.app.word_entry.setFocus()
            self.app.flash_status(
                self.app.localization_manager.get("GLOBAL_TRANSLATE_FAILED"))

        # Seçilen metnin panoda kalmaması için panoyu orijinal haline döndür
        QTimer.singleShot(self._RESTORE_DELAY_MS, self._restore_clipboard)

    def _snapshot_clipboard(self) -> None:
        self._saved_mime = None
        self._saved_text = ""
        self._had_clipboard_data = False
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return

        mime = clipboard.mimeData()
        if mime is not None and mime.formats():
            self._had_clipboard_data = True
            try:
                self._saved_text = clipboard.text()
            except Exception:
                self._saved_text = ""
            snapshot = QMimeData()
            for fmt in mime.formats():
                try:
                    snapshot.setData(fmt, mime.data(fmt))
                except Exception:
                    pass
            self._saved_mime = snapshot

    def _restore_clipboard(self) -> None:
        try:
            current = pyperclip.paste()
        except Exception:
            current = None

        if current is None or current == self._produced or current == self._sentinel:
            clipboard = QGuiApplication.clipboard()
            if clipboard is not None:
                if self._had_clipboard_data and self._saved_mime is not None and self._saved_mime.formats():
                    clipboard.setMimeData(self._saved_mime)
                else:
                    clipboard.clear()
            else:
                try:
                    pyperclip.copy(self._saved_text if self._had_clipboard_data else "")
                except Exception:
                    pass

        self._saved_mime = None
        self._busy = False

    def cleanup(self) -> None:
        self.stop()


class DictionaryApp(QWidget):
    """Main translation window."""

    def __init__(self) -> None:
        super().__init__()
        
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
        self.ai_service = AIService(self.settings_manager)
        self.language_manager = LanguageManager()
        self.theme_manager = ThemeManager(self.settings_manager.get("theme_mode", "system"))
        app = QApplication.instance()
        font = app.font()
        font.setPointSize(10)
        app.setFont(font)
        QApplication.instance().setStyleSheet(window_qss(self.theme_manager.colors))
        self.localization_manager = LocalizationManager(
            self.settings_manager.get("display_language", "tr")
        )
        self.translation_service = TranslationService(
            self.database, self.language_manager, self
        )

        # -- window state --------------------------------------------------- #
        self.setWindowTitle(APP_NAME)
        self.setGeometry(1210, 100, 280, 110)
        self.setWindowIcon(get_app_icon(self.path_manager.icons_dir))
        self.always_on_top = False
        self._radius = 4 if IS_WINDOWS_11 else 0
        self._pre_pin_geometry = None
        self._drag_offset = None

        self.current_source_lang = self.settings_manager.get("current_source_lang", "ENG")
        self.current_target_lang = self.settings_manager.get("current_target_lang", "TUR")

        self.dashboard_window: DashboardWindow | None = None

        self.translation_timer = QTimer(self)
        self.translation_timer.setSingleShot(True)
        self.translation_timer.timeout.connect(self.translate_word)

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
        radius = 4 if self.always_on_top else self._radius

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        background = QColor(self.theme_manager.colors["background"])
        from PySide6.QtGui import QPen
        painter.setPen(QPen(QColor(self.theme_manager.colors["border"]), 1))
        painter.setBrush(background)
        painter.drawPath(path)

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
        main_layout.setContentsMargins(7, 7, 7, 7)
        main_layout.setSpacing(4)

        # -- source row ----------------------------------------------------- #
        source_row = QHBoxLayout()
        source_row.setSpacing(5)

        self.word_entry = QLineEdit()
        self.word_entry.setPlaceholderText(self.localization_manager.get("WORD_PLACEHOLDER"))
        self.word_entry.setStyleSheet(self._input_style("input_border"))
        self.word_entry.textChanged.connect(self.on_text_changed)
        self.word_entry.returnPressed.connect(self.translate_word)
        self.source_speak_action = self.word_entry.addAction(
            QIcon(self.path_manager.icon_path("sound.svg")), QLineEdit.TrailingPosition)
        self.source_speak_action.setToolTip("Kaynak metni seslendir")
        self.source_speak_action.triggered.connect(
            lambda: self._speak_entry(self.word_entry, self.current_source_lang,
                                      self.source_speak_action))

        self.source_lang_button = self._create_language_button(self.current_source_lang, True)
        source_row.addWidget(self.source_lang_button, 0)
        source_row.addWidget(self.word_entry, 1)

        # -- translation row ------------------------------------------------ #
        translation_row = QHBoxLayout()
        translation_row.setSpacing(5)

        self.translation_entry = QLineEdit()
        self.translation_entry.setReadOnly(True)
        self.translation_entry.setPlaceholderText(
            self.localization_manager.get("TRANSLATION_PLACEHOLDER")
        )
        self.translation_entry.setStyleSheet(self._input_style("translation_border"))
        self.target_speak_action = self.translation_entry.addAction(
            QIcon(self.path_manager.icon_path("sound.svg")), QLineEdit.TrailingPosition)
        self.target_speak_action.setToolTip("Çeviriyi seslendir")
        self.target_speak_action.triggered.connect(
            lambda: self._speak_entry(self.translation_entry, self.current_target_lang,
                                      self.target_speak_action))

        self.target_lang_button = self._create_language_button(self.current_target_lang, False)
        translation_row.addWidget(self.target_lang_button, 0)
        translation_row.addWidget(self.translation_entry, 1)

        # -- action row ----------------------------------------------------- #
        button_row = QHBoxLayout()
        button_row.setSpacing(5)

        self.pin_button = self._action_button("pin2.svg", "button_pin",
                                              self.localization_manager.get("PIN_TOOLTIP"))
        self.pin_button.clicked.connect(self.toggle_pin)

        self.dashboard_button = self._action_button(
            "dashboard.svg", "button_dashboard",
            self.localization_manager.get("DASHBOARD_TOOLTIP"))
        self.dashboard_button.clicked.connect(
            lambda: self.open_dashboard("overview"))

        self.save_button = self._action_button("save.svg", "button_save",
                                               self.localization_manager.get("SAVE_TOOLTIP"))
        self.save_button.clicked.connect(self.save_to_dictionary)

        self.settings_button = self._action_button("settings.svg", "button_settings",
                                                   self.localization_manager.get("SETTINGS_TOOLTIP"))
        self.settings_button.clicked.connect(
            lambda: self.open_dashboard("settings"))

        button_row.addWidget(self.pin_button)
        button_row.addWidget(self.dashboard_button)
        button_row.addWidget(self.save_button)
        button_row.addWidget(self.settings_button)
        self.ai_button = QPushButton("AI")
        self.ai_button.setCursor(Qt.PointingHandCursor)
        self.ai_button.setToolTip(self.localization_manager.get("AI_COMPLETE"))
        self.ai_button.setStyleSheet(self._action_button_style("button_dashboard"))
        self._refresh_ai_icon()
        self.ai_button.clicked.connect(self.open_ai_completion)
        button_row.addWidget(self.ai_button)
        button_row.addStretch()

        main_layout.addLayout(source_row)
        main_layout.addLayout(translation_row)
        main_layout.addLayout(button_row)

    def _speak_entry(self, entry: QLineEdit, language: str, action) -> None:
        text = entry.text().strip()
        if not text:
            return
        from services import audio_queue
        queue = audio_queue(self.settings_manager)
        if getattr(self, "_speech_action", None):
            self._speech_action.setEnabled(True)
        self._speech_action = action
        action.setEnabled(False)
        queue.replace([(text, language)])
        queue.play()
        if queue.state != "playing":
            action.setEnabled(True)
            self._speech_action = None
        elif not getattr(self, "_speech_signals_connected", False):
            queue.changed.connect(self._speech_state_changed)
            queue.error.connect(self._speech_failed)
            self._speech_signals_connected = True

    def _speech_state_changed(self) -> None:
        if getattr(self, "_speech_action", None) and self.app_audio_state() != "playing":
            self._speech_action.setEnabled(True)
            self._speech_action = None

    def _speech_failed(self, _message: str) -> None:
        self._speech_state_changed()

    @staticmethod
    def app_audio_state() -> str:
        from services import audio_queue
        return audio_queue.__globals__["QApplication"].instance().wordpocket_audio.state

    def _refresh_ai_icon(self) -> None:
        for name in ("ai.svg", "ai.png"):
            path = self.path_manager.icon_path(name)
            if os.path.isfile(path):
                self.ai_button.setIcon(tinted_icon(path, self.theme_manager.colors["text"])
                                       if name.endswith(".svg") else QIcon(path))
                self.ai_button.setIconSize(QSize(17, 17))
                self.ai_button.setText("")
                break

    def open_ai_completion(self) -> None:
        if not self.ai_service.is_configured():
            return
        text = self.word_entry.text().strip()
        if not text:
            self.word_entry.setFocus()
            return
        source, target = self.current_source_lang, self.current_target_lang
        existing = self.database.get_word_by_text(text, source, target)
        seed = dict(existing or {"text": text, "meanings": []})
        last = getattr(self, "_last_translation", None)
        if last and last[:3] == (text, source, target) and not seed["meanings"]:
            seed["meanings"] = [{"text": last[3]}]
        dialog = WordEditDialog(self, self.localization_manager, self.theme_manager.colors,
                                source, target, seed, self.ai_service, self.language_manager)
        dialog.word_edit.setReadOnly(True)
        QTimer.singleShot(0, dialog._generate_ai)
        if dialog.exec() != WordEditDialog.Accepted:
            return
        word_id, created = self.database.save_word(text, source, target, dialog.meaning_texts(),
                                                    origin="user")
        if not created:
            old = [m["text"] for m in self.database.get_meanings(word_id)]
            if old != dialog.meaning_texts():
                for meaning in self.database.get_meanings(word_id):
                    self.database.delete_meaning(meaning["id"])
                for meaning in dialog.meaning_texts():
                    self.database.add_meaning(word_id, meaning)
        self.database.save_details(word_id, *dialog.details())
        self._refresh_dashboard_dictionary()

    def _apply_content_style(self) -> None:
        self.content_widget.setStyleSheet("""
            background-color: transparent;
            border: none;
        """)
        self.update()

    def _input_style(self, border_key: str) -> str:
        c = self.theme_manager.colors
        return f"""
            QLineEdit {{
                font-size: 10pt;
                padding: 3px 8px;
                border-radius: 6px;
                border: 1px solid {c[border_key]};
                background-color: {c['surface']};
                color: {c['text']};
                min-height: 25px;
                max-height: 25px;
                selection-background-color: {c['button_primary']};
            }}
            QLineEdit:hover {{ border-color: {c['text_hint']}; }}
            QLineEdit:focus {{ border-color: {c['text']}; }}
            QLineEdit:disabled {{ color: {c['muted']}; background-color: {c['track']}; }}
        """

    def _create_language_button(self, lang_key: str, is_source: bool) -> QPushButton:
        button = QPushButton(lang_key)
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedSize(40, 33)
        button.setStyleSheet(self._language_button_style(is_source))
        if is_source:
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
        return f"""
            QPushButton {{
                background-color: {c['surface']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 6px;
                font-weight: bold;
                font-size: 9pt;
                padding: 0px;
                min-width: 40px;
                max-width: 40px;
                min-height: 33px;
                max-height: 33px;
            }}
            QPushButton:hover {{ background-color: {c['track']}; }}
            QPushButton:pressed {{ background-color: {c['border']}; }}
            QPushButton:focus {{ border-color: {c['text_hint']}; }}
            QPushButton:disabled {{ color: {c['muted']}; background-color: {c['track']}; }}
        """

    def _set_action_icon(self, button: QPushButton, filename: str) -> None:
        color = self.theme_manager.colors["text"]
        button.setIcon(tinted_icon(self.path_manager.icon_path(filename), color))
        button.setIconSize(QSize(17, 17))
        button.setProperty("icon_file", filename)

    def _action_button(self, filename: str, color_key: str, tooltip: str) -> QPushButton:
        button = QPushButton()
        self._set_action_icon(button, filename)
        button.setCursor(Qt.PointingHandCursor)
        button.setToolTip(tooltip)
        button.setStyleSheet(self._action_button_style(color_key))
        return button

    def _action_button_style(self, color_key: str) -> str:
        c = self.theme_manager.colors
        primary = False
        text_color = "white" if primary else c["text"]
        background = c[color_key] if primary else c["surface"]
        hover = c[color_key + "_hover"] if primary else c["track"]
        pressed = c[color_key + "_pressed"] if primary else c["border"]

        return f"""
        QPushButton {{
            background-color: {background};
            color: {text_color};
            border: 1px solid {c['border']};
            border-radius: 6px;
            padding: 4px;
            min-width: 32px;
            max-width: 32px;
            min-height: 23px;
            max-height: 23px;
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:pressed {{ background-color: {pressed}; }}
        QPushButton:focus {{ border-color: {c['text_hint']}; }}
        QPushButton:disabled {{ color: {c['muted']}; background-color: {c['track']}; }}
        """

    # ------------------------------------------------------------------ #
    # Translation
    # ------------------------------------------------------------------ #

    def on_text_changed(self) -> None:
        self._last_translation = None
        self.translation_entry.setToolTip("")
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
        if result.source_text.strip() != self.word_entry.text().strip():
            return
        if (result.source_lang != self.current_source_lang
                or result.target_lang != self.current_target_lang
                or result.provider != self.settings_manager.get("translation_provider", "google")):
            return
        if result.fallback and not self.settings_manager.get("google_fallback_notified", False):
            self.settings_manager.set("google_fallback_notified", True)
            self.tray.icon.showMessage(
                APP_NAME, self.localization_manager.get("TRANSLATION_FALLBACK_NOTICE"),
                QSystemTrayIcon.Information, 5000)

        if result.ok:
            self._last_translation = (result.source_text.strip(), result.source_lang,
                                      result.target_lang, result.text)
            self.translation_entry.setToolTip("")
            self.translation_entry.setText(result.text)
        elif result.error == "empty":
            self.translation_entry.clear()
        else:
            self._last_translation = None
            key = {
                "missing_key": "TRANSLATION_MISSING_KEY",
                "invalid_key": "TRANSLATION_INVALID_KEY",
                "offline": "TRANSLATION_OFFLINE",
                "timeout": "TRANSLATION_TIMEOUT",
                "quota": "TRANSLATION_QUOTA",
                "google_limited": "TRANSLATION_GOOGLE_LIMITED",
                "unsupported": "TRANSLATION_UNSUPPORTED",
                "too_long": "TRANSLATION_TOO_LONG",
                "not_found": "TRANSLATION_NOT_FOUND",
            }.get(result.error, "TRANSLATION_SERVICE_ERROR")
            self.translation_entry.setText(self.localization_manager.get(key))
            self.translation_entry.setToolTip(self.localization_manager.get(key))

    def detect_language(self, text: str) -> bool:
        """Algılanan dil favorilerde varsa kaynak dili günceller."""
        if not text or not self.language_manager.detection_available:
            return False
        favorites = self.settings_manager.get("source_favorite_languages", [])
        detected = self.language_manager.detect(text, favorites)
        if detected and detected in favorites and detected != self.current_source_lang:
            self.current_source_lang = detected
            self.source_lang_button.setText(detected)
            self.settings_manager.set("current_source_lang", detected)
            return True
        return False

    def auto_detect_and_translate(self) -> None:
        text = self.word_entry.text().strip()
        if not text:
            return
        self.detect_language(text)
        self.translate_word()

    def save_to_dictionary(self) -> None:
        word_text = self.word_entry.text().strip()
        if not word_text:
            return
        meaning_text = self.translation_entry.text().strip()
        last = getattr(self, "_last_translation", None)
        if not last or last[:3] != (word_text, self.current_source_lang, self.current_target_lang):
            meaning_text = ""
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
        self._refresh_dashboard_dictionary()

    def _refresh_dashboard_dictionary(self) -> None:
        if self.dashboard_window is None:
            return
        page = getattr(self.dashboard_window, "dictionary_page", None)
        if page is not None:
            page.reload()

    # ------------------------------------------------------------------ #
    # Language menus
    # ------------------------------------------------------------------ #

    def _language_menu(self, favorites: list, callback) -> None:
        menu = QMenu(self)
        c = self.theme_manager.colors
        menu.setStyleSheet(f"""
            QMenu {{ background-color: {c['menu_bg']}; color: {c['text']};
                     border: 1px solid {c['border']};
                      border-radius: 4px; }}
            QMenu::item {{ padding: 5px 10px;  border-radius: 4px; }}
            QMenu::item:selected {{ background-color: {c['menu_item_hover']}; border-radius: 4px;}}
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

        self.setWindowFlags(
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
        )

        self.setAutoFillBackground(False)
        self._apply_content_style()

        self._set_action_icon(self.pin_button, "pin1.svg")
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

        self.setWindowFlags(Qt.Window)

        self.setAutoFillBackground(True)
        self._apply_content_style()

        self._set_action_icon(self.pin_button, "pin2.svg")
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
    # Dashboard
    # ------------------------------------------------------------------ #

    def open_dashboard(self, page: str = "overview") -> None:
        if self.dashboard_window is None:
            self.dashboard_window = DashboardWindow(self)
        self.dashboard_window.show_page(page)
        self.dashboard_window.show()
        self.dashboard_window.raise_()
        self.dashboard_window.activateWindow()

    def open_dictionary(self) -> None:
        self.open_dashboard("dictionary")

    def open_learning(self) -> None:
        self.open_dashboard("learning")

    def open_settings(self) -> None:
        self.open_dashboard("settings")

    def apply_settings(self, settings: dict) -> None:
        """Persist and apply the settings emitted by the Dashboard."""
        previous_provider = self.settings_manager.get("translation_provider", "google")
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
        # Rebuild the Dashboard so every page reflects the new theme/language.
        self._rebuild_dashboard()
        selected_provider = self.settings_manager.get("translation_provider", "google")
        if previous_provider != selected_provider or selected_provider == "deepl":
            self._last_translation = None
            if self.word_entry.text().strip():
                self.translate_word()

    def _rebuild_dashboard(self, page: str = "settings") -> None:
        if self.dashboard_window is None:
            return
        old = self.dashboard_window
        self.dashboard_window = None
        old.hide()
        old.deleteLater()
        self.open_dashboard(page)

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
        QApplication.instance().setStyleSheet(window_qss(self.theme_manager.colors))
        self._apply_content_style()
        self.word_entry.setStyleSheet(self._input_style("input_border"))
        self.translation_entry.setStyleSheet(self._input_style("translation_border"))
        self.source_lang_button.setStyleSheet(self._language_button_style(True))
        self.target_lang_button.setStyleSheet(self._language_button_style(False))
        self.ai_button.setStyleSheet(self._action_button_style("button_dashboard"))
        self._refresh_ai_icon()
        self.ai_button.setToolTip(self.localization_manager.get("AI_COMPLETE"))
        for button, key in ((self.pin_button, "button_pin"),
                            (self.dashboard_button, "button_dashboard"),
                            (self.save_button, "button_save"),
                            (self.settings_button, "button_settings")):
            button.setStyleSheet(self._action_button_style(key))
            self._set_action_icon(button, button.property("icon_file"))
        self.update_ui_texts()

    def update_ui_texts(self) -> None:
        loc = self.localization_manager
        self.word_entry.setPlaceholderText(loc.get("WORD_PLACEHOLDER"))
        self.translation_entry.setPlaceholderText(loc.get("TRANSLATION_PLACEHOLDER"))
        self.pin_button.setToolTip(loc.get("UNPIN_TOOLTIP") if self.always_on_top
                                   else loc.get("PIN_TOOLTIP"))
        self.dashboard_button.setToolTip(loc.get("DASHBOARD_TOOLTIP"))
        self.save_button.setToolTip(loc.get("SAVE_TOOLTIP"))
        self.settings_button.setToolTip(loc.get("SETTINGS_TOOLTIP"))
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

    def bring_to_front(self) -> None:
        """Pencereyi pin modunu değiştirmeden en öne getirir ve odaklar."""
        if not self.isVisible():
            self.showNormal()
        else:
            if self.isMinimized():
                self.showNormal()
        self.raise_()
        self.activateWindow()

    def show_and_translate(self, text: str) -> None:
        self.bring_to_front()

        # Otomatik dil tespiti yap (favorilerle eşleşirse dili günceller)
        self.detect_language(text)

        self.word_entry.setText(text)
        self.word_entry.setFocus()
        self.word_entry.selectAll()
        self.translate_word()

    def flash_status(self, message: str | None = None) -> None:
        if message:
            self.translation_entry.setText(message)

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()

    def quit_app(self) -> None:
        self.ai_service.pool.clear()
        self.ai_service.pool.waitForDone(2000)
        self.global_shortcuts.cleanup()
        self.translation_service.shutdown()
        if self.dashboard_window is not None:
            self.dashboard_window.close()
        self.tray.hide()
        self.database.close()
        QApplication.quit()
