"""Reusable UI building blocks shared by the secondary windows.

Keeping these in one place gives the dictionary, learning, settings and wizard
windows a consistent, modern look while leaving the small main translation
window untouched.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal, QSize, QByteArray
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)


# --------------------------------------------------------------------------- #
# Icons
# --------------------------------------------------------------------------- #

def _draw_default_icon(size: int = 256) -> QPixmap:
    """Draw the fallback application icon (rounded square with a 'W')."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)

    radius = size * 0.04
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)

    from PySide6.QtGui import QLinearGradient

    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#454545"))
    gradient.setColorAt(1.0, QColor("#202020"))
    painter.fillPath(path, gradient)

    painter.setPen(QColor("#FFFFFF"))
    font = painter.font()
    font.setPointSize(int(size * 0.42))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "W")
    painter.end()
    return pixmap


def get_app_icon(icons_dir: str | None = None, size: int = 256) -> QIcon:
    """Return the application icon, preferring a bundled ``app.png``."""
    if icons_dir:
        for name in ("app.png", "app.ico"):
            path = os.path.join(icons_dir, name)
            if os.path.exists(path):
                icon = QIcon(path)
                if not icon.isNull():
                    return icon
    return QIcon(_draw_default_icon(size))


def tinted_icon(path: str, color: str, size: int = 20) -> QIcon:
    """Render a bundled SVG in the current theme's foreground color."""
    with open(path, encoding="utf-8") as handle:
        svg = handle.read().replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


# --------------------------------------------------------------------------- #
# Styling helpers
# --------------------------------------------------------------------------- #

def make_button(text: str, colors: dict, variant: str = "primary") -> QPushButton:
    """Create a consistently styled push button."""
    divider = colors.get("divider", colors.get("border", "#888888"))
    palette = {
        "primary": (colors["button_primary"], colors["button_primary_hover"],
                    colors["button_primary_pressed"], "#FFFFFF"),
        "danger": (colors["surface"], colors["track"], colors["border"], colors["text"]),
        "success": (colors["success"], _shade(colors["success"], 1.15),
                    _shade(colors["success"], 0.85), "#FFFFFF"),
        "warning": (colors["warning"], _shade(colors["warning"], 1.15),
                    _shade(colors["warning"], 0.85), "#FFFFFF"),
        "ghost": (colors["surface"], colors["language_list"],
                  divider, colors["text"]),
    }.get(variant, (colors["button_primary"], colors["button_primary_hover"],
                    colors["button_primary_pressed"], "#FFFFFF"))

    base, hover, pressed, text_color = palette
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    button.setMinimumHeight(34)
    button.setStyleSheet(f"""
        QPushButton {{
            background-color: {base};
            color: {text_color};
            border: 1px solid {divider if variant == 'ghost' else base};
            border-radius: 4px;
            padding: 7px 15px;
            font-size: 10pt;
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:pressed {{ background-color: {pressed}; }}
        QPushButton:focus {{ border-color: {colors['text_hint']}; }}
        QPushButton:disabled {{ background-color: {colors['language_list']};
                                 color: {colors['muted']}; }}
    """)
    return button


def _shade(color: str, factor: float) -> str:
    """Lighten (factor > 1) or darken (factor < 1) a hex colour."""
    try:
        color = color.lstrip("#")
        r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
        r = max(0, min(255, int(r * factor)))
        g = max(0, min(255, int(g * factor)))
        b = max(0, min(255, int(b * factor)))
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return "#888888"


