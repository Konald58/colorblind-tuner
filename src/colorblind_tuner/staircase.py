"""Two-correct-harder, one-miss-easier staircase. Immutable: answering returns a new one."""

import math
from dataclasses import dataclass, replace

FLOOR = 0.002
CEILING = 0.11
BIG_STEP = 2.0
SMALL_STEP = math.sqrt(2)
MISSES_AT_CEILING_LIMIT = 3
FULL_REVERSALS = 8


@dataclass(frozen=True)
class Threshold:
    value: float
    at_limit: bool


def combine(*thresholds: Threshold) -> Threshold:
    """The average of several readings, on the ratio scale thresholds live on."""
    mean = math.exp(math.fsum(math.log(t.value) for t in thresholds) / len(thresholds))
    return Threshold(mean, any(t.at_limit for t in thresholds))


@dataclass(frozen=True)
class Staircase:
    level: float
    max_reversals: int
    max_trials: int
    averaged: int
    streak: int = 0
    direction: int = 0
    reversals: tuple[float, ...] = ()
    trials: int = 0
    ceiling_misses: int = 0

    @classmethod
    def full(cls) -> "Staircase":
        return cls(level=CEILING, max_reversals=FULL_REVERSALS, max_trials=40, averaged=6)

    @classmethod
    def short(cls, start: float) -> "Staircase":
        level = min(CEILING, max(FLOOR, start))
        return cls(level=level, max_reversals=6, max_trials=24, averaged=4)

    @property
    def is_full(self) -> bool:
        return self.max_reversals == FULL_REVERSALS

    @property
    def at_limit(self) -> bool:
        return self.ceiling_misses >= MISSES_AT_CEILING_LIMIT

    @property
    def done(self) -> bool:
        return (
            self.at_limit
            or len(self.reversals) >= self.max_reversals
            or self.trials >= self.max_trials
        )

    def answer(self, correct: bool) -> "Staircase":
        if self.done:
            raise ValueError("staircase is finished")
        missed_at_ceiling = not correct and self.level >= CEILING
        counted = replace(
            self,
            trials=self.trials + 1,
            ceiling_misses=self.ceiling_misses + missed_at_ceiling,
        )
        if not correct:
            return counted._move(+1)
        if self.streak == 0:
            return replace(counted, streak=1)
        return counted._move(-1)

    def _move(self, direction: int) -> "Staircase":
        """A move blocked by the floor or ceiling is not a direction, so never a reversal."""
        blocked = self.level >= CEILING if direction > 0 else self.level <= FLOOR
        if blocked:
            return replace(self, streak=0)
        reversals = self.reversals
        if self.direction and direction != self.direction:
            reversals = (*reversals, self.level)
        factor = SMALL_STEP if reversals else BIG_STEP
        level = min(CEILING, max(FLOOR, self.level * factor**direction))
        return replace(self, level=level, streak=0, direction=direction, reversals=reversals)

    def result(self) -> Threshold:
        if self.at_limit:
            return Threshold(CEILING, True)
        levels = self.reversals[-self.averaged :] or (self.level,)
        return Threshold(math.prod(levels) ** (1 / len(levels)), False)
