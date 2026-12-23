"""Simulated four-choice observers."""

import math
import random
from functools import cache

from colorblind_tuner import color, model

CHANCE = 0.25
SLOPE = 3
# Two-down-one-up settles where p(correct) = 0.707, so that is what "threshold" means here.
_AT_THRESHOLD = -math.log(1 - (math.sqrt(0.5) - CHANCE) / (1 - CHANCE))


def is_correct(level: float, threshold: float, rng: random.Random) -> bool:
    scaled = _AT_THRESHOLD * (level / threshold) ** SLOPE
    return rng.random() < CHANCE + (1 - CHANCE) * (1 - math.exp(-scaled))


def answer(step, thresholds, rng: random.Random):
    """The side a person with these thresholds picks. Pair trials are guesses."""
    correct = (
        rng.random() < CHANCE
        if step.axis is None
        else is_correct(step.level, thresholds[step.axis], rng)
    )
    return step.side if correct else None


def usual_name(step, _state):
    return step.name


def drive(
    session, filter_, helped, rng: random.Random, stop_after: int = 100_000, says=usual_name
) -> list:
    """Answer steps until the result. `helped(state)` gives thresholds under a filter."""
    steps = [session.next()]
    while steps[-1].kind != "result" and len(steps) <= stop_after:
        step = steps[-1]
        side = answer(step, helped(filter_.read()), rng) if step.kind == "trial" else None
        if step.kind == "name":
            side = says(step, filter_.read())
        assert session.answer(step.id, side)
        steps.append(session.next())
    return steps


def brightness_pick(patches, kind: str, severity: float) -> str:
    """The side chosen by someone who sees only how bright each wedge looks to them.

    Brightness is the luminance of the Machado-simulated color. They pick the
    wedge whose average differs most from the average of the other three.
    """
    means = {}
    for side in color.SIDES:
        seen = [
            _seen_luminance(p.rgb, kind, severity)
            for p in patches
            if color.in_target(p.x, p.y, side)
        ]
        means[side] = sum(seen) / len(seen)
    total = sum(means.values())
    return max(means, key=lambda side: abs(means[side] - (total - means[side]) / 3))


@cache
def _seen_luminance(rgb, kind: str, severity: float) -> float:
    linear = tuple(color.srgb_decode(channel / 255) for channel in rgb)
    return color.multiply(color.RGB_TO_XYZ, model.simulate(linear, kind, severity))[1]


def brightness_score(axis: str, excursion: float, kind: str, trials: int, seed: int) -> float:
    rng = random.Random(seed)
    correct = 0
    for _ in range(trials):
        side = rng.choice(color.SIDES)
        patches = color.trial_patches(axis, excursion, side, rng)
        correct += brightness_pick(patches, kind, 0.8) == side
    return correct / trials
