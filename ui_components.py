"""Reusable UI building blocks shared by the secondary windows.

Keeping these in one place gives the dictionary, learning, settings and wizard
windows a consistent, modern look while leaving the small main translation
window untouched.
"""

from __future__ import annotations

import os

from PySide6.QtCore import (
    Qt,
    Signal,
    QSize,
    QByteArray,
    QEasingCurve,
    QPointF,
    QRect,
    QRectF,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QTextLayout,
    QTextOption,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

import srs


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


# Line icons drawn in the theme's foreground color, so flashcard controls need
# no bundled asset files. Bodies share a 24x24 viewBox and the Feather stroke
# style the reference cards use.
_ICON_BODIES = {
    "volume": '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>'
              '<path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"/>',
    "star": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 '
            '5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "star-filled": '<polygon fill="{color}" points="12 2 15.09 8.26 22 9.27 17 14.14 '
                   '18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "slash": '<circle cx="12" cy="12" r="10"/>'
             '<line x1="4.93" y1="4.93" x2="19.07" y2="19.07"/>',
    "rotate-ccw": '<polyline points="1 4 1 10 7 10"/>'
                  '<path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>',
    "x": '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "minus": '<line x1="5" y1="12" x2="19" y2="12"/>',
}
_ICON_TEMPLATE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
                  'fill="none" stroke="{color}" stroke-width="2" '
                  'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


def svg_icon(name: str, color: str, size: int = 18) -> QIcon:
    """Render one of the inline line icons in ``color`` at ``size`` px."""
    body = _ICON_BODIES.get(name)
    if body is None:
        return QIcon()
    body = body.replace("{color}", color)
    svg = _ICON_TEMPLATE.format(color=color, body=body)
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
# Flashcard building blocks (port of the reference flashcards UI)
# --------------------------------------------------------------------------- #

FLIP_MS = 220


def _soft(color_hex: str, alpha: int = 36) -> str:
    """``#rrggbb`` (or a QColor) as a QSS ``rgba(...)`` string at ``alpha``."""
    color = QColor(color_hex)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def _mix(a, b, t: float) -> QColor:
    """Blend two colors (hex or QColor) toward ``b`` by ``t`` in [0, 1]."""
    a, b = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


def status_style(colors: dict, status: str) -> dict:
    """The status ramp entry (``{"ink", "fill"}``) for ``status``.

    Statuses are always colored from the shared ramp so a word looks the same
    on a preview tile, on a card and in the words table. Unknown or empty
    statuses fall back to the quiet "ignored" grey.
    """
    ramp = colors.get("status_ramp") or {}
    return ramp.get(str(status or "").strip().lower(),
                    ramp.get("ignored", {"ink": colors.get("text_hint", "#8b98a5"),
                                         "fill": 22}))


class _FlipSnapshot(QWidget):
    """Overlay painting a snapshot horizontally squashed toward its center,
    with the background filling the exposed sides — a card seen mid-turn."""

    def __init__(self, parent: QWidget, bg) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._pix: QPixmap | None = None
        self._factor = 1.0
        self._bg = QColor(bg)

    def set_pixmap(self, pix: QPixmap) -> None:
        self._pix = pix
        self.update()

    def set_factor(self, factor: float) -> None:
        self._factor = float(factor)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._bg)
        if self._pix is not None and self._factor > 0.01:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            width = self.width() * self._factor
            target = QRectF((self.width() - width) / 2, 0, width, self.height())
            painter.drawPixmap(target, self._pix, QRectF(self._pix.rect()))
        painter.end()


