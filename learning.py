"""Vocabulary learning with spaced repetition (flashcards).

The scheduling core lives in :mod:`srs` and is shared verbatim with the
reference flashcard implementation: a four-button Anki-style scale (Again, Hard,
Good, Easy), same-day re-grades that leave the interval and the ease untouched,
and a familiarity ladder that only ever promotes. This module binds that core to
a card-flipping review session modelled on the reference flashcards page: a
slim progress bar, a painted card stack, a turning card and the grade buttons
underneath it.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from html import escape

from PySide6.QtCore import Qt, QSize, QRectF, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import srs
from database import utcnow
from ui_components import (
    CardStack,
    SlimBar,
    flip_swap,
    status_style,
    svg_icon,
)

# Again/Hard/Good/Easy in the order offered, with the localisation key, the
# object name carrying the theme tint, and the keyboard hint shown on the button.
GRADES = (
    ("again", "GRADE_AGAIN", "Again", "1"),
    ("hard", "GRADE_HARD", "Hard", "2"),
    ("good", "GRADE_GOOD", "Good", "3"),
    ("easy", "GRADE_EASY", "Easy", "4"),
)

FLIP_MS = 220
#: Card zoom (Ctrl+scroll / Ctrl +/- / Ctrl+0), in steps of ZOOM_STEP.
ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = -3, 8, 0.1


def interval_text(days: int, localization) -> str:
    """Compact schedule delta for the grade-button previews ("3 g", "2 ay")."""
    days = int(days)
    if days < 31:
        return localization.get("LEARNING_INTERVAL_DAYS", n=days)
    if days < 365:
        return localization.get("LEARNING_INTERVAL_MONTHS", n=max(1, round(days / 30.44)))
    return localization.get("LEARNING_INTERVAL_YEARS", n=max(1, round(days / 365)))


def format_due(due_at: str | None, localization, now: datetime | None = None) -> str:
    """Human readable due date, localised to Turkish."""
    if not due_at:
        return localization.get("DUE_TODAY")
    now = now or datetime.now(timezone.utc)
    try:
        due = datetime.fromisoformat(due_at)
    except Exception:
        return localization.get("DUE_TODAY")
    if due.tzinfo is None:
        due = due.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    due, now = due.astimezone(), now.astimezone()

    delta_days = (due.date() - now.date()).days
    if delta_days <= 0:
        return localization.get("DUE_TODAY")
    if delta_days == 1:
        return localization.get("DUE_TOMORROW")
    return localization.get("DUE_IN_DAYS", days=delta_days)


# --------------------------------------------------------------------------- #
# Card widgets
# --------------------------------------------------------------------------- #

class _BodyScroll(QScrollArea):
    """Scroll host for the definition on the back of a card.

    Qt sizes a scroll area from its widget's sizeHint, and for a wrapped QLabel
    that hint describes the text as a single line — the height has to come from
    heightForWidth instead. Under that hint the card's layout is free to squeeze
    this down, which is what turns a definition too tall for the card into a
    scroll rather than a clip.
    """

    def __init__(self, label: QLabel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = label
        # The card flips on click, so the text must not swallow the press.
        label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setWidget(label)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)  # Space stays the flip key
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        width = self.viewport().width() or self.width()
        height = self._label.heightForWidth(width) if width > 0 else 0
        return QSize(self._label.sizeHint().width(), max(0, height))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        # Claim no floor: the card decides what is left over, and anything
        # larger here would grow the card instead of scrolling inside it.
        return QSize(0, 0)

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.modifiers() & Qt.ControlModifier:
            event.ignore()  # the page zooms the card
            return
        super().wheelEvent(event)

    def refresh(self) -> None:
        """Re-measure after the text changed, and start from the top."""
        self.verticalScrollBar().setValue(0)
        self.updateGeometry()


class Flashcard(QWidget):
    """The card itself: headword on the front, translation + definition on the
    back. Clicking it (or Space) turns it over; the header buttons carry the
    word's actions without stealing that gesture."""

    clicked = Signal()
    speak_clicked = Signal()
    ignore_clicked = Signal()
    favorite_clicked = Signal()

    def __init__(self, colors: dict, status_names: dict | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._status_names = dict(status_names or {})
        self._word: dict = {}
        self._langs: tuple[str, str] = ("", "")
        self._side = 0  # 0 = front (headword), 1 = back (translation)
        self._flipping = False
        self._hint_text = ""
        self._zoom = 1.0
        self.setMinimumSize(380, 300)
        self.setMaximumWidth(640)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 24)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.caption = QLabel()
        self.favorite_btn = self._icon_button("star", "LEARNING_FAVORITE_TOOLTIP")
        self.ignore_btn = self._icon_button("slash", "LEARNING_IGNORE_TOOLTIP")
        self.speak_btn = self._icon_button("volume", "LEARNING_PRONOUNCE_TOOLTIP")
        self.status_chip = QLabel(alignment=Qt.AlignCenter)
        head.addWidget(self.caption)
        head.addStretch(1)
        head.addWidget(self.favorite_btn)
        head.addWidget(self.ignore_btn)
        head.addWidget(self.speak_btn)
        head.addSpacing(4)
        head.addWidget(self.status_chip)
        layout.addLayout(head)

        layout.addStretch(1)
        self.word = QLabel(alignment=Qt.AlignCenter)
        self.word.setWordWrap(True)
        self.divider = QFrame()
        self.divider.setFixedSize(120, 1)
        self.body = QLabel(alignment=Qt.AlignCenter)
        self.body.setWordWrap(True)
        self.body_scroll = _BodyScroll(self.body)
        layout.addWidget(self.word)
        div_row = QHBoxLayout()
        div_row.addStretch(1)
        div_row.addWidget(self.divider)
        div_row.addStretch(1)
        layout.addLayout(div_row)
        layout.addWidget(self.body_scroll)
        layout.addStretch(1)
        self.hint = QLabel(alignment=Qt.AlignCenter)
        layout.addWidget(self.hint)

    # -------------------------------------------------------------- public

    @property
    def side(self) -> int:
        return self._side

    def set_card(self, word: dict, source_label: str, target_label: str,
                 hint_text: str = "") -> None:
        self._word = word or {}
        self._langs = (source_label, target_label)
        self._side = 0
        self._hint_text = hint_text
        self._refresh_faces()

    def flip(self, animate: bool = True, duration: int = FLIP_MS) -> None:
        if self._flipping:
            return
        if animate and self.isVisible():
            self._flipping = True
            flip_swap(self, self._turn, duration, bg=self._colors["background"])
        else:
            self._turn()

    def refresh_status(self) -> None:
        self._refresh_faces()

    def set_zoom(self, zoom: float) -> None:
        """Scale the card's type, icons and padding by ``zoom``."""
        self._zoom = float(zoom)
        shrink = min(self._zoom, 1.0)
        self.setMinimumSize(round(380 * shrink), round(300 * shrink))
        self.setMaximumWidth(round(640 * self._zoom))
        margin_x, margin_y = round(32 * self._zoom), round(24 * self._zoom)
        self.layout().setContentsMargins(margin_x, margin_y, margin_x, margin_y)
        icon = QSize(round(16 * self._zoom), round(16 * self._zoom))
        for button in (self.favorite_btn, self.ignore_btn, self.speak_btn):
            button.setIconSize(icon)
        self.divider.setFixedSize(round(120 * self._zoom), 1)
        self._refresh_faces()

    # ------------------------------------------------------------ internals

    def _icon_button(self, icon_name: str, tooltip_key: str) -> QPushButton:
        button = QPushButton(objectName="iconButton")
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)  # keep Space for flipping
        button.setIconSize(QSize(16, 16))
        button.setIcon(svg_icon(icon_name, self._colors["text_hint"], 16))
        button.setProperty("tooltip_key", tooltip_key)
        if icon_name == "star":
            button.clicked.connect(self.favorite_clicked.emit)
        elif icon_name == "slash":
            button.clicked.connect(self.ignore_clicked.emit)
        else:
            button.clicked.connect(self.speak_clicked.emit)
        return button

    def _pt(self, base: int) -> int:
        return max(7, round(base * self._zoom))

    def _turn(self) -> None:
        self._side = 1 - self._side
        self._refresh_faces()
        self._flipping = False

    def _refresh_faces(self) -> None:
        word = self._word
        c = self._colors
        status = str(word.get("status") or "").strip()
        self.status_chip.setText(self._status_names.get(status.lower(), status))
        self.status_chip.setVisible(bool(status))
        self._style_status_chip(status)
        self.ignore_btn.setVisible(not srs.is_ignored(status))
        self._style_favorite()
        # the answer side announces itself: caption + divider go accent
        self.caption.setStyleSheet(
            f"color:{c['text_hint'] if self._side == 0 else c['accent']};"
            "background:transparent;"
            f"font-size:{self._pt(9)}pt;font-weight:600;letter-spacing:2px;")

        meanings = [str(m.get("text") or "") for m in word.get("meanings") or []]
        if self._side == 0:
            self.caption.setText(self._langs[0].upper())
            self.word.setText(str(word.get("text") or ""))
            self.word.setStyleSheet(
                f"color:{c['text']};background:transparent;font-weight:700;"
                f"font-size:{self._pt(30)}pt;")
            self.body.setText("")
            self.hint.setText(self._hint_text)
        else:
            self.caption.setText(self._langs[1].upper())
            self.word.setText(meanings[0] if meanings else "—")
            self.word.setStyleSheet(
                f"color:{c['text']};background:transparent;font-weight:700;"
                f"font-size:{self._pt(22)}pt;")
            self.body.setTextFormat(Qt.RichText)
            self.body.setText(self._back_html(word, meanings, c))
            self.hint.setText("")
        self.body.setStyleSheet(
            f"color:{c['text_hint']};background:transparent;font-size:{self._pt(12)}pt;")
        self.hint.setStyleSheet(
            f"color:{c['text_hint']};background:transparent;font-size:{self._pt(9)}pt;")
        self.has_body = bool(self.body.text())
        self.divider.setVisible(self._side == 1 and self.has_body)
        self.divider.setStyleSheet(
            f"background:{c['accent']};border:none;opacity:0.5;")
        self.body_scroll.setVisible(self.has_body)
        self.body_scroll.setStyleSheet(
            "QScrollArea{background:transparent;}"
            "QScrollArea > QWidget > QWidget{background:transparent;}")
        self.body_scroll.refresh()
        self.hint.setVisible(bool(self.hint.text()))
        self.update()

    @staticmethod
    def _back_html(word: dict, meanings: list[str], c: dict) -> str:
        """Centered definition markup: extra meanings, the definition and the
        example sentences, each on its own line."""
        blocks = []
        extra = [m for m in meanings[1:] if m]
        if extra:
            blocks.append(escape(" · ".join(extra)))
        definition = str(word.get("definition") or "").strip()
        if definition:
            blocks.append(escape(definition))
        for example in (word.get("examples") or [])[:2]:
            text = str(example).strip()
            if text:
                blocks.append("•&nbsp;" + escape(text))
        return "<br>".join(f'<p style="margin:0;">{block}</p>' for block in blocks)

    def _style_status_chip(self, status: str) -> None:
        """Paint the chip from the status ramp, so a word looks the same here as
        on its deck tile and in the words table."""
        style = status_style(self._colors, status)
        self.status_chip.setStyleSheet(
            f"color:{style['ink']};"
            f"background:{self._soft(style['ink'], style['fill'])};border:none;"
            f"font-size:{self._pt(9)}pt;font-weight:600;"
            f"padding:{max(2, round(3 * self._zoom))}px "
            f"{max(6, round(10 * self._zoom))}px;border-radius:9px;")

    def _style_favorite(self) -> None:
        favorite = bool(self._word.get("favorite"))
        c = self._colors
        self.favorite_btn.setIcon(svg_icon(
            "star-filled" if favorite else "star",
            c["warning"] if favorite else c["text_hint"], round(16 * self._zoom)))

    @staticmethod
    def _soft(color_hex: str, alpha: int) -> str:
        from PySide6.QtGui import QColor
        color = QColor(color_hex)
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        from PySide6.QtGui import QColor, QPainter, QPen
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(QColor(self._colors["surface"]))
        painter.setPen(QPen(QColor(self._colors["border"]), 1))
        painter.drawRoundedRect(rect, 18, 18)
        painter.end()


