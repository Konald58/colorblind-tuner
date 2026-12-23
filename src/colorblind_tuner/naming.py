"""Do colors keep the names other people give them? The closest thing to seeing as they do.

Swatches sit close to the most agreed-on examples of the basic color names, half of them
softened toward gray. The names are assumed, not measured on this screen.
"""

import math
import random
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal, get_args

from colorblind_tuner.steps import Candidate

ColorName = Literal["red", "orange", "yellow", "green", "blue", "purple", "pink", "brown", "gray"]
NAMES: tuple[ColorName, ...] = get_args(ColorName)

SWATCHES: tuple[tuple[ColorName, tuple[int, int, int]], ...] = (
    ("red", (214, 28, 28)),
    ("red", (190, 52, 48)),
    ("orange", (245, 124, 20)),
    ("orange", (226, 132, 62)),
    ("yellow", (245, 222, 40)),
    ("green", (40, 160, 50)),
    ("green", (92, 150, 88)),
    ("blue", (40, 90, 210)),
    ("purple", (126, 50, 165)),
    ("pink", (250, 140, 190)),
    ("brown", (110, 66, 28)),
    ("gray", (146, 146, 146)),
)
JITTER = 6
# Scores this close can be luck, so the more helpful setting wins.
CLOSE = 1
SAME = 1.15  # ratios closer to 1 than this are called about the same


@dataclass(frozen=True)
class Naming:
    """How one setting did. `missed` pairs what others say with what the person said."""

    candidate: Candidate | None  # None: no filter
    right: int
    missed: tuple[tuple[ColorName, str], ...] = ()


def swatches(rng: random.Random) -> list[tuple[ColorName, tuple[int, int, int]]]:
    """All of them in a new order, each a little different, so none can be memorized."""
    order = rng.sample(SWATCHES, len(SWATCHES))
    return [
        (name, tuple(min(255, max(0, part + shift)) for part in rgb))
        for name, rgb in order
        for shift in (rng.randint(-JITTER, JITTER),)
    ]


def truest(namings: Collection[Naming], best: Candidate, gains: dict[Candidate, float]) -> Naming:
    """The most names right. Among near ties: the best setting, then the most helpful one.

    Only `best` passed the full check. A gentle setting has one short test, in `gains`, and
    is left out when that showed no help. No filter is always allowed.
    """
    worth = {
        **{c: gain for c, gain in gains.items() if gain >= math.log2(SAME)},
        None: 0.0,
        best: math.inf,
    }
    namings = [naming for naming in namings if naming.candidate in worth]
    top = max(naming.right for naming in namings)
    near = [naming for naming in namings if naming.right >= top - CLOSE]
    return max(near, key=lambda n: (worth[n.candidate], n.right))