def add_shadow(widget: QWidget, blur: int = 24, y_offset: int = 4) -> None:
    """Attach a soft drop shadow (used on cards)."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setXOffset(0)
    effect.setYOffset(y_offset)
    effect.setColor(QColor(0, 0, 0, 60))
    widget.setGraphicsEffect(effect)


def window_qss(colors: dict) -> str:
    """Shared Qt control styles. Indicator marks are rendered by Qt."""
    c = colors
    from core import PathManager
    icons = PathManager().icons_dir.replace("\\", "/")
    return f"""
        QWidget {{ background-color: {c['background']}; color: {c['text']}; }}
        QLabel {{ background: transparent; }}
        QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QKeySequenceEdit {{
            background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']};
            border-radius: 9px; padding: 7px 10px;
            selection-background-color: {c['button_primary']}; selection-color: white;
        }}
        QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QSpinBox:hover,
        QDoubleSpinBox:hover, QKeySequenceEdit:hover {{ border-color: {c['text_hint']}; }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus,
        QDoubleSpinBox:focus, QKeySequenceEdit:focus {{ border-color: {c['text']}; }}
        QComboBox {{ background: {c['surface']}; border: 1px solid {c['border']};
            border-radius: 5px; padding: 6px 28px 6px 10px; min-height: 20px; }}
        QComboBox:hover, QComboBox:focus {{ border-color: {c['text_hint']}; }}
        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;
            width: 24px; border-left: 1px solid {c['border']}; }}
        QComboBox::down-arrow {{ image: url("{icons}/ui-chevron.svg"); width: 14px; height: 14px; }}
        QComboBox QAbstractItemView {{ background: {c['surface']}; color: {c['text']};
            border: 1px solid {c['border']}; padding: 3px; outline: none;
            selection-background-color: {c['list_selected_bg']}; selection-color: white; }}
        QPushButton {{ background: {c['button_primary']}; color: white; border: 1px solid {c['button_primary']};
            border-radius: 9px; padding: 7px 14px; font-weight: 600; }}
        QPushButton:hover {{ background: {c['button_primary_hover']}; }}
        QPushButton:pressed {{ background: {c['button_primary_pressed']}; }}
        QPushButton:focus {{ border-color: {c['text_hint']}; }}
        QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; padding: 3px; }}
        QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px;
            background: {c['surface']}; border: 1px solid {c['text_hint']}; }}
        QCheckBox::indicator {{ border-radius: 3px; }}
        QRadioButton::indicator {{ border-radius: 8px; }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
            background: {c['button_primary']}; border-color: {c['button_primary']}; }}
        QCheckBox::indicator:checked, QListWidget::indicator:checked {{
            image: url("{icons}/ui-check.svg"); }}
        QRadioButton::indicator:checked {{ image: url("{icons}/ui-dot.svg"); }}
        QListWidget::indicator {{ width: 15px; height: 15px; border: 1px solid {c['text_hint']};
            border-radius: 3px; background: {c['surface']}; }}
        QListWidget::indicator:checked {{ background: {c['button_primary']}; }}
        QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {c['text']}; }}
        QCheckBox:focus, QRadioButton:focus {{ color: {c['text']}; }}
        QGroupBox {{ border: 1px solid {c['border']}; border-radius: 4px;
            margin-top: 18px; padding: 14px; font-weight: bold; }}
        QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left;
            left: 12px; padding: 0 5px; background: {c['background']}; }}
        QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 4px;
            background: {c['background']}; }}
        QTabBar::tab {{ background: transparent; color: {c['text_hint']}; padding: 9px 13px;
            border: none; border-bottom: 2px solid transparent; }}
        QTabBar::tab:hover {{ color: {c['text']}; background: {c['track']}; }}
        QTabBar::tab:selected {{ color: {c['text']}; border-bottom-color: {c['button_primary']}; font-weight: bold; }}
        QHeaderView::section {{ background: {c['surface']}; color: {c['text_hint']}; border: none;
            border-bottom: 1px solid {c['border']}; padding: 8px; font-weight: bold; }}
        QTableWidget, QListWidget {{ background: {c['surface']}; border: 1px solid {c['border']};
            border-radius: 4px; gridline-color: {c['border']}; outline: none;
            selection-background-color: {c['list_selected_bg']}; selection-color: white; }}
        QTableWidget::item, QListWidget::item {{ padding: 6px 8px; border: none; }}
        QTableWidget::item:hover, QListWidget::item:hover {{ background: {c['track']}; color: {c['text']}; }}
        QTableWidget::item:selected, QListWidget::item:selected {{
            background: {c['list_selected_bg']}; color: white; }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 3px; min-height: 24px; }}
        QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
        QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 3px; min-width: 24px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
        QSlider::groove:horizontal {{ height: 4px; background: {c['track']}; border-radius: 2px; }}
        QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; background: {c['button_primary']}; border-radius: 3px; }}
        QSlider::groove:vertical {{ width: 4px; background: {c['track']}; border-radius: 2px; }}
        QSlider::handle:vertical {{ height: 14px; margin: 0 -5px; background: {c['button_primary']}; border-radius: 3px; }}
        QProgressBar {{ background: {c['track']}; border: none; border-radius: 3px;
            min-height: 8px; max-height: 8px; }}
        QProgressBar::chunk {{ background: {c['button_primary']}; border-radius: 3px; }}
        QMenu, QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; }}
        QMenu::item {{ padding: 7px 14px; }}
        QMenu::item:selected {{ background: {c['track']}; }}
        QPushButton:disabled, QComboBox:disabled, QLineEdit:disabled,
        QCheckBox:disabled, QRadioButton:disabled {{ color: {c['muted']}; background: {c['track']}; }}
    """


def dashboard_qss(colors: dict) -> str:
    """Extra stylesheet for the Dashboard shell (sidebar + cards).

    The Dashboard relies on object names rather than inline styles so that a
    theme change can be applied by simply re-setting this stylesheet.
    """
    divider = colors.get("divider", colors.get("border", "#888888"))
    track = colors.get("track", colors.get("language_list", "#CCCCCC"))
    return f"""
        QListWidget#SettingsCategories {{ background: transparent; border: none; }}
        QListWidget#SettingsCategories::item {{ padding: 10px 12px; margin: 1px 0;
            border-radius: 4px; color: {colors['text_hint']}; }}
        QListWidget#SettingsCategories::item:hover {{ background: {colors['track']}; color: {colors['text']}; }}
        QListWidget#SettingsCategories::item:selected {{ background: {colors['button_primary']}; color: white; }}
        QWidget#SettingsPanel QGroupBox {{ border: none; border-bottom: 1px solid {divider};
            margin-top: 14px; padding: 12px 2px 16px 2px; }}
        QWidget#SettingsPanel QGroupBox::title {{ left: 0px; padding: 0 4px 0 0; }}
        QFrame#Sidebar {{ background-color: {colors['sidebar_bg']};
                          border-right: 1px solid {divider}; }}
        QLabel#SidebarTitle {{ color: {colors['text']}; font-size: 13pt; font-weight: bold; }}
        QLabel#SidebarTagline {{ color: {colors['sidebar_text']}; font-size: 8.5pt; }}
        QLabel#SidebarSection {{ color: {colors['sidebar_text']}; font-size: 8pt;
                                 font-weight: bold; letter-spacing: 1px; }}
        QLabel#SidebarVersion {{ color: {colors['sidebar_text']}; font-size: 8pt; }}

        QPushButton#NavButton {{
            text-align: left;
            padding: 9px 14px;
            border: none;
            border-radius: 4px;
            background: transparent;
            color: {colors['sidebar_text']};
            font-size: 10pt;
        }}
        QPushButton#NavButton:hover {{ background-color: {colors['sidebar_hover']};
                                       color: {colors['text']}; }}
        QPushButton#NavButton:checked {{ background-color: {colors['sidebar_selected']};
                                         color: {colors['sidebar_selected_text']};
                                         font-weight: bold; }}

        QLabel#PageTitle {{ color: {colors['text']}; font-size: 17pt; font-weight: bold; }}
        QLabel#PageSubtitle {{ color: {colors['text_hint']}; font-size: 9.5pt; }}
        QLabel#SectionHeading {{ color: {colors['text']}; font-size: 11pt; font-weight: bold; }}
        QLabel#Muted {{ color: {colors['muted']}; font-size: 9pt; }}
        QLabel#Caption {{ color: {colors['text_hint']}; font-size: 9pt; }}

        QFrame#StatCard {{ background-color: {colors['card_bg']};
                           border: 1px solid {divider};
                           border-radius: 6px; }}
        QFrame#StatCard QLabel#StatValue {{ color: {colors['text']};
                                            font-size: 19pt; font-weight: bold; }}
        QFrame#StatCard QLabel#StatCaption {{ color: {colors['text_hint']}; font-size: 9pt; }}
        QFrame#StatCard QLabel#StatHint {{ color: {colors['muted']}; font-size: 8.5pt; }}

        QFrame#CardPanel {{ background-color: {colors['card_bg']};
                            border: 1px solid {divider};
                            border-radius: 6px; }}

        QFrame#DashboardHero {{ background-color: {colors['card_bg']};
                                border: 1px solid {divider};
                                border-radius: 6px; }}
        QProgressBar#StatProgress {{
            background-color: {track};
            border: none;
            border-radius: 3px;
            min-height: 14px;
            max-height: 14px;
        }}
        QProgressBar#StatProgress::chunk {{ background-color: {colors['accent']};
                                            border-radius: 3px; }}
        QPushButton#PrimaryAction {{
            background-color: {colors['button_primary']};
            color: #FFFFFF;
            border: none;
            border-radius: 4px;
            padding: 9px 18px;
            font-weight: bold;
        }}
        QPushButton#PrimaryAction:hover {{ background-color: {colors['button_primary_hover']}; }}
        QPushButton#PrimaryAction:pressed {{ background-color: {colors['button_primary_pressed']}; }}
        QPushButton#PrimaryAction:disabled {{ background-color: {colors['language_list']};
                                              color: {colors['muted']}; }}
        QFrame#DictionaryActionBar, QFrame#DictionaryDetails {{
            background-color: {colors['card_bg']};
            border: 1px solid {divider};
            border-radius: 6px;
        }}
        QPushButton#DictionaryActionButton {{
            background-color: {colors['surface']};
            color: {colors['text']};
            border: 1px solid {divider};
            border-radius: 5px;
            padding: 2px;
            font-size: 12pt;
        }}
        QPushButton#DictionaryActionButton:hover {{
            background-color: {colors['track']};
            border-color: {colors['accent']};
        }}
        QPushButton#DictionaryActionButton:disabled {{
            color: {colors['muted']};
            background-color: {colors['track']};
        }}
        QPushButton#FavoriteFilter {{
            background-color: {colors['surface']};
            color: {colors['text_hint']};
            border: 1px solid {divider};
            border-radius: 5px;
            padding: 6px 10px;
        }}
        QPushButton#FavoriteFilter:checked {{
            background-color: {colors['accent_soft']};
            color: {colors['accent']};
            border-color: {colors['accent']};
        }}
    """



# --------------------------------------------------------------------------- #
# Composite widgets
# --------------------------------------------------------------------------- #

class Card(QFrame):
    """Rounded surface panel."""

    def __init__(self, colors: dict, padding: int = 18, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setStyleSheet(f"""
            QFrame#Card {{
                background-color: {colors['surface']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
            }}
        """)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(12)

    def layout(self) -> QVBoxLayout:  # type: ignore[override]
        return self._layout


class SectionTitle(QLabel):
    def __init__(self, text: str, colors: dict, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        font = self.font()
        font.setPointSize(font.pointSize() + 2)
        font.setBold(True)
        self.setFont(font)
        self.setStyleSheet(f"color: {colors['text']};")


class HintLabel(QLabel):
    def __init__(self, text: str, colors: dict, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setStyleSheet(f"color: {colors['text_hint']}; font-size: 9pt;")


class EmptyState(QWidget):
    """Centered empty-state placeholder with a title and a hint."""

    def __init__(self, colors: dict, title: str, text: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(8)

        glyph = QLabel("◍")
        glyph.setAlignment(Qt.AlignCenter)
        glyph.setStyleSheet(f"color: {colors['muted']}; font-size: 34pt;")
        layout.addWidget(glyph)

        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignCenter)
        font = self.title_label.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 3)
        self.title_label.setFont(font)
        layout.addWidget(self.title_label)

        self.text_label = QLabel(text)
        self.text_label.setAlignment(Qt.AlignCenter)
        self.text_label.setWordWrap(True)
        self.text_label.setStyleSheet(f"color: {colors['text_hint']};")
        self.text_label.setMaximumWidth(420)
        layout.addWidget(self.text_label, alignment=Qt.AlignCenter)


class SideDragListWidget(QListWidget):
    """A list that can only be reordered by dragging near its left edge."""

    itemMoved = Signal()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.setDragEnabled(event.pos().x() < 25)
        super().mousePressEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().dropEvent(event)
        self.itemMoved.emit()


def configure_table(table: QTableWidget) -> None:
    """Apply consistent behaviour to a QTableWidget."""
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(False)
    table.verticalHeader().setVisible(False)
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.setFocusPolicy(Qt.StrongFocus)


class NavButton(QPushButton):
    """Checkable sidebar navigation button.

    All visual styling lives in :func:`dashboard_qss` (addressed by the
    ``NavButton`` object name) so the whole shell can be re-themed at once.
    """

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)


class StatCard(QFrame):
    """Compact metric card: a caption, a prominent value and an optional hint."""

    def __init__(self, caption: str, value: str = "—", hint: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(2)

        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.caption_label = QLabel(caption)
        self.caption_label.setObjectName("StatCaption")
        self.hint_label = QLabel(hint)
        self.hint_label.setObjectName("StatHint")
        self.hint_label.setVisible(bool(hint))

        layout.addWidget(self.value_label)
        layout.addWidget(self.caption_label)
        layout.addWidget(self.hint_label)

    def set_value(self, value: str, hint: str | None = None) -> None:
        self.value_label.setText(value)
        if hint is not None:
            self.hint_label.setText(hint)
            self.hint_label.setVisible(bool(hint))


class PageHeader(QWidget):
    """A page title with an optional supporting subtitle."""

    def __init__(self, title: str, subtitle: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("PageSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))

        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)

    def set_texts(self, title: str, subtitle: str = "") -> None:
        self.title_label.setText(title)
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))


# --------------------------------------------------------------------------- #
# Message helpers
# --------------------------------------------------------------------------- #

def _box(parent, icon: QMessageBox.Icon, title: str, text: str,
         buttons=QMessageBox.Ok) -> QMessageBox.StandardButton:
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(buttons)
    return box.exec()


def info(parent, title: str, text: str) -> None:
    _box(parent, QMessageBox.Information, title, text)


def warn(parent, title: str, text: str) -> None:
    _box(parent, QMessageBox.Warning, title, text)


def error(parent, title: str, text: str) -> None:
    _box(parent, QMessageBox.Critical, title, text)


def confirm(parent, title: str, text: str) -> bool:
    result = _box(parent, QMessageBox.Question, title, text,
                  QMessageBox.Yes | QMessageBox.No)
    return result == QMessageBox.Yes
