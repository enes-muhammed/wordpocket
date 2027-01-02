"""Core infrastructure for Wordpocket.

This module contains application-wide constants, path handling, the language
catalogue, language detection and the theme (colour) manager. It has no
dependency on any UI module so it can be imported from anywhere.
"""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass

# --------------------------------------------------------------------------- #
# Application constants
# --------------------------------------------------------------------------- #

APP_NAME = "Wordpocket"
APP_VERSION = "2.0.0"
ORG_NAME = "Enes Muhammed"

# Delay (ms) before an automatic translation is triggered while typing.
TEXT_DELAY = 500

# Whether single-word translations should be capitalised.
CAPITALIZE = True

HELP_URL = "https://example.com/help"

# Provider used for online translation. Keyless and free.
TRANSLATION_PROVIDER = "MyMemory"
MYMEMORY_ENDPOINT = "https://api.mymemory.translated.net/get"


def is_windows_11() -> bool:
    """Return True when running on Windows 11 (build 22000+)."""
    try:
        version = platform.version()
        return "10.0.22000" <= version < "10.1.0"
    except Exception:
        return False


IS_WINDOWS_11 = is_windows_11()

# --------------------------------------------------------------------------- #
# Path handling
# --------------------------------------------------------------------------- #


class PathManager:
    """Resolves application, asset and user-data paths.

    Persistent data always lives in a user-writable location
    (``%LOCALAPPDATA%\\Wordpocket``) so the packaged application works
    independently of the source directory and never stores data inside the
    PyInstaller temporary extraction folder.
    """

    def __init__(self) -> None:
        self.script_dir = self._application_dir()
        self.data_dir = self._user_data_dir()
        self.assets_dir = self._assets_dir()
        self.icons_dir = os.path.join(self.assets_dir, "icons")
        self.fonts_dir = os.path.join(self.assets_dir, "fonts")

    # -- directory resolution ------------------------------------------------ #

    @staticmethod
    def _application_dir() -> str:
        if getattr(sys, "frozen", False):
            return os.path.dirname(sys.executable)
        return os.path.dirname(os.path.abspath(__file__))

    @staticmethod
    def _bundle_dir() -> str:
        """Directory that holds bundled read-only resources (icons, fonts)."""
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            return sys._MEIPASS  # type: ignore[attr-defined]
        return os.path.dirname(os.path.abspath(__file__))

    def _assets_dir(self) -> str:
        # Prefer resources bundled next to the executable (PyInstaller).
        bundled = os.path.join(self._bundle_dir(), "assets")
        if os.path.isdir(bundled):
            return bundled
        return os.path.join(self.script_dir, "assets")

    @staticmethod
    def _user_data_dir() -> str:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            local_app_data = os.path.expanduser(r"~\AppData\Local")
        data_dir = os.path.join(local_app_data, APP_NAME)
        try:
            os.makedirs(data_dir, exist_ok=True)
        except Exception:
            import tempfile

            data_dir = os.path.join(tempfile.gettempdir(), APP_NAME)
            os.makedirs(data_dir, exist_ok=True)
        return data_dir

    # -- concrete paths ------------------------------------------------------ #

    @property
    def database_path(self) -> str:
        return os.path.join(self.data_dir, f"{APP_NAME.lower()}.db")

    @property
    def settings_file_path(self) -> str:
        """Legacy JSON settings file (kept for migration / backups)."""
        return os.path.join(self.data_dir, "settings.json")

    @property
    def languages_file_path(self) -> str:
        return os.path.join(self.script_dir, "languages.json")

    def legacy_dictionary_path(self, source_lang: str, target_lang: str) -> str:
        return os.path.join(self.data_dir, f"dict_{source_lang}_{target_lang}.json")

    def icon_path(self, name: str = "app.png") -> str:
        return os.path.join(self.icons_dir, name)

    def font_path(self, filename: str) -> str:
        return os.path.join(self.fonts_dir, filename)

    def is_first_run(self) -> bool:
        return not os.path.exists(self.database_path)


# --------------------------------------------------------------------------- #
# Languages
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Language:
    key: str          # Stable internal identifier, e.g. "ENG"
    code: str         # ISO 639-1 code used by the translation API, e.g. "en"
    name: str         # Native display name
    font: str = "NotoSans-Regular.ttf"

    def to_dict(self) -> dict:
        return {"key": self.key, "code": self.code, "name": self.name, "font": self.font}