def flip_swap(widget: QWidget, work, duration: int = FLIP_MS, bg=None) -> None:
    """Fake a horizontal card flip while ``work()`` swaps the widget's contents.

    Phase one squashes a snapshot of the current state to a vertical sliver
    (the card edge-on), ``work()`` re-renders the widget underneath, and phase
    two expands a fresh snapshot back to full width. ``bg`` is the color behind
    the turning card; it defaults to the widget's window color.
    """
    if not widget.isVisible():
        work()
        return
    color = QColor(bg) if bg is not None else widget.palette().color(QPalette.Window)
    overlay = _FlipSnapshot(widget, color)
    overlay.setGeometry(widget.rect())
    overlay.set_pixmap(widget.grab())
    overlay.show()
    overlay.raise_()
    half = max(1, int(duration) // 2)

    def _expand() -> None:
        work()
        if widget.layout() is not None:
            widget.layout().activate()
        overlay.set_pixmap(widget.grab())
        anim = QVariantAnimation(overlay)
        anim.setDuration(half)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(overlay.set_factor)
        anim.finished.connect(overlay.deleteLater)
        anim.start(QVariantAnimation.DeleteWhenStopped)

    shrink = QVariantAnimation(overlay)
    shrink.setDuration(half)
    shrink.setStartValue(1.0)
    shrink.setEndValue(0.0)
    shrink.setEasingCurve(QEasingCurve.InCubic)
    shrink.valueChanged.connect(overlay.set_factor)
    shrink.finished.connect(_expand)
    shrink.start(QVariantAnimation.DeleteWhenStopped)


# The proficiency ladder drawn as a row of small segments.
SEG_W, SEG_H, SEG_GAP = 7, 3, 3
METER_W = len(srs.LADDER) * SEG_W + (len(srs.LADDER) - 1) * SEG_GAP


def paint_progression(painter: QPainter, rect, status: str, colors: dict) -> None:
    """Draw the four-rung ladder meter for ``status`` inside ``rect``.

    One segment per rung: the ones up to and including the word's current rung
    take that rung's ramp color, the rest stay as quiet track. Statuses off the
    ladder have no position to show, so the whole track is drawn empty rather
    than borrowing a rung's color and implying progress.
    """
    reached = srs.rank(status)
    ink = QColor(status_style(colors, status)["ink"])
    track = QColor(colors.get("border", "#888888"))
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    y = rect.y() + (rect.height() - SEG_H) / 2.0
    for i in range(len(srs.LADDER)):
        x = rect.x() + i * (SEG_W + SEG_GAP)
        painter.setBrush(ink if (reached is not None and i <= reached) else track)
        painter.drawRoundedRect(QRectF(x, y, SEG_W, SEG_H), SEG_H / 2.0, SEG_H / 2.0)
    painter.restore()


class ProgressionMeter(QWidget):
    """Widget wrapper around :func:`paint_progression` for card layouts."""

    def __init__(self, colors: dict, status: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._status = status
        self.setFixedSize(METER_W, max(SEG_H, 10))
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_status(self, status: str) -> None:
        self._status = status
        self.update()

    def refresh_theme(self, colors: dict) -> None:
        self._colors = colors
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        paint_progression(QPainter(self), self.rect(), self._status, self._colors)


class SlimBar(QWidget):
    """Thin session progress bar.

    Draws one segment per card, colored by the grade a card received (the
    session's history at a glance); when segments would get too thin it falls
    back to a plain fill. ``color_keys`` maps a grade key to a palette token.
    """

    GRADE_COLOR_KEYS = {
        "again": "rating_again_bg", "hard": "rating_hard_bg",
        "good": "rating_good_bg", "easy": "rating_easy_bg",
    }

    def __init__(self, colors: dict, parent: QWidget | None = None,
                 color_keys: dict | None = None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._color_keys = dict(color_keys or self.GRADE_COLOR_KEYS)
        self._current = 0
        self._total = 0
        self._grades: dict | None = None
        self.setFixedHeight(6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_progress(self, current: int, total: int, grades: dict | None = None) -> None:
        self._current = int(current)
        self._total = int(total)
        self._grades = dict(grades) if grades is not None else None
        self.update()

    def refresh_theme(self, colors: dict) -> None:
        self._colors = colors
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        c = self._colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect())
        radius = rect.height() / 2
        painter.setPen(Qt.NoPen)
        track = QColor(c.get("text_hint", "#888888"))
        track.setAlpha(38)
        gap = 2.0
        seg_w = ((rect.width() - gap * (self._total - 1)) / self._total
                 if self._total > 0 else 0.0)
        if self._grades is None or seg_w < 3.0:
            painter.setBrush(track)
            painter.drawRoundedRect(rect, radius, radius)
            if self._total > 0:
                w = max(rect.height(), rect.width() * (self._current / self._total))
                painter.setBrush(QColor(c.get("accent", "#4B6FFF")))
                painter.drawRoundedRect(QRectF(rect.left(), rect.top(), w, rect.height()),
                                        radius, radius)
            painter.end()
            return
        seg_radius = min(radius, seg_w / 2)
        for i in range(self._total):
            grade = self._grades.get(i)
            if grade in self._color_keys:
                color = QColor(c[self._color_keys[grade]])
            elif i == self._current - 1:
                color = QColor(c.get("accent", "#4B6FFF"))
            elif i < self._current - 1:
                color = QColor(c.get("text_hint", "#888888"))
                color.setAlpha(90)
            else:
                color = QColor(track)
            painter.setBrush(color)
            painter.drawRoundedRect(
                QRectF(rect.left() + i * (seg_w + gap), rect.top(), seg_w, rect.height()),
                seg_radius, seg_radius)
        painter.end()


class CardGridLayout(QLayout):
    """Responsive uniform grid: as many equal-width columns as fit the minimum
    item width, with items stretched to consume the full row — CSS's
    ``auto-fill`` + ``1fr``, so no dead gutter ever appears on the right."""

    def __init__(self, parent: QWidget | None = None, min_item_width: int = 250,
                 h_spacing: int = 14, v_spacing: int = 14, margin: int = 2) -> None:
        super().__init__(parent)
        self.setContentsMargins(margin, margin, margin, margin)
        self._min_w = min_item_width
        self._h = h_spacing
        self._v = v_spacing
        self._items: list = []

    def addItem(self, item) -> None:  # noqa: N802 (Qt naming)
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802 (Qt naming)
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):  # noqa: N802 (Qt naming)
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802 (Qt naming)
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt naming)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt naming)
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 (Qt naming)
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 (Qt naming)
        margins = self.contentsMargins()
        height = max((i.sizeHint().height() for i in self._items), default=0)
        return QSize(self._min_w + margins.left() + margins.right(),
                     height + margins.top() + margins.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        eff = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        width = eff.width()
        cols = max(1, (width + self._h) // (self._min_w + self._h))
        item_w = (width - (cols - 1) * self._h) // cols
        last_w = width - (cols - 1) * (item_w + self._h)  # absorbs rounding
        y = eff.y()
        for start in range(0, len(self._items), cols):
            row = self._items[start:start + cols]
            row_h = max(item.sizeHint().height() for item in row)
            if not test_only:
                x = eff.x()
                for col, item in enumerate(row):
                    w = last_w if col == cols - 1 else item_w
                    item.setGeometry(QRect(x, y, w, row_h))
                    x += w + self._h
            y += row_h + self._v
        bottom = y - self._v if self._items else y
        return bottom - rect.y() + margins.bottom()


class ClampedLabel(QLabel):
    """Word-wrapped text that stops on a whole line and elides what is cut.

    A plain QLabel fills the height it is given and lets the last line be
    sliced through the middle of its glyphs whenever that height is not an
    exact multiple of the line spacing. This lays the text out itself, keeps
    only the lines that fit whole, and marks the cut with an ellipsis.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self._ink = QColor(Qt.gray)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)

    def set_ink(self, color) -> None:
        self._ink = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        text = self.text().strip()
        rect = self.contentsRect()
        if not text or rect.width() <= 0:
            return
        painter = QPainter(self)
        painter.setPen(self._ink)
        metrics = painter.fontMetrics()
        spacing = metrics.lineSpacing()
        room = max(1, rect.height() // spacing)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        layout = QTextLayout(text, self.font())
        layout.setTextOption(option)
        layout.beginLayout()
        y = rect.top()
        for drawn in range(room):
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(rect.width())
            start, length = line.textStart(), line.textLength()
            chunk = text[start:start + length]
            if drawn == room - 1 and start + length < len(text):
                chunk = metrics.elidedText(text[start:], Qt.ElideRight, rect.width())
            painter.drawText(QRectF(rect.left(), y, rect.width(), spacing),
                             Qt.AlignLeft | Qt.AlignVCenter, chunk.rstrip())
            y += spacing
        layout.endLayout()
        painter.end()


class CardStack(QWidget):
    """A card sitting on a painted stack of under-sheets.

    The sheets peek out below the card and the stack thins as the deck runs
    down — the cards remaining, drawn instead of written.
    """

    STEP = 7      # vertical reveal per sheet
    INSET = 11    # horizontal shrink per sheet
    MAX_SHEETS = 3

    def __init__(self, card: QWidget, colors: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._card = card
        self._depth = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, self.STEP * self.MAX_SHEETS + 2)
        layout.setSpacing(0)
        layout.addWidget(card)
        self.setMaximumWidth(640)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_depth(self, remaining: int) -> None:
        depth = max(0, min(self.MAX_SHEETS, int(remaining)))
        if depth != self._depth:
            self._depth = depth
            self.update()

    def refresh_theme(self, colors: dict) -> None:
        self._colors = colors
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        if not self._depth:
            return
        c = self._colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        seam = _mix(c.get("border", "#888888"), c.get("text_hint", "#888888"), 0.35)
        card_rect = QRectF(self._card.geometry())
        for i in range(self._depth, 0, -1):  # deepest sheet first
            painter.setBrush(_mix(c.get("surface", "#FFFFFF"),
                                  c.get("background", "#F4F7F6"), 0.16 * i))
            edge = QColor(seam)
            edge.setAlpha(max(110, 230 - 45 * i))
            painter.setPen(QPen(edge, 1))
            painter.drawRoundedRect(
                card_rect.adjusted(self.INSET * i + 0.5, self.STEP * i + 0.5,
                                   -self.INSET * i - 0.5, self.STEP * i - 0.5),
                14, 14)
        painter.end()


# Deck-preview tile hover wash, matching the reference flashcards page.
_PREVIEW_HOVER_MS = 110
_PREVIEW_HOVER_ALPHA = 20
_PREVIEW_HOVER_EDGE = 0.7


def _snippet(text: str, word: str = "", limit: int = 240) -> str:
    """Collapse ``text`` to plain prose, drop a leading headword and cap it."""
    text = " ".join(str(text or "").split())
    word = str(word or "").strip()
    if word and text.lower().startswith(word.lower()):
        text = text[len(word):].lstrip(" :—–-")
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + "…"
    return text


class DeckPreviewCard(QWidget):
    """Compact deck-preview tile: headword, translation, definition snippet, the
    word's status meter and its SM-2 due badge, plus a speaker button to hear the
    word without starting a session. Tiles without a definition prefer a shorter
    height so a row of them stays flush."""

    clicked = Signal()

    HEIGHT = 138          # width comes from the responsive grid columns
    HEIGHT_COMPACT = 106  # no definition, but still air under the translation
    EMPTY_BODY_GAP = 14

    def __init__(self, word: dict, colors: dict, speak_cb=None, lang_tag: str = "",
                 due_text: str = "", due_key: str = "", status_names: dict | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._word = word or {}
        self._colors = colors
        self._due_key = due_key
        self._status_names = dict(status_names or {})
        self._hover = 0.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(_PREVIEW_HOVER_MS)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._hover_anim.valueChanged.connect(self._set_hover)
        self.setCursor(Qt.PointingHandCursor)
        text = str(self._word.get("text") or "")
        self.setToolTip(text)
        snippet = _snippet(self._word.get("definition") or "", text)
        self._pref_h = self.HEIGHT if snippet else self.HEIGHT_COMPACT

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(3)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.word = QLabel(text)
        self.speak_btn = QPushButton(objectName="iconButton")
        self.speak_btn.setCursor(Qt.PointingHandCursor)
        self.speak_btn.setFocusPolicy(Qt.NoFocus)
        self.speak_btn.setIconSize(QSize(14, 14))
        self.speak_btn.setEnabled(speak_cb is not None)
        if speak_cb is not None:
            self.speak_btn.clicked.connect(lambda: speak_cb(self._word))
        head.addWidget(self.word, 1)
        head.addWidget(self.speak_btn)
        layout.addLayout(head)

        meanings = [str(m.get("text") or "") for m in self._word.get("meanings") or []]
        self.translation = QLabel(" · ".join(m for m in meanings if m) or "—")
        layout.addWidget(self.translation)

        self.body = ClampedLabel(snippet)
        self.body.setMinimumHeight(0 if snippet else self.EMPTY_BODY_GAP)
        layout.addWidget(self.body, 1)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        status = str(self._word.get("status") or "").strip()
        self.meter = ProgressionMeter(colors, status)
        self.status = QLabel()
        self.status.setTextFormat(Qt.RichText)
        self.lang = QLabel(lang_tag, self)
        self.lang.setVisible(bool(lang_tag))
        self.due = QLabel(due_text)
        foot.addWidget(self.meter)
        foot.addWidget(self.status)
        foot.addStretch(1)
        foot.addWidget(self.lang)
        foot.addWidget(self.due)
        layout.addLayout(foot)
        self._apply_styles()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(250, self._pref_h)

    def _set_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _fade_hover(self, target: float) -> None:
        self._hover_anim.stop()
        if target == self._hover:
            return
        self._hover_anim.setStartValue(float(self._hover))
        self._hover_anim.setEndValue(float(target))
        self._hover_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._fade_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._fade_hover(0.0)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def refresh_theme(self, colors: dict) -> None:
        self._colors = colors
        self.meter.refresh_theme(colors)
        self._apply_styles()
        self.update()

    def _apply_styles(self) -> None:
        c = self._colors
        self.word.setStyleSheet(
            f"color:{c['text']};background:transparent;font-size:11pt;font-weight:700;")
        self.translation.setStyleSheet(
            f"color:{c['text']};background:transparent;font-size:10pt;")
        self.body.setStyleSheet("background:transparent;font-size:9pt;")
        self.body.set_ink(c["text_hint"])
        status = str(self._word.get("status") or "").strip()
        self.meter.set_status(status)
        if status:
            self.status.setText(
                f'<span style="color:{status_style(c, status)["ink"]};">'
                f"{self._status_label(status)}</span>")
        self.status.setVisible(bool(status))
        self.status.setStyleSheet("background:transparent;font-size:8pt;")
        tint = {"due": c["warning"], "new": c["accent"]}.get(self._due_key, c["text_hint"])
        self.due.setStyleSheet(
            f"color:{tint};background:{_soft(tint, 26)};padding:2px 8px;"
            "border-radius:8px;font-size:8pt;font-weight:600;")
        self.due.setVisible(bool(self.due.text())
                            and not (self._due_key == "new" and status == "New"))
        self.lang.setStyleSheet(
            f"color:{c['text_hint']};background:transparent;font-size:8pt;"
            "font-weight:600;letter-spacing:1px;")
        self.speak_btn.setIcon(svg_icon("volume", c["text_hint"], 14))

    def _status_label(self, status: str) -> str:
        return self._status_names.get(status.strip().lower(), status)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        c = self._colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(c["surface"]))
        painter.drawRoundedRect(rect, 12, 12)
        if self._hover > 0:
            wash = QColor(c["accent"])
            wash.setAlpha(round(_PREVIEW_HOVER_ALPHA * self._hover))
            painter.setBrush(wash)
            painter.drawRoundedRect(rect, 12, 12)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(_mix(c["border"], c["accent"], _PREVIEW_HOVER_EDGE * self._hover), 1))
        painter.drawRoundedRect(rect, 12, 12)
        painter.end()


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
