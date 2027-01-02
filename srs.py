"""SM-2 spaced repetition for flashcard grading (pure, Qt-free, testable).

A four-button, Anki-style grading scale (see ``GRADES``):

    Again ("I could not recall it")-> interval reset to 1 day, ease -0.20
    Hard                           -> interval x ease x 0.5,   ease -0.05
    Good                           -> interval x ease,         ease +0.10
    Easy                           -> interval x ease x 1.5,   ease +0.15

The three recalled grades grow the interval from the previous one times the
ease factor; Again is a lapse that snaps the interval back to a day. Only a
word's first grade of the day is a review. Later ones the same day (a
hard-words drill, another session) are re-grades (see :func:`regrade`): no time
has passed, so neither the interval nor the ease grows.

Ease is clamped to [1.3, 2.5] (it never grows past its starting value) and
intervals cap at ten years. The status a card maps to reads the interval it has
earned, not how many answers it has had: Learning from ``LEARNING_INTERVAL_DAYS``
and Mastered from ``MASTERED_INTERVAL_DAYS``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

# Canonical familiarity statuses (shared with database.py).
STATUS_NEW = "New"
STATUS_TO_LEARN = "To Learn"
STATUS_REVIEWING = "Reviewing"
STATUS_LEARNING = "Learning"
STATUS_MASTERED = "Mastered"
STATUS_IGNORED = "Ignored"

# Increasing familiarity ladder. ``To Learn`` and ``Ignored`` sit off it on
# purpose: nothing promotes onto them and nothing promotes off them.
LADDER = [STATUS_NEW, STATUS_REVIEWING, STATUS_LEARNING, STATUS_MASTERED]
_RANK = {name: i for i, name in enumerate(LADDER)}

# Every status the app offers, in canonical order.
ALL_STATUSES = (STATUS_NEW, STATUS_TO_LEARN, STATUS_REVIEWING,
                STATUS_LEARNING, STATUS_MASTERED, STATUS_IGNORED)

# Offered in the order the grade buttons appear: Again, Hard, Good, Easy.
GRADES = ("again", "hard", "good", "easy")

# Per-grade effect on the schedule. ``correct`` marks a successful recall,
# ``growth`` multiplies ``interval x ease`` for a card that already has history,
# ``ease_delta`` moves the ease factor, and ``new_interval`` is the interval a
# never-graded card earns the first time.
_GRADE_EFFECT = {
    "again": {"correct": False, "growth": 0.0, "ease_delta": -0.20, "new_interval": 1},
    "hard": {"correct": True, "growth": 0.5, "ease_delta": -0.05, "new_interval": 1},
    "good": {"correct": True, "growth": 1.0, "ease_delta": 0.10, "new_interval": 2},
    "easy": {"correct": True, "growth": 1.5, "ease_delta": 0.15, "new_interval": 4},
}


def is_correct_grade(grade: str) -> bool:
    """Whether ``grade`` is a successful recall (everything but Again)."""
    return bool(_GRADE_EFFECT.get(grade, {}).get("correct"))


INITIAL_EASE = 2.5
MAX_EASE = 2.5
MIN_EASE = 1.3
MAX_INTERVAL_DAYS = 3650
LEARNING_INTERVAL_DAYS = 7
MASTERED_INTERVAL_DAYS = 21

# The ease a lapse pulls a word down *to*, so its interval regrows slowly. A
# ceiling rather than a fixed drop, because a lapse can follow a Hard grade
# that has already taken 0.2 off: subtracting again would punish one click
# twice. A word already below it is only rescheduled, not pushed lower.
LAPSE_EASE = 1.9


def rank(status) -> int | None:
    """Zero-based position on the ladder, or ``None`` for anything off it."""
    if not isinstance(status, str):
        return None
    return _RANK.get(status.strip().title())


def is_ignored(status) -> bool:
    """Whether ``status`` is the ignored rung, however it is cased."""
    if not isinstance(status, str):
        return False
    return status.strip().lower() == "ignored"


def is_to_learn(status) -> bool:
    """Whether ``status`` is the relearn rung, however it is cased."""
    if not isinstance(status, str):
        return False
    return status.strip().lower() == "to learn"


def is_studiable(status) -> bool:
    """Whether a word with ``status`` may appear in a practice session."""
    return not is_ignored(status)


# The lowest rung the relearn flag is offered on. A Reviewing word is already in
# short-interval rotation and its ease is already under the gate ``lapse`` pulls
# down to, so the flag has nothing to do below Learning.
LAPSABLE_FROM = STATUS_LEARNING


def can_lapse(status) -> bool:
    """Whether "I have forgotten this" is a meaningful thing to say about a word."""
    r = rank(status)
    return r is not None and r >= _RANK[LAPSABLE_FROM]


def apply_grade(card, grade: str, now: datetime | None = None) -> dict:
    """Return the next scheduling state after grading a card.

    ``card`` is the current ``srs_progress`` row as a dict (or ``None`` /
    ``review_count == 0`` for a word never graded before). Returns the full
    replacement row: ``{ease_factor, interval_days, next_review, review_count,
    correct_count}``.
    """
    if grade not in _GRADE_EFFECT:
        raise ValueError(f"unknown grade: {grade!r}")
    now = now or datetime.now()
    effect = _GRADE_EFFECT[grade]
    correct = effect["correct"]

    if not card or int(card.get("review_count") or 0) == 0:
        interval = effect["new_interval"]
        ease = INITIAL_EASE
        review_count = 1
        correct_count = 1 if correct else 0
    else:
        ease = float(card.get("ease_factor") or INITIAL_EASE)
        interval = int(card.get("interval_days") or 1)
        review_count = int(card["review_count"]) + 1
        correct_count = int(card.get("correct_count") or 0)
        if correct:
            correct_count += 1
            interval = int(interval * ease * effect["growth"])
        else:
            interval = 1
        ease = min(max(ease + effect["ease_delta"], MIN_EASE), MAX_EASE)

    interval = max(1, min(interval, MAX_INTERVAL_DAYS))
    return {
        "ease_factor": round(ease, 4),
        "interval_days": interval,
        "next_review": (now + timedelta(days=interval)).isoformat(timespec="seconds"),
        "review_count": review_count,
        "correct_count": correct_count,
    }


def regrade(card, grade: str, now: datetime | None = None,
            credit: bool = True) -> dict:
    """Return the scheduling state for a word graded again in the same sitting.

    No time has passed since its last grade, so there is nothing for ease to
    multiply: Again resets to one day, Good and Hard keep the interval, and Easy
    lifts a one-day reset to two. Ease and ``review_count`` stay as the sitting's
    first grade left them. ``credit`` adds a correct recall — a day counts at
    most one.
    """
    if grade not in _GRADE_EFFECT:
        raise ValueError(f"unknown grade: {grade!r}")
    now = now or datetime.now()
    card = card or {}
    interval = int(card.get("interval_days") or 1)
    if grade == "again":
        interval = 1
    elif grade == "easy":
        interval = max(interval, 2)
    interval = max(1, min(interval, MAX_INTERVAL_DAYS))
    correct_count = int(card.get("correct_count") or 0)
    if credit and _GRADE_EFFECT[grade]["correct"]:
        correct_count += 1
    return {
        "ease_factor": round(float(card.get("ease_factor") or INITIAL_EASE), 4),
        "interval_days": interval,
        "next_review": (now + timedelta(days=interval)).isoformat(timespec="seconds"),
        "review_count": int(card.get("review_count") or 0),
        "correct_count": correct_count,
    }


def parse_progress_ts(value):
    """Parse a progress timestamp to an aware UTC datetime, or None.

    Accepts SQLite ``CURRENT_TIMESTAMP`` strings (UTC, space-separated) and
    ISO timestamps with an offset.
    """
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace(" ", "T").replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _local_date(now: datetime):
    return (now.astimezone() if now.tzinfo else now).date()


def graded_today(card, now: datetime | None = None) -> bool:
    """Whether ``card`` was last graded on ``now``'s local calendar day.

    ``last_reviewed`` is UTC — SQLite ``CURRENT_TIMESTAMP`` without an offset,
    or an offset stamp — unlike the naive local ``next_review``.
    """
    if not card or int(card.get("review_count") or 0) == 0:
        return False
    reviewed = parse_progress_ts(card.get("last_reviewed"))
    if reviewed is None:
        return False
    return reviewed.astimezone().date() == _local_date(now or datetime.now())


class RecallCredits:
    """Which words already had today's correct recall counted.

    Process memory only. A same-day re-grade it knows nothing about — after a
    restart, or graded first on another device — gets no credit, so a word can
    miss one but never gets two.
    """

    def __init__(self):
        self._days = {}  # word id -> (local date, credited)

    def schedule(self, wid, card, grade: str, now: datetime | None = None) -> dict:
        """The row grading ``wid`` now would write; records nothing."""
        now = now or datetime.now()
        if not graded_today(card, now):
            return apply_grade(card, grade, now)
        return regrade(card, grade, now, credit=not self._credited(str(wid), now))

    def record(self, wid, card, grade: str, now: datetime | None = None) -> None:
        """Note a written grade. ``card`` is the row as it was *before* it."""
        now = now or datetime.now()
        credited = graded_today(card, now) and self._credited(str(wid), now)
        self._days[str(wid)] = (_local_date(now), credited or is_correct_grade(grade))

    def _credited(self, wid, now):
        day, credited = self._days.get(wid, (None, True))
        return credited if day == _local_date(now) else True


CREDITS = RecallCredits()


def lapse(card, now: datetime | None = None) -> dict:
    """Return the scheduling state for a word the user says they have forgotten.

    Due immediately, interval back to one day so it maps to Reviewing, and ease
    capped at ``LAPSE_EASE`` so the interval has to regrow slowly instead of
    snapping back to Mastered in a couple of correct grades. The counters are
    left untouched.
    """
    now = now or datetime.now()
    ease = float((card or {}).get("ease_factor") or INITIAL_EASE)
    return {
        "ease_factor": round(max(min(ease, LAPSE_EASE), MIN_EASE), 4),
        "interval_days": 1,
        "next_review": now.isoformat(timespec="seconds"),
        "review_count": int((card or {}).get("review_count") or 0),
        "correct_count": int((card or {}).get("correct_count") or 0),
    }


def lapses_on_grade(status, grade: str) -> bool:
    """Whether ``grade`` on a word at ``status`` means "I have forgotten this".

    Only an Again grade on the top rung. Statuses never demote, so the label
    would keep saying Mastered while the user has just said the opposite.
    """
    return (grade == "again"
            and rank(status) == len(LADDER) - 1)


def seconds_until_due(next_review, now: datetime | None = None) -> float | None:
    """Seconds from ``now`` until a ``next_review`` stamp, or None if unusable.

    The stamp comes in two shapes: naive local time, written by
    :func:`apply_grade` here, and UTC with an offset. Callers must not subtract
    one from the other blindly — mixing the two raises TypeError.
    """
    try:
        due = datetime.fromisoformat(
            str(next_review or "").replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        return None
    now = now or datetime.now()
    if due.tzinfo is None and now.tzinfo is not None:
        now = now.astimezone().replace(tzinfo=None)
    elif due.tzinfo is not None and now.tzinfo is None:
        now = now.astimezone()  # a naive `now` is local time
    return (due - now).total_seconds()


def status_from_progress(review_count: int, interval_days: int) -> str:
    """The familiarity status a card's scheduling state maps to."""
    if int(review_count or 0) == 0:
        return STATUS_NEW
    if int(interval_days or 0) >= MASTERED_INTERVAL_DAYS:
        return STATUS_MASTERED
    if int(interval_days or 0) >= LEARNING_INTERVAL_DAYS:
        return STATUS_LEARNING
    return STATUS_REVIEWING


def promotion_target(current, mapped: str):
    """Return the status ``current`` should be promoted to given the SM-2
    mapping ``mapped``, or ``None`` to leave it unchanged.

    Never demotes; only promotes. ``"To Learn"`` counts as promotable at New
    rank — the user is actively studying it. ``Ignored`` and custom statuses
    stay untouched.
    """
    key = (current or "").strip()
    if key.lower() in ("", "new", "to learn"):
        current_rank = 0
    elif key in LADDER:
        current_rank = LADDER.index(key)
    else:
        return None
    mapped_rank = LADDER.index(mapped) if mapped in LADDER else 0
    if mapped_rank > current_rank:
        return mapped
    return None
