"""How far along a run is, and how long the rest takes at this person's speed."""

import statistics
from collections import deque

from colorblind_tuner.run import ADAPT_SECONDS

USUAL_SECONDS = 3.0
LONGEST_SECONDS = 20.0  # anything slower was a pause, not a hard question
ENOUGH = 5
# The wait for the eyes, plus pressing Continue on the break before it.
CHANGE_SECONDS = ADAPT_SECONDS + 4


class Pace:
    def __init__(self) -> None:
        self._recent: deque[float] = deque(maxlen=40)
        self._share = 0.0

    def add(self, seconds: float) -> None:
        if 0 < seconds <= LONGEST_SECONDS:
            self._recent.append(seconds)

    def describe(self, answered: int, answers_left: float, changes_left: int) -> dict:
        """The share done never goes down, even when the test turns out longer."""
        typical = USUAL_SECONDS
        if len(self._recent) >= ENOUGH:
            typical = statistics.median(self._recent)
        total = answered + answers_left
        self._share = max(self._share, answered / total if total else 0.0)
        minutes = round((answers_left * typical + changes_left * CHANGE_SECONDS) / 60)
        left = "About a minute left" if minutes <= 1 else f"About {minutes} minutes left"
        return {"share": round(self._share, 3), "left": left}
