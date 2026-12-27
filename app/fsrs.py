"""FSRS-style spaced repetition scheduler for CKA Arena labs and active micro-drills.

Uses the FSRS power-law forgetting curve R(t, S) = (1 + F * t / S)^C with simplified
CKA-tuned stability/difficulty update rules (not the full FSRS-4.5 optimizer).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import time

# FSRS-style power-law forgetting curve parameters:
# R(t, S) = (1 + F * t / S)^C where R(S, S) = 0.90
F = 19.0 / 81.0
C = -0.5
TARGET_RETENTION = 0.90
MIN_STABILITY = 0.25
MAX_INTERVAL_DAYS = 60.0


@dataclass(frozen=True)
class FSRSState:
    stability: float = 1.0
    difficulty: float = 5.0
    reps: int = 0
    lapses: int = 0
    last_reviewed_at: float | None = None


@dataclass(frozen=True)
class FSRSResult:
    stability: float
    difficulty: float
    reps: int
    lapses: int
    retrievability: float
    interval_days: float
    next_review_at: float


def retrievability(stability_days: float, elapsed_days: float) -> float:
    """Estimate current recall probability in [0.0, 1.0] for an item."""
    s = max(MIN_STABILITY, float(stability_days or 1.0))
    t = max(0.0, float(elapsed_days or 0.0))
    return round(float((1.0 + F * t / s) ** C), 4)


def interval_for_retention(
    stability_days: float,
    target_retention: float = TARGET_RETENTION,
) -> float:
    """Compute days until recall drops to target_retention."""
    s = max(MIN_STABILITY, float(stability_days or 1.0))
    r = max(0.70, min(0.97, float(target_retention)))
    raw = (s / F) * ((r ** (1.0 / C)) - 1.0)
    return round(max(MIN_STABILITY, min(MAX_INTERVAL_DAYS, raw)), 2)


def schedule(
    state: FSRSState | None,
    rating: int,
    *,
    elapsed_days: float | None = None,
    now: float | None = None,
    target_retention: float = TARGET_RETENTION,
) -> FSRSResult:
    """Update stability/difficulty and compute next review timestamp for rating in {1,2,3,4}."""
    ts = float(now if now is not None else time.time())
    r_int = max(1, min(4, int(rating)))
    st = state or FSRSState()

    if elapsed_days is not None:
        elapsed = max(0.0, float(elapsed_days))
    elif st.last_reviewed_at is not None:
        elapsed = max(0.0, (ts - float(st.last_reviewed_at)) / 86400.0)
    else:
        elapsed = 0.0

    prev_s = max(MIN_STABILITY, float(st.stability or 1.0))
    prev_d = max(1.0, min(10.0, float(st.difficulty or 5.0)))
    cur_r = 1.0 if st.reps == 0 else retrievability(prev_s, elapsed)

    if r_int == 1:  # Again (lapse / failed)
        new_d = min(10.0, prev_d + 0.9)
        new_s = max(MIN_STABILITY, prev_s * 0.35 if st.reps > 0 else 0.5)
        new_lapses = int(st.lapses) + 1
        new_reps = int(st.reps) + 1
        interval = MIN_STABILITY
    elif r_int == 2:  # Hard (correct with friction/slowness)
        new_d = min(10.0, prev_d + 0.35)
        if st.reps == 0:
            new_s = 1.1
        else:
            new_s = min(MAX_INTERVAL_DAYS, max(1.0, prev_s * 1.2))
        new_lapses = int(st.lapses)
        new_reps = int(st.reps) + 1
        interval = max(1.0, interval_for_retention(new_s, target_retention))
    elif r_int == 3:  # Good
        new_d = max(1.0, prev_d - 0.1)
        if st.reps == 0:
            new_s = 2.0
        else:
            gain = 0.18 * (11.0 - new_d) * (prev_s ** -0.15) * (math.exp(0.9 * (1.0 - cur_r)) - 1.0)
            grown = prev_s * (1.0 + max(0.35, gain))
            floor = max(1.5, prev_s * 1.6) if st.reps < 3 else max(1.2, prev_s * 1.35)
            new_s = min(MAX_INTERVAL_DAYS, max(floor, grown))
        new_lapses = int(st.lapses)
        new_reps = int(st.reps) + 1
        interval = max(1.0, interval_for_retention(new_s, target_retention))
    else:  # 4 = Easy (fast, clean first-try)
        new_d = max(1.0, prev_d - 0.45)
        if st.reps == 0:
            new_s = 3.5
        else:
            gain = 0.18 * (11.0 - new_d) * (prev_s ** -0.15) * (math.exp(0.9 * (1.0 - cur_r)) - 1.0)
            grown = prev_s * (1.0 + max(0.60, gain * 1.35))
            floor = max(2.2, prev_s * 2.0) if st.reps < 3 else max(1.5, prev_s * 1.7)
            new_s = min(MAX_INTERVAL_DAYS, max(floor, grown))
        new_lapses = int(st.lapses)
        new_reps = int(st.reps) + 1
        interval = max(1.0, interval_for_retention(new_s, target_retention))

    return FSRSResult(
        stability=round(new_s, 3),
        difficulty=round(new_d, 2),
        reps=new_reps,
        lapses=new_lapses,
        retrievability=round(cur_r, 4),
        interval_days=round(interval, 2),
        next_review_at=ts + interval * 86400.0,
    )