# --------------------------------------------------------------------------- #
# Review window
# --------------------------------------------------------------------------- #

class ReviewWindow(QDialog):
    """Flash-card review session over the vocabulary due for study.

    Cards are graded Again / Hard / Good / Easy exactly as the reference
    flashcards do: the first grade of the day is a real review, later ones the
    same day are re-grades, and an Again on a Mastered word flags it for
    relearning instead of silently demoting the label.
    """

    def __init__(self, parent, database, language_manager, localization,
                 colors: dict, source_lang: str | None, target_lang: str | None,
                 settings_manager=None) -> None:
        super().__init__(parent)
        self.database = database
        self.language_manager = language_manager
        self.loc = localization
        self.colors = colors
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.settings_manager = settings_manager

        self.deck: list[dict] = []
        self.index = 0
        self.correct = 0
        self.graded: set[int] = set()
        self.grade_history: dict[int, str] = {}
        self.again_deck: list[dict] = []
        self.drill = False
        self._zoom_step = 0

        self.setModal(True)
        self.setMinimumSize(700, 560)
        self.resize(920, 660)
        self.setStyleSheet(_review_qss(colors))

        self._build_ui()
        self._bind_shortcuts()
        self._apply_zoom()
        self.start_session(self.database.review_queue(source_lang, target_lang, utcnow()))

    # -- UI -------------------------------------------------------------- #

    def _status_names(self) -> dict:
        return {
            "new": self.loc.get("STATUS_NEW"),
            "to learn": self.loc.get("STATUS_TO_LEARN"),
            "reviewing": self.loc.get("STATUS_REVIEWING"),
            "learning": self.loc.get("STATUS_LEARNING"),
            "mastered": self.loc.get("STATUS_MASTERED"),
            "ignored": self.loc.get("STATUS_IGNORED"),
        }

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget()
        self.session_page = self._build_session_page()
        self.complete_page = self._build_complete_page()
        self.stack.addWidget(self.session_page)
        self.stack.addWidget(self.complete_page)
        layout.addWidget(self.stack)

    def _build_session_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 30)
        layout.setSpacing(10)

        top = QHBoxLayout()
        self.progress_label = QLabel("")
        self.correct_label = QLabel("")
        self.end_btn = QPushButton(objectName="iconButton")
        self.end_btn.setCursor(Qt.PointingHandCursor)
        self.end_btn.setFocusPolicy(Qt.NoFocus)
        self.end_btn.setIconSize(QSize(16, 16))
        self.end_btn.setIcon(svg_icon("x", self.colors["text_hint"], 16))
        self.end_btn.setToolTip(self.loc.get("LEARNING_END_TOOLTIP"))
        self.end_btn.clicked.connect(self.accept)
        top.addWidget(self.progress_label)
        top.addStretch(1)
        top.addWidget(self.correct_label)
        top.addSpacing(8)
        top.addWidget(self.end_btn)
        layout.addLayout(top)

        self.slim_bar = SlimBar(self.colors)
        layout.addWidget(self.slim_bar)

        zoom_row = QHBoxLayout()
        zoom_row.setSpacing(2)
        zoom_row.addStretch(1)
        self.zoom_out_btn = self._icon_button("minus", self.loc.get("LEARNING_ZOOM_OUT"))
        self.zoom_reset_btn = QPushButton(objectName="iconButton")
        self.zoom_reset_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_reset_btn.setFocusPolicy(Qt.NoFocus)
        self.zoom_reset_btn.setToolTip(self.loc.get("LEARNING_ZOOM_RESET"))
        self.zoom_reset_btn.clicked.connect(lambda: self._zoom_card("reset"))
        self.zoom_in_btn = self._icon_button("plus", self.loc.get("LEARNING_ZOOM_IN"))
        self.zoom_out_btn.clicked.connect(lambda: self._zoom_card(-1))
        self.zoom_in_btn.clicked.connect(lambda: self._zoom_card(1))
        for button in (self.zoom_out_btn, self.zoom_reset_btn, self.zoom_in_btn):
            zoom_row.addWidget(button)
        layout.addLayout(zoom_row)

        layout.addStretch(1)
        card_row = QHBoxLayout()
        card_row.addStretch(1)
        self.card = Flashcard(self.colors, self._status_names())
        self.card.clicked.connect(self.flip)
        self.card.speak_clicked.connect(self._speak_current)
        self.card.ignore_clicked.connect(self._ignore_current)
        self.card.favorite_clicked.connect(self._toggle_favorite_current)
        self.card_stack = CardStack(self.card, self.colors)
        self.card_stack.setMinimumHeight(230)
        self.card_stack.setMaximumHeight(380)
        card_row.addWidget(self.card_stack, 4)
        card_row.addStretch(1)
        layout.addLayout(card_row)
        layout.addStretch(1)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch(1)
        self.flip_btn = QPushButton(self.loc.get("LEARNING_SHOW_ANSWER"), objectName="Primary")
        self.flip_btn.setCursor(Qt.PointingHandCursor)
        self.flip_btn.clicked.connect(self.flip)
        self.flip_pad = QLabel("")  # keeps the row height stable across the flip
        flip_col = QVBoxLayout()
        flip_col.setSpacing(3)
        flip_col.addWidget(self.flip_btn)
        flip_col.addWidget(self.flip_pad)
        bottom.addLayout(flip_col)

        self._grade_buttons: dict[str, QPushButton] = {}
        self._interval_labels: dict[str, QLabel] = {}
        for grade, key, variant, hint in GRADES:
            button = QPushButton(f"{self.loc.get(key)}  ·  {hint}")
            button.setObjectName(variant)
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(38)
            button.clicked.connect(lambda _=False, g=grade: self._grade(g))
            label = QLabel("", alignment=Qt.AlignCenter)
            label.setObjectName("Muted")
            button.hide()
            label.hide()
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addWidget(button)
            col.addWidget(label)
            bottom.addLayout(col)
            self._grade_buttons[grade] = button
            self._interval_labels[grade] = label
        bottom.addStretch(1)
        layout.addLayout(bottom)
        return page

    def _build_complete_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 30)
        layout.setSpacing(14)
        layout.addStretch(2)

        row = QHBoxLayout()
        row.addStretch(1)
        panel = QFrame()
        panel.setObjectName("ReviewCard")
        panel.setMaximumWidth(560)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(32, 30, 32, 30)
        panel_layout.setSpacing(10)
        row.addWidget(panel, 4)
        row.addStretch(1)

        self.complete_title = QLabel("", alignment=Qt.AlignCenter)
        title_font = self.complete_title.font()
        title_font.setPointSize(title_font.pointSize() + 7)
        title_font.setBold(True)
        self.complete_title.setFont(title_font)
        self.complete_summary = QLabel("", alignment=Qt.AlignCenter)
        self.complete_summary.setWordWrap(True)
        self.complete_breakdown = QLabel("", alignment=Qt.AlignCenter)
        self.complete_breakdown.setTextFormat(Qt.RichText)
        self.complete_breakdown.setVisible(False)
        self.again_button = QPushButton("")
        self.again_button.setCursor(Qt.PointingHandCursor)
        self.again_button.setMinimumHeight(36)
        self.again_button.setVisible(False)
        self.again_button.clicked.connect(self._practice_again)
        self.close_button = QPushButton(self.loc.get("CLOSE"))
        self.close_button.setCursor(Qt.PointingHandCursor)
        self.close_button.setMinimumHeight(36)
        self.close_button.clicked.connect(self.accept)

        panel_layout.addWidget(self.complete_title)
        panel_layout.addWidget(self.complete_summary)
        panel_layout.addWidget(self.complete_breakdown)
        panel_layout.addSpacing(6)
        panel_layout.addWidget(self.again_button, alignment=Qt.AlignCenter)
        panel_layout.addWidget(self.close_button, alignment=Qt.AlignCenter)

        layout.addLayout(row)
        layout.addStretch(3)
        return page

    def _icon_button(self, icon_name: str, tooltip: str) -> QPushButton:
        button = QPushButton(objectName="iconButton")
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.setIconSize(QSize(14, 14))
        button.setIcon(svg_icon(icon_name, self.colors["text_hint"], 14))
        button.setToolTip(tooltip)
        return button

    def _bind_shortcuts(self) -> None:
        def bind(key, slot):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

        bind(Qt.Key_Space, self.flip)
        bind(Qt.Key_1, lambda: self._grade("again"))
        bind(Qt.Key_2, lambda: self._grade("hard"))
        bind(Qt.Key_3, lambda: self._grade("good"))
        bind(Qt.Key_4, lambda: self._grade("easy"))

    # -- Session flow ---------------------------------------------------- #

    def start_session(self, records, drill: bool = False) -> None:
        self.deck = list(records)
        self.index = 0
        self.correct = 0
        self.graded = set()
        self.grade_history = {}
        self.again_deck = []
        self.drill = bool(drill)
        if not self.deck:
            self._show_empty()
            return
        self.stack.setCurrentWidget(self.session_page)
        self._show_card(0)

    def _show_card(self, i: int) -> None:
        self.index = max(0, min(i, len(self.deck) - 1))
        word = self.deck[self.index]
        source_label = self.language_manager.name(word["source_lang"])
        target_label = self.language_manager.name(word["target_lang"])
        self.card.set_card(word, source_label, target_label,
                           self.loc.get("LEARNING_HINT_FLIP"))
        self.card_stack.set_depth(len(self.deck) - self.index - 1)
        self.flip_btn.show()
        for button in self._grade_buttons.values():
            button.hide()
        for label in self._interval_labels.values():
            label.setText("")
            label.hide()
        self._update_header()
        self.slim_bar.set_progress(self.index + 1, len(self.deck), dict(self.grade_history))

    def flip(self) -> None:
        if not self.deck or self.stack.currentWidget() is not self.session_page:
            return
        if self.card.side == 1:
            return
        self.card.flip()
        self.flip_btn.hide()
        for button in self._grade_buttons.values():
            button.show()
        self._refresh_grade_previews()

    def _refresh_grade_previews(self) -> None:
        """Show each grade button's real consequence — the interval SM-2 would
        schedule for the current card — underneath it."""
        word = self.deck[self.index]
        wid = word["id"]
        if wid in self.graded:
            for label in self._interval_labels.values():
                label.setText("")
            return
        before = self.database.get_progress(wid)
        for grade, label in self._interval_labels.items():
            try:
                days = srs.CREDITS.schedule(wid, before, grade)["interval_days"]
                label.setText(interval_text(days, self.loc))
            except Exception:
                label.setText("")
            label.show()

    def _grade(self, grade: str) -> None:
        if not self.deck or self.stack.currentWidget() is not self.session_page:
            return
        word = self.deck[self.index]
        wid = word["id"]
        if wid in self.graded:
            return
        now = datetime.now(timezone.utc)
        before = self.database.get_progress(wid)
        state = srs.CREDITS.schedule(wid, before, grade, now)

        status = word.get("status") or srs.STATUS_NEW
        if srs.lapses_on_grade(status, grade):
            # Again on a Mastered word is the user saying they have forgotten it.
            status = srs.STATUS_TO_LEARN
        elif srs.is_correct_grade(grade):
            # A wrong answer never promotes.
            mapped = srs.status_from_progress(state["review_count"], state["interval_days"])
            target = srs.promotion_target(status, mapped)
            if target:
                status = target

        self.database.record_grade(wid, state, status,
                                   now.isoformat(timespec="seconds"), grade=grade)
        srs.CREDITS.record(wid, before, grade, now)
        self.graded.add(wid)
        self.grade_history[self.index] = grade
        word["status"] = status
        if srs.is_correct_grade(grade):
            self.correct += 1
        self._update_header()
        self.slim_bar.set_progress(self.index + 1, len(self.deck), dict(self.grade_history))

        if self.index + 1 < len(self.deck):
            self._show_card(self.index + 1)
        else:
            self._complete()

    def _practice_again(self) -> None:
        """Re-run just the Again cards of the session that finished.

        They were graded earlier today, so ``srs.CREDITS`` scores the drill as
        re-grades rather than fresh reviews."""
        records = list(self.again_deck)
        if records:
            self.start_session(records, drill=True)

    def _speak_current(self) -> None:
        if not self.deck or self.settings_manager is None:
            return
        word = self.deck[self.index]
        try:
            from services import speak_word
            speak_word(word["text"], word["source_lang"], self.language_manager,
                       self.settings_manager)
        except Exception:
            pass

    def _ignore_current(self) -> None:
        if not self.deck:
            return
        word = self.deck[self.index]
        self.database.update_word(word["id"], status=srs.STATUS_IGNORED)
        word["status"] = srs.STATUS_IGNORED
        self.graded.add(word["id"])
        self.grade_history[self.index] = "ignored"
        if self.index + 1 < len(self.deck):
            self._show_card(self.index + 1)
        else:
            self._complete()

    def _toggle_favorite_current(self) -> None:
        if not self.deck:
            return
        word = self.deck[self.index]
        favorite = not bool(word.get("favorite"))
        self.database.update_word(word["id"], favorite=favorite)
        word["favorite"] = int(favorite)
        self.card.refresh_status()

    def _update_header(self) -> None:
        self.progress_label.setText(
            self.loc.get("LEARNING_CARD_OF", current=self.index + 1, total=len(self.deck)))
        self.correct_label.setText(self.loc.get("LEARNING_CORRECT_COUNT", n=self.correct))

    def _complete(self) -> None:
        total = len(self.deck)
        self.complete_summary.setText(
            self.loc.get("LEARNING_SESSION_CORRECT_SUMMARY", n=self.correct, total=total))
        counts = Counter(self.grade_history.values())
        dots = {
            "again": self.colors["rating_again_text"],
            "hard": self.colors["rating_hard_text"],
            "good": self.colors["rating_good_text"],
            "easy": self.colors["rating_easy_text"],
        }
        parts = [
            f'<span style="color:{dots[grade]};">●</span> '
            f"{self.loc.get(key)}: {counts[grade]}"
            for grade, key, _variant, _hint in GRADES if counts.get(grade)
        ]
        self.complete_breakdown.setText("&nbsp;&nbsp;&nbsp;".join(parts))
        self.complete_breakdown.setVisible(bool(parts))

        self.again_deck = [self.deck[i] for i in sorted(self.grade_history)
                           if self.grade_history[i] == "again"]
        self.again_button.setText(
            self.loc.get("LEARNING_PRACTICE_AGAIN", n=len(self.again_deck)))
        self.again_button.setVisible(bool(self.again_deck))

        cleared = self.drill and not self.again_deck
        self.complete_title.setText(
            self.loc.get("LEARNING_HARD_CLEARED") if cleared
            else self.loc.get("LEARNING_SESSION_COMPLETE"))
        self.stack.setCurrentWidget(self.complete_page)

    def _show_empty(self) -> None:
        self.complete_title.setText(self.loc.get("LEARNING_EMPTY_TITLE"))
        self.complete_summary.setText(self.loc.get("LEARNING_EMPTY_TEXT"))
        self.complete_breakdown.setVisible(False)
        self.complete_breakdown.setText("")
        self.again_button.setVisible(False)
        self.stack.setCurrentWidget(self.complete_page)

    # -- Zoom ------------------------------------------------------------ #

    def _zoom(self) -> float:
        return 1.0 + ZOOM_STEP * self._zoom_step

    def _zoom_card(self, delta) -> None:
        new = 0 if delta == "reset" else max(
            ZOOM_MIN, min(ZOOM_MAX, self._zoom_step + delta))
        if new == self._zoom_step:
            return
        self._zoom_step = new
        self._apply_zoom()

    def _apply_zoom(self) -> None:
        z = self._zoom()
        self.card.set_zoom(z)
        self.card_stack.setMaximumSize(round(640 * z), round(380 * z))
        self.card_stack.setMinimumHeight(round(230 * min(z, 1.0)))
        for button in self._grade_buttons.values():
            button.setMinimumWidth(round(104 * z))
        for label in (self.flip_pad, *self._interval_labels.values()):
            label.setFixedHeight(round(15 * z))
        self.zoom_reset_btn.setText(f"{round(z * 100)}%")
        self.zoom_out_btn.setEnabled(self._zoom_step > ZOOM_MIN)
        self.zoom_in_btn.setEnabled(self._zoom_step < ZOOM_MAX)

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if (event.modifiers() & Qt.ControlModifier
                and self.stack.currentWidget() is self.session_page):
            delta = event.angleDelta().y()
            if delta:
                self._zoom_card(1 if delta > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if (event.modifiers() & Qt.ControlModifier
                and self.stack.currentWidget() is self.session_page):
            delta = {Qt.Key_Plus: 1, Qt.Key_Equal: 1, Qt.Key_Minus: -1,
                     Qt.Key_Underscore: -1, Qt.Key_0: "reset"}.get(event.key())
            if delta is not None:
                self._zoom_card(delta)
                event.accept()
                return
        super().keyPressEvent(event)


def _review_qss(colors: dict) -> str:
    def rating(name: str, bg_key: str, text_key: str) -> str:
        bg, text = colors[bg_key], colors[text_key]
        return f"""
            QPushButton#{name} {{
                background: {bg}; color: {text}; border: 1px solid {colors['border']};
            }}
            QPushButton#{name}:hover, QPushButton#{name}:focus {{
                background: {bg}; border-color: {text};
            }}
            QPushButton#{name}:pressed {{ background: {colors['track']}; }}
        """

    rating_styles = "".join([
        rating("Again", "rating_again_bg", "rating_again_text"),
        rating("Hard", "rating_hard_bg", "rating_hard_text"),
        rating("Good", "rating_good_bg", "rating_good_text"),
        rating("Easy", "rating_easy_bg", "rating_easy_text"),
    ])
    return f"""
        QDialog {{ background-color: {colors['background']}; color: {colors['text']}; }}
        QLabel {{ color: {colors['text']}; background: transparent; }}
        QLabel#Muted {{ color: {colors['text_hint']}; }}
        QFrame#ReviewCard {{
            background-color: {colors['surface']};
            border: 1px solid {colors['border']};
            border-radius: 16px;
        }}
        QPushButton {{ border: 1px solid {colors['border']}; border-radius: 8px;
                       padding: 8px 16px; color: #FFFFFF;
                       background-color: {colors['button_primary']}; }}
        QPushButton#Primary {{ background-color: {colors['button_primary']}; }}
        QPushButton:hover {{ background-color: {colors['button_primary_hover']}; }}
        QPushButton:pressed {{ background-color: {colors['button_primary_pressed']}; }}
        QPushButton#iconButton {{ background: transparent; border: none; padding: 4px; }}
        QPushButton#iconButton:hover {{ background: {colors['track']}; border-radius: 6px; }}
    """ + rating_styles