# Curated catalogue of languages supported by the keyless translation provider.
# ``key`` values are kept stable so previously saved user data keeps working.
LANGUAGES: dict[str, Language] = {
    lang.key: lang
    for lang in [
        Language("ENG", "en", "English"),
        Language("TUR", "tr", "Türkçe"),
        Language("ARA", "ar", "العربية", "NotoSansArabic-Regular.ttf"),
        Language("FRE", "fr", "Français"),
        Language("GER", "de", "Deutsch"),
        Language("SPA", "es", "Español"),
        Language("ITA", "it", "Italiano"),
        Language("POR", "pt", "Português"),
        Language("RUS", "ru", "Русский"),
        Language("NLD", "nl", "Nederlands"),
        Language("SWE", "sv", "Svenska"),
        Language("NOR", "no", "Norsk"),
        Language("DAN", "da", "Dansk"),
        Language("FIN", "fi", "Suomi"),
        Language("POL", "pl", "Polski"),
        Language("CES", "cs", "Čeština"),
        Language("SLK", "sk", "Slovenčina"),
        Language("HUN", "hu", "Magyar"),
        Language("RON", "ro", "Română"),
        Language("BUL", "bg", "Български"),
        Language("ELL", "el", "Ελληνικά"),
        Language("HEB", "he", "עברית"),
        Language("UKR", "uk", "Українська"),
        Language("AZE", "az", "Azərbaycan"),
        Language("KAZ", "kk", "Қазақ"),
        Language("HIN", "hi", "हिन्दी"),
        Language("URD", "ur", "اردو"),
        Language("FAS", "fa", "فارسی"),
        Language("BEN", "bn", "বাংলা"),
        Language("THA", "th", "ไทย"),
        Language("VIE", "vi", "Tiếng Việt"),
        Language("IND", "id", "Bahasa Indonesia"),
        Language("MSA", "ms", "Bahasa Melayu"),
        Language("FIL", "tl", "Filipino"),
        Language("JPN", "ja", "日本語"),
        Language("KOR", "ko", "한국어"),
        Language("CMN", "zh", "中文"),
    ]
}


class LanguageManager:
    """Provides access to the language catalogue and language detection."""

    def __init__(self) -> None:
        self._languages = dict(LANGUAGES)
        self._by_code = {lang.code: lang.key for lang in self._languages.values()}
        self._langid_available = self._init_langid()

    @staticmethod
    def _init_langid() -> bool:
        try:
            import langid  # noqa: F401

            return True
        except Exception:
            return False

    def all(self) -> dict[str, Language]:
        return self._languages

    def get(self, key: str) -> Language | None:
        return self._languages.get(key)

    def exists(self, key: str) -> bool:
        return key in self._languages

    def name(self, key: str) -> str:
        lang = self._languages.get(key)
        return lang.name if lang else key

    def code_for(self, key: str) -> str | None:
        lang = self._languages.get(key)
        return lang.code if lang else None

    def key_for_code(self, code: str) -> str | None:
        return self._by_code.get(code)

    @property
    def detection_available(self) -> bool:
        return self._langid_available

    def detect(self, text: str, candidates: list[str]) -> str | None:
        """Detect the language of ``text`` limited to ``candidates`` keys."""
        if not self._langid_available or not text.strip() or not candidates:
            return None
        try:
            import langid

            iso_codes = [c for c in (self.code_for(k) for k in candidates) if c]
            if not iso_codes:
                return None
            langid.set_languages(iso_codes)
            detected_code, _confidence = langid.classify(text)
            detected_key = self.key_for_code(detected_code)
            if detected_key and detected_key in candidates:
                return detected_key
        except Exception:
            return None
        return None


# --------------------------------------------------------------------------- #
# Theme
# --------------------------------------------------------------------------- #

_DARK_COLORS = {
    "background": "#2e2e2e",
    "language_list": "#4d4d4d",
    "surface": "#3a3a44",
    "text": "#FFFFFF",
    "placeholder_text": "#AAAAAA",
    "input_border": "#4B6FFF",
    "translation_border": "#9C7FFF",
    "button_primary": "#4B6FFF",
    "button_primary_hover": "#6f8cff",
    "button_primary_pressed": "#2a55ff",
    "button_source": "#4B6FFF",
    "button_source_hover": "#6f8cff",
    "button_source_pressed": "#2a55ff",
    "button_target": "#9C7FFF",
    "button_target_hover": "#b099ff",
    "button_target_pressed": "#7e59ff",
    "button_save": "#4B6FFF",
    "button_save_pressed": "#2a55ff",
    "button_save_hover": "#6f8cff",
    "button_table": "#5F73FF",
    "button_table_pressed": "#3c54ff",
    "button_table_hover": "#7f8fff",
    "button_settings": "#7377FF",
    "button_settings_pressed": "#4e53ff",
    "button_settings_hover": "#8f92ff",
    "button_pin": "#887BFF",
    "button_pin_pressed": "#6655ff",
    "button_pin_hover": "#a095ff",
    "label_bg": "#2E2E2E",
    "combo_bg": "#2E2E2E",
    "menu_bg": "#23232D",
    "menu_item_hover": "#0078D4",
    "border": "#666666",
    "text_hint": "#AAAAAA",
    "text_hint_italic": "#BBBBBB",
    "button_primary_text": "#FFFFFF",
    "list_selected_bg": "#005A9E",
    "list_selected_text": "#FFFFFF",
    "success": "#4CAF50",
    "warning": "#FF9800",
    "danger": "#E53935",
    "muted": "#8a8a8a",
    # -- Dashboard / modern design tokens ------------------------------- #
    "button_dashboard": "#5F73FF",
    "button_dashboard_hover": "#7f8fff",
    "button_dashboard_pressed": "#3c54ff",
    "sidebar_bg": "#1F2029",
    "sidebar_text": "#C7C9D4",
    "sidebar_hover": "#2A2B37",
    "sidebar_selected": "#4B6FFF",
    "sidebar_selected_text": "#FFFFFF",
    "card_bg": "#3a3a44",
    "track": "#4a4a55",
    "divider": "#3f3f4a",
    "accent": "#4B6FFF",
    "accent_soft": "#2b3352",
}

