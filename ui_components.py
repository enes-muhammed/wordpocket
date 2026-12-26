"""Reusable UI building blocks shared by the secondary windows.

Keeping these in one place gives the dictionary, learning, settings and wizard
windows a consistent, modern look while leaving the small main translation
window untouched.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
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

    radius = size * 0.22
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)

    from PySide6.QtGui import QLinearGradient

    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#4B6FFF"))
    gradient.setColorAt(1.0, QColor("#9C7FFF"))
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


# --------------------------------------------------------------------------- #
# Styling helpers
# --------------------------------------------------------------------------- #

def make_button(text: str, colors: dict, variant: str = "primary") -> QPushButton:
    """Create a consistently styled push button."""
    divider = colors.get("divider", colors.get("border", "#888888"))
    palette = {
        "primary": (colors["button_primary"], colors["button_primary_hover"],
                    colors["button_primary_pressed"], "#FFFFFF"),
        "danger": (colors["danger"], _shade(colors["danger"], 1.15),
                   _shade(colors["danger"], 0.85), "#FFFFFF"),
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
            border-radius: 8px;
            padding: 7px 15px;
            font-size: 10pt;
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:pressed {{ background-color: {pressed}; }}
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
    """Global stylesheet applied to secondary windows for consistency."""
    divider = colors.get("divider", colors.get("border", "#888888"))
    track = colors.get("track", colors.get("language_list", "#CCCCCC"))
    return f"""
        QWidget {{ background-color: {colors['background']}; color: {colors['text']};
                   font-size: 10pt; }}
        QLabel {{ color: {colors['text']}; background: transparent; }}
        QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{
            background-color: {colors['surface']};
            color: {colors['text']};
            border: 1px solid {divider};
            border-radius: 8px;
            padding: 7px 10px;
            selection-background-color: {colors['button_primary']};
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
        QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {colors['button_primary']}; }}
        QComboBox {{
            background-color: {colors['surface']};
            color: {colors['text']};
            border: 1px solid {divider};
            border-radius: 8px;
            padding: 6px 10px;
            min-height: 20px;
        }}
        QComboBox:hover {{ border: 1px solid {colors['button_primary']}; }}
        QComboBox::drop-down {{ border: none; width: 22px; }}
        QComboBox QAbstractItemView {{
            background-color: {colors['surface']};
            color: {colors['text']};
            border: 1px solid {divider};
            border-radius: 8px;
            padding: 4px;
            outline: none;
            selection-background-color: {colors['button_primary']};
            selection-color: #FFFFFF;
        }}
        QPushButton {{
            background-color: {colors['button_primary']};
            color: #FFFFFF;
            border: none;
            border-radius: 8px;
            padding: 8px 16px;
        }}
        QPushButton:hover {{ background-color: {colors['button_primary_hover']}; }}
        QPushButton:pressed {{ background-color: {colors['button_primary_pressed']}; }}
        QPushButton:disabled {{ background-color: {colors['language_list']};
                                color: {colors['muted']}; }}
        QCheckBox, QRadioButton {{ color: {colors['text']}; spacing: 8px; padding: 3px; }}
        QGroupBox {{
            border: 1px solid {divider};
            border-radius: 10px;
            margin-top: 16px;
            padding: 14px 14px 12px 14px;
            font-weight: bold;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 12px;
            padding: 0 6px;
            color: {colors['text']};
            background-color: {colors['background']};
        }}
        QTabWidget::pane {{ border: 1px solid {divider}; border-radius: 10px;
                            background: {colors['background']}; top: -1px; }}
        QTabBar::tab {{
            background: transparent;
            color: {colors['muted']};
            padding: 9px 18px;
            margin-right: 4px;
            border: none;
            border-bottom: 2px solid transparent;
        }}
        QTabBar::tab:hover {{ color: {colors['text']}; }}
        QTabBar::tab:selected {{ color: {colors['button_primary']};
                                 border-bottom: 2px solid {colors['button_primary']};
                                 font-weight: bold; }}
        QHeaderView::section {{
            background-color: {colors['surface']};
            color: {colors['muted']};
            border: none;
            border-bottom: 1px solid {divider};
            padding: 9px 8px;
            font-weight: bold;
        }}
        QTableWidget, QListWidget {{
            background-color: {colors['surface']};
            color: {colors['text']};
            border: 1px solid {divider};
            border-radius: 10px;
            gridline-color: {divider};
            outline: none;
            selection-background-color: {colors['list_selected_bg']};
            selection-color: {colors['list_selected_text']};
        }}
        QTableWidget::item, QListWidget::item {{ padding: 6px 8px; border: none; }}
        QTableWidget::item:selected, QListWidget::item:selected {{
            background-color: {colors['list_selected_bg']};
            color: {colors['list_selected_text']};
        }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {divider}; border-radius: 5px;
                                       min-height: 24px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
        QScrollBar::handle:horizontal {{ background: {divider}; border-radius: 5px;
                                         min-width: 24px; }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
        QProgressBar {{
            background-color: {track};
            border: none;
            border-radius: 6px;
            min-height: 12px;
            max-height: 12px;
            color: {colors['text']};
            text-align: center;
        }}
        QProgressBar::chunk {{ background-color: {colors['button_primary']};
                               border-radius: 6px; }}
    """


def dashboard_qss(colors: dict) -> str:
    """Extra stylesheet for the Dashboard shell (sidebar + cards).

    The Dashboard relies on object names rather than inline styles so that a
    theme change can be applied by simply re-setting this stylesheet.
    """
    divider = colors.get("divider", colors.get("border", "#888888"))
    track = colors.get("track", colors.get("language_list", "#CCCCCC"))
    return f"""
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
            border-radius: 10px;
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
                           border-radius: 14px; }}
        QFrame#StatCard QLabel#StatValue {{ color: {colors['text']};
                                            font-size: 19pt; font-weight: bold; }}
        QFrame#StatCard QLabel#StatCaption {{ color: {colors['text_hint']}; font-size: 9pt; }}
        QFrame#StatCard QLabel#StatHint {{ color: {colors['muted']}; font-size: 8.5pt; }}

        QFrame#CardPanel {{ background-color: {colors['card_bg']};
                            border: 1px solid {divider};
                            border-radius: 14px; }}

        QFrame#DashboardHero {{ background-color: {colors['card_bg']};
                                border: 1px solid {divider};
                                border-radius: 14px; }}
        QProgressBar#StatProgress {{
            background-color: {track};
            border: none;
            border-radius: 7px;
            min-height: 14px;
            max-height: 14px;
        }}
        QProgressBar#StatProgress::chunk {{ background-color: {colors['accent']};
                                            border-radius: 7px; }}
        QPushButton#PrimaryAction {{
            background-color: {colors['button_primary']};
            color: #FFFFFF;
            border: none;
            border-radius: 9px;
            padding: 9px 18px;
            font-weight: bold;
        }}
        QPushButton#PrimaryAction:hover {{ background-color: {colors['button_primary_hover']}; }}
        QPushButton#PrimaryAction:pressed {{ background-color: {colors['button_primary_pressed']}; }}
        QPushButton#PrimaryAction:disabled {{ background-color: {colors['language_list']};
                                              color: {colors['muted']}; }}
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
                border-radius: 12px;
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

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignCenter)
        font = title_label.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 3)
        title_label.setFont(font)
        layout.addWidget(title_label)

        text_label = QLabel(text)
        text_label.setAlignment(Qt.AlignCenter)
        text_label.setWordWrap(True)
        text_label.setStyleSheet(f"color: {colors['text_hint']};")
        text_label.setMaximumWidth(420)
        layout.addWidget(text_label, alignment=Qt.AlignCenter)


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
