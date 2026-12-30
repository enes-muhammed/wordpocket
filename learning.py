"""Vocabulary learning with spaced repetition.

The scheduling algorithm is intentionally isolated from the UI so it can be
replaced later without touching the interface. A simplified SM-2 variant with
four grades (forgot / hard / remembered / easy) is used, which is well suited to
short vocabulary review sessions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from database import (
    STATUS_LEARNING,
    STATUS_MASTERED,
    STATUS_NEW,
    STATUS_REVIEW,
)

# Stable rating identifiers (the UI labels live in localization.py).
RATING_FORGOT = "forgot"
RATING_HARD = "hard"
RATING_REMEMBERED = "remembered"
RATING_EASY = "easy"
RATINGS = (RATING_FORGOT, RATING_HARD, RATING_REMEMBERED, RATING_EASY)


@dataclass
class CardState:
    due_at: str | None = None
    interval_days: float = 0.0
    ease: float = 2.5
    reps: int = 0
    lapses: int = 0


@dataclass
class ReviewOutcome:
    due_at: str
    interval_days: float
    ease: float
    reps: int
    lapses: int
    status: str


class SM2Scheduler:
    """Bounded interval growth using a per-card, persistent ease multiplier.

    Ease is a compact memory-strength proxy. Successful reviews multiply the
    previous interval by a grade-specific factor. A lapse resets the interval
    to a short relearning step and lowers the multiplier.
    """

    MIN_EASE = 1.3
    MAX_EASE = 3.5
    REVIEW_THRESHOLD = 7.0      # days: below -> "learning"
    MASTERY_THRESHOLD = 30.0    # days: at/above -> "mastered"
    RELEARN_DELAY = timedelta(minutes=10)

    def schedule(self, state: CardState, rating: str,
                 now: datetime | None = None) -> ReviewOutcome:
        now = now or datetime.now(timezone.utc)
        if rating not in RATINGS:
            raise ValueError(f"Unknown rating: {rating}")
        ease = min(self.MAX_EASE, max(self.MIN_EASE, state.ease or 2.5))
        reps = state.reps or 0
        interval = state.interval_days or 0.0
        lapses = state.lapses or 0

        if rating == RATING_FORGOT:
            delay = self.RELEARN_DELAY.total_seconds()
            if reps == 0 and lapses and 0 < interval < 0.25:
                delay = max(60, min(delay, interval * 86400 * 0.65))
            reps = 0
            interval = delay / 86400
            lapses += 1
            ease = max(self.MIN_EASE, ease - 0.20)
            due = now + timedelta(seconds=delay)
        else:
            delta, scale, initial = {
                RATING_HARD: (-0.15, 0.52, 0.5),
                RATING_REMEMBERED: (0.0, 0.75, 1.0),
                RATING_EASY: (0.15, 0.95, 2.0),
            }[rating]
            ease = min(self.MAX_EASE, max(self.MIN_EASE, ease + delta))
            factor = min(2.6, max(1.1, ease * scale))
            reps += 1
            if reps == 1 and lapses and interval < 0.25:
                interval = {RATING_HARD: 0.05, RATING_REMEMBERED: 0.25, RATING_EASY: 0.5}[rating]
            elif reps == 1:
                interval = initial * min(1.25, ease / 2.5)
            else:
                interval = min(3650.0, interval * factor)
            interval = round(interval, 2)
            due = now + timedelta(days=interval)

        return ReviewOutcome(
            due_at=due.isoformat(),
            interval_days=interval,
            ease=round(ease, 3),
            reps=reps,
            lapses=lapses,
            status=STATUS_LEARNING if rating == RATING_FORGOT else self.status_for(reps, interval),
        )

    def status_for(self, reps: int, interval_days: float) -> str:
        if reps <= 0:
            return STATUS_NEW
        if interval_days < self.REVIEW_THRESHOLD:
            return STATUS_LEARNING
        # The legacy status denotes a long interval. These cards remain due
        # for review like every other card.
        return STATUS_MASTERED if interval_days >= self.MASTERY_THRESHOLD else STATUS_REVIEW


def state_from_word(word: dict) -> CardState:
    return CardState(
        due_at=word.get("due_at"),
        interval_days=word.get("interval_days") or 0.0,
        ease=word.get("ease") or 2.5,
        reps=word.get("reps") or 0,
        lapses=word.get("lapses") or 0,
    )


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
        if due <= now:
            return localization.get("DUE_TODAY")
        return localization.get("DUE_TODAY")
    if delta_days == 1:
        return localization.get("DUE_TOMORROW")
    return localization.get("DUE_IN_DAYS", days=delta_days)


# --------------------------------------------------------------------------- #
# Review window
# --------------------------------------------------------------------------- #

class ReviewWindow(QDialog):
    """Flash-card style review session over the due vocabulary."""

    def __init__(self, parent, database, language_manager, localization,
                 colors: dict, source_lang: str, target_lang: str) -> None:
        super().__init__(parent)
        self.database = database
        self.language_manager = language_manager
        self.loc = localization
        self.colors = colors
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.scheduler = SM2Scheduler()

        self.queue: list[dict] = []
        self.correct = 0
        self.wrong = 0
        self.total = 0
        self.answered = False

        self.setWindowTitle(self.loc.get("LEARNING_TITLE"))
        self.setModal(True)
        self.setMinimumSize(560, 460)
        self.setStyleSheet(_review_qss(colors))

        self._build_ui()
        self._load_queue()
        self._show_next()

    # -- UI -------------------------------------------------------------- #

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)

        title = QLabel(self.loc.get("LEARNING_TITLE"))
        title.setAlignment(Qt.AlignCenter)
        font = title.font()
        font.setPointSize(font.pointSize() + 5)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)

        self.subtitle = QLabel("")
        self.subtitle.setAlignment(Qt.AlignCenter)
        self.subtitle.setStyleSheet(f"color: {self.colors['text_hint']};")
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

        self.card = QFrame()
        self.card.setObjectName("ReviewCard")
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(24, 26, 24, 26)
        card_layout.setSpacing(14)

        self.lang_label = QLabel("")
        self.lang_label.setAlignment(Qt.AlignCenter)
        self.lang_label.setStyleSheet(f"color: {self.colors['text_hint']}; font-size: 9pt;")
        card_layout.addWidget(self.lang_label)

        self.word_label = QLabel("")
        self.word_label.setAlignment(Qt.AlignCenter)
        self.word_label.setWordWrap(True)
        word_font = self.word_label.font()
        word_font.setPointSize(word_font.pointSize() + 16)
        word_font.setBold(True)
        self.word_label.setFont(word_font)
        card_layout.addWidget(self.word_label)

        self.answer_label = QLabel("")
        self.answer_label.setAlignment(Qt.AlignCenter)
        self.answer_label.setWordWrap(True)
        answer_font = self.answer_label.font()
        answer_font.setPointSize(answer_font.pointSize() + 4)
        self.answer_label.setFont(answer_font)
        self.answer_label.setStyleSheet(f"color: {self.colors['text']}; font-weight: bold;")
        self.answer_label.hide()
        card_layout.addWidget(self.answer_label)

        layout.addWidget(self.card, 1)

        self.controls = QHBoxLayout()
        self.controls.setSpacing(10)
        layout.addLayout(self.controls)

        self.progress_label = QLabel("")
        self.progress_label.setAlignment(Qt.AlignCenter)
        self.progress_label.setStyleSheet(f"color: {self.colors['text_hint']}; font-size: 9pt;")
        layout.addWidget(self.progress_label)

        self._show_answer_button = QPushButton(self.loc.get("LEARNING_SHOW_ANSWER"))
        self._show_answer_button.setObjectName("Primary")
        self._show_answer_button.setCursor(Qt.PointingHandCursor)
        self._show_answer_button.setMinimumHeight(38)
        self._show_answer_button.clicked.connect(self._reveal_answer)
        self.controls.addWidget(self._show_answer_button)

        self._rating_buttons: list[QPushButton] = []
        for rating, key, variant in (
            (RATING_FORGOT, "RATING_FORGOT", "danger"),
            (RATING_HARD, "RATING_HARD", "warning"),
            (RATING_REMEMBERED, "RATING_REMEMBERED", "success"),
            (RATING_EASY, "RATING_EASY", "primary"),
        ):
            button = QPushButton(self.loc.get(key))
            button.setObjectName(variant.capitalize())
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(38)
            button.clicked.connect(lambda _=False, r=rating: self._rate(r))
            button.hide()
            self.controls.addWidget(button)
            self._rating_buttons.append(button)

    # -- Session flow ---------------------------------------------------- #

    def _load_queue(self) -> None:
        from database import utcnow

        self.queue = self.database.review_queue(utcnow(), self.source_lang, self.target_lang)
        self.total = len(self.queue)

    def _show_next(self) -> None:
        self.answered = False
        self.answer_label.hide()
        self._show_answer_button.show()
        for button in self._rating_buttons:
            button.hide()

        if not self.queue:
            self._show_empty()
            return

        word = self.queue[0]
        self.word_label.setText(word["text"])
        self.lang_label.setText(
            f"{self.language_manager.name(word['source_lang'])} → "
            f"{self.language_manager.name(word['target_lang'])}"
        )
        self.subtitle.setText(self.loc.get("LEARNING_QUESTION_HINT"))
        self._update_progress()

    def _reveal_answer(self) -> None:
        if not self.queue:
            return
        word = self.queue[0]
        meanings = word.get("meanings") or []
        text = ", ".join(m["text"] for m in meanings) if meanings else "—"
        self.answer_label.setText(text)
        self.answer_label.show()
        self.subtitle.setText(self.loc.get("RATING_HINT"))
        self._show_answer_button.hide()
        for button in self._rating_buttons:
            button.show()
        self.answered = True

    def _rate(self, rating: str) -> None:
        if not self.queue:
            return
        word = self.queue.pop(0)
        state = state_from_word(word)
        outcome = self.scheduler.schedule(state, rating)

        self.database.record_review(word["id"], rating, state.due_at, outcome,
                                    datetime.now(timezone.utc).isoformat())

        if rating != RATING_FORGOT:
            self.correct += 1
        else:
            self.wrong += 1

        self._show_next()

    def _show_empty(self) -> None:
        if self.total and self.correct + self.wrong > 0:
            self.subtitle.setText(self.loc.get("LEARNING_SESSION_DONE"))
            self.word_label.setText(self.loc.get("SUCCESS"))
            self.lang_label.setText(self.loc.get("LEARNING_SESSION_SUMMARY", total=self.total))
        else:
            self.word_label.setText("")
            self.lang_label.setText("")
            self.subtitle.setText(self.loc.get("LEARNING_EMPTY_TEXT"))
        self.answer_label.hide()
        self._show_answer_button.hide()
        for button in self._rating_buttons:
            button.hide()
        self.progress_label.setText("")
        self._ensure_close_button()

    def _ensure_close_button(self) -> None:
        if getattr(self, "_close_button", None):
            return
        self._close_button = QPushButton(self.loc.get("CLOSE"))
        self._close_button.setCursor(Qt.PointingHandCursor)
        self._close_button.setMinimumHeight(38)
        self._close_button.clicked.connect(self.accept)
        self.controls.addWidget(self._close_button)

    def _update_progress(self) -> None:
        self.progress_label.setText(
            self.loc.get("LEARNING_PROGRESS",
                         remaining=len(self.queue), correct=self.correct, wrong=self.wrong)
        )


def _review_qss(colors: dict) -> str:
    rating_styles = ""
    for name in ("Danger", "Warning", "Success"):
        key = name.lower()
        rating_styles += f"""
            QPushButton#{name} {{
                background: {colors[f'rating_{key}_bg']};
                color: {colors[f'rating_{key}_text']};
                border: 1px solid {colors['border']};
            }}
            QPushButton#{name}:hover, QPushButton#{name}:focus {{
                border-color: {colors[f'rating_{key}_text']};
            }}
            QPushButton#{name}:pressed {{ background: {colors['track']}; }}
        """
    return f"""
        QDialog {{ background-color: {colors['background']}; color: {colors['text']}; }}
        QLabel {{ color: {colors['text']}; background: transparent; }}
        QFrame#ReviewCard {{
            background-color: {colors['surface']};
            border: 1px solid {colors['border']};
            border-radius: 8px;
        }}
        QPushButton {{ border: 1px solid {colors['border']}; border-radius: 4px; padding: 8px 16px;
                       color: #FFFFFF; background-color: {colors['button_primary']}; }}
        QPushButton#Primary {{ background-color: {colors['button_primary']}; }}
        QPushButton:hover {{ background-color: {colors['button_primary_hover']}; }}
        QPushButton:pressed {{ background-color: {colors['button_primary_pressed']}; }}
        QPushButton:focus {{ border: 1px solid {colors['text']}; }}
        QPushButton#Primary:hover {{ background-color: {colors['button_primary_hover']}; }}
        QPushButton#Primary {{ background-color: {colors['button_primary']}; }}
    """ + rating_styles