_LIGHT_COLORS = {
    "background": "#F3F6FD",
    "language_list": "#DFE3ED",
    "surface": "#FFFFFF",
    "text": "#000000",
    "placeholder_text": "#666666",
    "input_border": "#4B6FFF",
    "translation_border": "#9C7FFF",
    "button_primary": "#4B6FFF",
    "button_primary_hover": "#3f5ae6",
    "button_primary_pressed": "#7390ff",
    "button_source": "#4B6FFF",
    "button_source_hover": "#3f5ae6",
    "button_source_pressed": "#7390ff",
    "button_target": "#9C7FFF",
    "button_target_hover": "#896fd6",
    "button_target_pressed": "#bfaeff",
    "button_save": "#4B6FFF",
    "button_save_hover": "#3f5ae6",
    "button_save_pressed": "#7390ff",
    "button_table": "#5F73FF",
    "button_table_hover": "#5264e6",
    "button_table_pressed": "#8995ff",
    "button_settings": "#7377FF",
    "button_settings_hover": "#6469e6",
    "button_settings_pressed": "#9da0ff",
    "button_pin": "#887BFF",
    "button_pin_hover": "#776ce6",
    "button_pin_pressed": "#afa6ff",
    "label_bg": "#E8ECF9",
    "combo_bg": "#FFFFFF",
    "menu_bg": "#FFFFFF",
    "menu_item_hover": "#D0E7FF",
    "border": "#393939",
    "text_hint": "#666666",
    "text_hint_italic": "#777777",
    "button_primary_text": "#FFFFFF",
    "list_selected_bg": "#CDE8FF",
    "list_selected_text": "#000000",
    "success": "#2E7D32",
    "warning": "#EF6C00",
    "danger": "#C62828",
    "muted": "#777777",
    # -- Dashboard / modern design tokens ------------------------------- #
    "button_dashboard": "#5F73FF",
    "button_dashboard_hover": "#5264e6",
    "button_dashboard_pressed": "#8995ff",
    "sidebar_bg": "#FFFFFF",
    "sidebar_text": "#4B4F63",
    "sidebar_hover": "#EEF1FB",
    "sidebar_selected": "#4B6FFF",
    "sidebar_selected_text": "#FFFFFF",
    "card_bg": "#FFFFFF",
    "track": "#E2E6F2",
    "divider": "#E6E9F2",
    "accent": "#4B6FFF",
    "accent_soft": "#EAF0FF",
}

def _status_ramp(dark: bool) -> dict:
    """Ordered familiarity ramp: blue -> violet -> amber -> green.

    The four ladder rungs (New, Reviewing, Learning, Mastered) form an ordered
    scale, so each gets its own hue. "To Learn" and "Ignored" sit off the
    ladder and take hues clear of the ramp. ``ink`` is the pill text colour and
    ``fill`` is the alpha (0-255) of ``ink`` used as the pill background.
    """
    ramp = {
        "new":       {"ink": "#7aa3ea", "fill": 30},
        "reviewing": {"ink": "#9b7fd4", "fill": 34},
        "learning":  {"ink": "#d9a441", "fill": 32},
        "mastered":  {"ink": "#54b06e", "fill": 32},
        "to learn":  {"ink": "#c2887f", "fill": 30},
        "ignored":   {"ink": "#8b98a5", "fill": 22},
    } if dark else {
        "new":       {"ink": "#3f5378", "fill": 26},
        "reviewing": {"ink": "#6b46b0", "fill": 26},
        "learning":  {"ink": "#8a6414", "fill": 30},
        "mastered":  {"ink": "#256b3f", "fill": 26},
        "to learn":  {"ink": "#a15f56", "fill": 26},
        "ignored":   {"ink": "#7b8894", "fill": 22},
    }
    return ramp


def _neutral_palette(dark: bool) -> dict:
    """Shared slate and blue tokens for both desktop themes."""
    base = dict(_DARK_COLORS if dark else _LIGHT_COLORS)
    if dark:
        background, surface, border, text, hint = "#202632", "#293241", "#425064", "#e6edf6", "#a9b8cb"
        primary, hover, pressed = "#4269ae", "#507bc5", "#355792"
        side, selected, track = "#242c39", "#3e5680", "#333e50"
        input_border, translation_border = "#50617a", "#526b83"
        save, save_hover, save_pressed = "#416da9", "#507ebc", "#35598c"
    else:
        background, surface, border, text, hint = "#f4f7f6", "#ffffff", "#dce5e1", "#202b27", "#687771"
        primary, hover, pressed = "#278263", "#216f55", "#1b604a"
        side, selected, track = "#eef3f0", "#278263", "#e8f1ed"
        input_border, translation_border = "#cbd9d2", "#c4d8cf"
        save, save_hover, save_pressed = "#278263", "#216f55", "#1b604a"
    base.update(
        background=background, surface=surface, border=border, divider=border,
        text=text, text_hint=hint, text_hint_italic=hint, muted=hint,
        placeholder_text=hint, language_list=track, track=track,
        label_bg=background, combo_bg=surface, menu_bg=surface,
        menu_item_hover=track, list_selected_bg=selected,
        list_selected_text="#ffffff", sidebar_bg=side, sidebar_text=hint,
        sidebar_hover=track, sidebar_selected=selected, sidebar_selected_text="#ffffff",
        card_bg=surface, accent=primary, accent_soft=track, button_primary_text="#ffffff",
        input_border=input_border, translation_border=translation_border,
    )
    for key in ("button_primary", "button_source", "button_target", "button_save",
                "button_table", "button_settings", "button_pin", "button_dashboard"):
        base[key] = primary
        base[key + "_hover"] = hover
        base[key + "_pressed"] = pressed
    base.update(button_save=save, button_save_hover=save_hover,
                button_save_pressed=save_pressed)
    base.update(
        rating_danger_bg="#432d38" if dark else "#fbe9ec",
        rating_danger_text="#ffb7c1" if dark else "#98394c",
        rating_warning_bg="#40382d" if dark else "#fff1d9",
        rating_warning_text="#f3ce91" if dark else "#80571c",
        rating_success_bg="#293e39" if dark else "#e2f3ea",
        rating_success_text="#a3dec1" if dark else "#286345",
        # Four-level grading: Again / Hard / Good / Easy.
        rating_again_bg="#432d38" if dark else "#fbe9ec",
        rating_again_text="#ffb7c1" if dark else "#98394c",
        rating_hard_bg="#40382d" if dark else "#fff1d9",
        rating_hard_text="#f3ce91" if dark else "#80571c",
        rating_good_bg="#26355c" if dark else "#e6edff",
        rating_good_text="#9db6ff" if dark else "#33529e",
        rating_easy_bg="#293e39" if dark else "#e2f3ea",
        rating_easy_text="#a3dec1" if dark else "#286345",
        status_ramp=_status_ramp(dark),
    )
    return base


_DARK_COLORS = _neutral_palette(True)
_LIGHT_COLORS = _neutral_palette(False)

# The first-run wizard intentionally keeps a dark look in both themes.
_WIZARD_COLORS = {
    "background": "#171717",
    "language_list": "#222222",
    "text": "#FFFFFF",
    "button": "#494949",
    "button_hover": "#585858",
    "button_pressed": "#363636",
    "border": "#383838",
    "list_selected_bg": "#494949",
    "list_selected_text": "#FFFFFF",
}


class ThemeManager:
    """Resolves the active colour palette (system / light / dark)."""

    def __init__(self, theme_mode: str = "system") -> None:
        self.theme_mode = theme_mode
        self.is_dark_mode = self._determine_dark_mode()
        self.colors = self._build_colors()
        self.wizard_colors = dict(_WIZARD_COLORS)

    def set_theme_mode(self, mode: str) -> None:
        self.theme_mode = mode
        self.is_dark_mode = self._determine_dark_mode()
        self.colors = self._build_colors()

    def _determine_dark_mode(self) -> bool:
        if self.theme_mode == "dark":
            return True
        if self.theme_mode == "light":
            return False
        return self._windows_dark_mode()

    @staticmethod
    def _windows_dark_mode() -> bool:
        try:
            import winreg

            registry = winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER)
            key = winreg.OpenKey(
                registry,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            winreg.CloseKey(registry)
            return value == 0
        except Exception:
            return False

    def _build_colors(self) -> dict:
        return dict(_DARK_COLORS) if self.is_dark_mode else dict(_LIGHT_COLORS)
