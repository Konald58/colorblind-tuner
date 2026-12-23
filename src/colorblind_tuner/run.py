"""One complete run: measure, try filter settings, check the best one.

The flow is a generator. It yields a Step, and is sent back the side that was
picked (None for "cannot tell", or to acknowledge a pause). It depends only on the
random numbers and the answers, so the same answers always lead to the same place.
"""

import math
import random
from collections import Counter
from collections.abc import Callable, Generator
from dataclasses import replace

from colorblind_tuner import model, naming
from colorblind_tuner.color import AXES, SIDES, Axis, Side
from colorblind_tuner.filters import Filter, FilterState, recommended_state
from colorblind_tuner.staircase import CEILING, Staircase, Threshold, combine
from colorblind_tuner.steps import Answer, Candidate, Comparison, Result, Step, StepKind, Tried
from colorblind_tuner.wording import MAX_STRENGTH, MIN_STRENGTH, manual_steps, off_steps, system

ADAPT_SECONDS = 20
STRENGTHS = (0.25, 0.5, 0.75, 1.0)
REFINE_STEP = 0.125
MAX_OTHER_LOSS = 0.58
MIN_CONFIRMED_GAIN = 0.5
PAIR_TRIALS = 12
# Shades this far apart, as a share of the person's own score, are right about half the time.
PAIR_LEVEL = 0.8
# Simulated: below this strength more measuring never tells protan from deutan.
SECOND_LOOK_FROM = 0.45
# Two easy pairs that differ in several ways at once, then a softer one. Never scored.
PRACTICE = (("#5B7FC4", "#A8935A"), ("#A8935A", "#5B7FC4"), ("#7487A8", "#968C70"))
# Average answers per staircase, simulated.
FULL_ANSWERS, SHORT_ANSWERS = 26.5, 17.8

# Settings whose color names are checked, besides no filter and the best one.
NAMING_STRENGTHS = (0.25, 0.5)

RED_GREEN: tuple[Axis, ...] = ("protan", "deutan")
NO_FILTER = "This part is measured without a filter."
PRACTICE_DONE = (
    "That was the practice. From here on nobody tells you if you are right. Every time you "
    "do well it gets harder, until you cannot tell. That is meant to happen: it is how the "
    "test finds your limit. When you cannot see it, press Space."
)

Flow = Generator[Step, Answer | None, object]


class Run:
    def __init__(
        self,
        screen: Filter,
        rng: random.Random,
        trial_field: Callable,
        pair_field: Callable,
        fixed: bool = False,
    ) -> None:
        self.screen = screen
        self.fixed = fixed
        # Settings per filter type, extra ones near the best, and color naming rounds.
        self._per_kind, self._extra, self._rounds = (1, 0, 2) if fixed else (4, 2, 4)
        self.previous = screen.read()
        self.candidate: Candidate | None = None
        # While replaying saved answers nobody sees the patches, so they are not drawn.
        self.replaying = False
        self._rng = rng
        self._trial_field = trial_field
        self._pair_field = pair_field
        self._noted = False
        self._ahead: Counter = Counter()
        self._stairs: dict[Axis, Staircase] = {}
        self._asks_left = 0

    def remaining(self) -> tuple[float, int]:
        """(answers, filter changes) still to come, as far as can be known now."""
        now = sum(_expected(stair) for stair in self._stairs.values()) + self._asks_left
        later = (
            self._ahead["full"] * FULL_ANSWERS
            + self._ahead["short"] * SHORT_ANSWERS
            + self._ahead["pair"] * PAIR_TRIALS
            + self._ahead["name"] * len(naming.SWATCHES)
        )
        return now + later, self._ahead["switch"]

    def _still_ahead(self, kinds: int) -> Counter:
        """Everything after the first scores, when this many filter types get tried."""
        tries = self._per_kind * kinds + self._extra
        return Counter(
            full=4, short=2 * tries, pair=2, name=self._rounds, switch=tries + 4 + self._rounds
        )

    def state(self) -> FilterState:
        """The filter this moment of the run needs."""
        return self._state_for(self.candidate)

    def _state_for(self, candidate: Candidate | None) -> FilterState:
        if candidate is None:
            return replace(self.previous, enabled=False)
        return recommended_state(candidate.kind, candidate.strength)

    def instructions(self) -> tuple[str, ...]:
        """What to set by hand. Empty when the filter can be set directly."""
        if not self.screen.manual:
            return ()
        if self.candidate is None:
            return (NO_FILTER, *off_steps())
        return tuple(manual_steps(self.candidate))

    def step(self, kind: StepKind, **fields: object) -> Step:
        return Step(kind, f"{self._rng.getrandbits(64):016x}", **fields)

    def flow(self) -> Flow:
        result = yield from self._examine()
        self.screen.write(self.previous)
        yield self.step("result", result=result)

    def _draw(self, field: Callable, *args: object) -> tuple:
        # Its own generator, so skipping the drawing does not change what comes next.
        rng = random.Random(self._rng.getrandbits(64))  # nosec B311
        return () if self.replaying else tuple(field(*args, rng))

    def _examine(self) -> Flow:
        self._ahead = self._still_ahead(kinds=2) + Counter(full=5, switch=1)
        yield from self._switch(None)
        yield from self._practice()
        first = yield from self._measure(
            {axis: Staircase.full() for axis in AXES}, "Part 1 of 5: without a filter"
        )
        estimate, baseline, readings = yield from self._second_look(first)
        if estimate.kind in ("normal", "mixed"):
            return Result(estimate.kind, estimate, baseline, readings=readings)
        weak, other = _axes(estimate.kind, baseline)
        judged, guarded = _confirm_axes(estimate.kind, weak, other)
        tried = yield from self._tune(estimate, baseline, weak, other)
        best = _best(tried)
        comparison = None
        if best is not None:
            comparison = yield from self._confirm(best, judged, guarded)
            estimate = _final_estimate(estimate, baseline, readings, comparison)
        pair_off, pair_on = yield from self._pair_check(best, weak, baseline[weak])
        helped = comparison is not None and helps(comparison)
        namings = (yield from self._names(best)) if helped else ()
        natural = _natural(namings, best, tried) if helped else None
        return Result(
            "recommend" if helped else "none",
            estimate,
            baseline,
            best,
            comparison,
            pair_off,
            pair_on,
            recommended_state(best.kind, best.strength) if helped else None,
            tried=tuple(tried),
            readings=readings,
            namings=namings,
            natural=natural,
            natural_state=self._state_for(natural.candidate) if natural else None,
        )

    def _names(self, best: Candidate) -> Flow:
        """The same color names asked without a filter, with gentle settings and the best one."""
        strengths = () if self.fixed else NAMING_STRENGTHS
        gentle = [Candidate(best.kind, s) for s in strengths if s < best.strength]
        order: list[Candidate | None] = [None, *gentle, best]
        self._rng.shuffle(order)
        self._ahead = Counter(name=len(order), switch=len(order))
        found = []
        for number, candidate in enumerate(order, start=1):
            label = f"Part 5 of 5: naming colors, {number} of {len(order)}"
            yield from self._pause(label)
            yield from self._switch(candidate)
            found.append((yield from self._name_block(label, candidate)))
        return tuple(found)

    def _name_block(self, label: str, candidate: Candidate | None) -> Flow:
        self._ahead -= Counter(name=1)
        shown = naming.swatches(self._rng)
        missed = []
        for number, (name, rgb) in enumerate(shown):
            self._asks_left = len(shown) - number
            said = yield self.step("name", progress=label, swatch=rgb, name=name)
            if said != name:
                missed.append((name, said if said in naming.NAMES else "not sure"))
        self._asks_left = 0
        return naming.Naming(candidate, len(shown) - len(missed), tuple(missed))

    def _practice(self) -> Flow:
        """Until two of three are right, at most twice. Never scored."""
        feedback = ""
        for _ in range(2):
            correct = 0
            for number, (target, ground) in enumerate(PRACTICE, start=1):
                side = self._rng.choice(SIDES)
                picked = yield self.step(
                    "trial",
                    progress=f"Practice {number} of {len(PRACTICE)}. This does not count.",
                    feedback=feedback,
                    patches=self._draw(self._pair_field, target, ground, side),
                    side=side,
                )
                correct += picked == side
                feedback = "Right." if picked == side else f"Not quite. It was {_where(side)}."
            if correct >= 2:
                break
        yield self.step("break", title="Now the real test", progress=PRACTICE_DONE)

    def _second_look(self, first: dict[Axis, Threshold]) -> Flow:
        """(estimate, scores, readings). Measures red and green again when that can settle it."""
        estimate = model.estimate(first)
        kinds = 2 if estimate.ambiguous else 1
        self._ahead = self._still_ahead(kinds)
        if estimate.kind in ("normal", "mixed"):
            self._ahead = Counter()
        if not estimate.ambiguous or estimate.severity < SECOND_LOOK_FROM:
            return estimate, first, 1
        self._ahead["full"] += 2
        yield from self._pause(
            "red-weak and green-weak look alike in your answers so far, "
            "so those two are measured once more"
        )
        again = yield from self._measure(
            {axis: Staircase.full() for axis in RED_GREEN}, "Part 1 of 5: a second look"
        )
        both = {**first, **{axis: combine(first[axis], again[axis]) for axis in RED_GREEN}}
        estimate = model.estimate(both, 2)
        if estimate.kind in ("normal", "mixed"):
            self._ahead = Counter()
        elif not estimate.ambiguous:
            self._ahead -= Counter(short=2 * self._per_kind, switch=self._per_kind)
        return estimate, both, 2

    def _switch(self, candidate: Candidate | None) -> Flow:
        self.candidate = candidate
        self.screen.write(self.state())
        self._ahead -= Counter(switch=1)
        steps = self.instructions()
        if steps and not self._noted:
            steps = (system().note_step, *steps)
        self._noted = True
        yield self.step("switch_filter", wait_seconds=ADAPT_SECONDS, instructions=steps)

    def _pause(self, progress: str) -> Flow:
        yield self.step("break", progress=progress)

    def _measure(self, stairs: dict[Axis, Staircase], label: str) -> Flow:
        length = "full" if next(iter(stairs.values())).is_full else "short"
        self._ahead -= Counter({length: len(stairs)})
        self._stairs = stairs
        while open_axes := [axis for axis, stair in self._stairs.items() if not stair.done]:
            axis = self._rng.choice(open_axes)
            side = self._rng.choice(SIDES)
            level = self._stairs[axis].level
            picked = yield self._trial(label, axis, level, side)
            answered = self._stairs[axis].answer(picked == side)
            self._stairs = {**self._stairs, axis: answered}
        return {axis: stair.result() for axis, stair in self._stairs.items()}

    def _trial(self, label: str, axis: Axis, level: float, side: Side) -> Step:
        return self.step(
            "trial",
            progress=label,
            patches=self._draw(self._trial_field, axis, level, side),
            side=side,
            axis=axis,
            level=level,
        )

    def _tune(
        self, estimate: model.Estimate, baseline: dict[Axis, Threshold], weak: Axis, other: Axis
    ) -> Flow:
        """Every setting tried, in the order tried."""
        kinds = RED_GREEN if estimate.ambiguous else (estimate.kind,)
        queue = self._settings(kinds)
        self._rng.shuffle(queue)
        tried = yield from self._try(queue, baseline, (weak, other))
        best = _best(tried)
        if best is None:
            self._ahead = Counter(pair=1, switch=1)
            return tried
        nearby = self._nearby(best)
        count = len(nearby)
        self._ahead = Counter(
            full=4, short=2 * count, pair=2, name=self._rounds, switch=4 + self._rounds + count
        )
        return tried + (yield from self._try(nearby, baseline, (weak, other)))

    def _settings(self, kinds: tuple[Axis, ...]) -> list[Candidate]:
        if self.fixed:
            return [Candidate(kind, MAX_STRENGTH, fixed=True) for kind in kinds]
        return [Candidate(kind, strength) for kind in kinds for strength in STRENGTHS]

    def _nearby(self, best: Candidate) -> list[Candidate]:
        if self.fixed:
            return []
        return [
            Candidate(best.kind, strength)
            for strength in (best.strength - REFINE_STEP, best.strength + REFINE_STEP)
            if MIN_STRENGTH <= strength <= MAX_STRENGTH
        ]

    def _try(
        self, queue: list[Candidate], baseline: dict[Axis, Threshold], axes: tuple[Axis, Axis]
    ) -> Flow:
        """Short test of each setting, noting those that made the other line worse."""
        weak, other = axes
        tried = []
        for number, candidate in enumerate(queue, start=1):
            label = f"Part 2 of 5: trying settings, {number} of {len(queue)} in this round"
            yield from self._pause(label)
            yield from self._switch(candidate)
            stairs = {axis: Staircase.short(2 * baseline[axis].value) for axis in (weak, other)}
            scores = yield from self._measure(stairs, label)
            gain = _log_ratio(baseline[weak], scores[weak])
            harmed = _log_ratio(scores[other], baseline[other]) > MAX_OTHER_LOSS
            tried.append(Tried(candidate, gain, harmed, weak, other))
        return tried

    def _confirm(
        self, best: Candidate, judged: tuple[Axis, ...], guarded: tuple[Axis, ...]
    ) -> Flow:
        order: list[Candidate | None] = [None, best]
        self._rng.shuffle(order)
        axes = tuple(dict.fromkeys(judged + guarded))
        fresh = {}
        for number, candidate in enumerate(order, start=1):
            label = f"Part 3 of 5: checking the result, {number} of 2"
            yield from self._pause(label)
            yield from self._switch(candidate)
            fresh[candidate] = yield from self._measure(
                {axis: Staircase.full() for axis in axes}, label
            )
        return Comparison(judged, guarded, fresh[None], fresh[best])

    def _pair_check(self, best: Candidate | None, weak: Axis, score: Threshold) -> Flow:
        """Shades a little closer than the person could tell apart without a filter."""
        level = min(CEILING, PAIR_LEVEL * score.value)
        order: list[Candidate | None] = [None] if best is None else [None, best]
        self._rng.shuffle(order)
        counts = {}
        for number, candidate in enumerate(order, start=1):
            label = f"Part 4 of 5: two close shades, {number} of {len(order)}"
            yield from self._pause(label)
            yield from self._switch(candidate)
            counts[candidate] = yield from self._pair_block(label, weak, level)
        return counts[None], counts[best] if best else None

    def _pair_block(self, label: str, axis: Axis, level: float) -> Flow:
        self._ahead -= Counter(pair=1)
        self._stairs = {}
        correct = 0
        for number in range(PAIR_TRIALS):
            self._asks_left = PAIR_TRIALS - number
            side = self._rng.choice(SIDES)
            picked = yield self._trial(label, axis, level, side)
            correct += picked == side
        self._asks_left = 0
        return correct


def _expected(stair: Staircase) -> float:
    if stair.done:
        return 0
    per_reversal = (FULL_ANSWERS if stair.is_full else SHORT_ANSWERS) / stair.max_reversals
    return min(
        stair.max_trials - stair.trials,
        per_reversal * (stair.max_reversals - len(stair.reversals)),
    )


def _where(side: Side) -> str:
    return {"up": "at the top", "down": "at the bottom"}.get(side, f"on the {side}")


def _best(tried: list[Tried]) -> Candidate | None:
    """The most promising setting, or None if every one harmed the other line."""
    harmless = [item for item in tried if not item.harmed]
    return max(harmless, key=lambda item: item.gain).candidate if harmless else None


def _natural(
    namings: tuple[naming.Naming, ...], best: Candidate, tried: list[Tried]
) -> naming.Naming:
    """The setting closest to how other people name colors. A harmful one never counts."""
    return naming.truest(
        namings, best, {item.candidate: item.gain for item in tried if not item.harmed}
    )


def _final_estimate(
    estimate: model.Estimate,
    baseline: dict[Axis, Threshold],
    readings: int,
    comparison: Comparison,
) -> model.Estimate:
    """Count the fresh no-filter scores too, when they cover both red and green."""
    if not all(axis in comparison.off for axis in RED_GREEN):
        return estimate
    pooled = {
        **baseline,
        **{axis: combine(*[baseline[axis]] * readings, comparison.off[axis]) for axis in RED_GREEN},
    }
    final = model.estimate(pooled, readings + 1)
    return final if final.kind in RED_GREEN else estimate


def _axes(kind: model.Kind, baseline: dict[Axis, Threshold]) -> tuple[Axis, Axis]:
    """(axis to improve, axis that must not get worse)."""
    if kind == "tritan":
        return "tritan", "protan"
    return max(("protan", "deutan"), key=lambda axis: baseline[axis].value), "tritan"


def _confirm_axes(
    kind: model.Kind, weak: Axis, other: Axis
) -> tuple[tuple[Axis, ...], tuple[Axis, ...]]:
    """(lines whose mean gain decides, lines that must not get worse) for the fresh check."""
    if kind == "tritan":
        return (weak,), (other,)
    return RED_GREEN, RED_GREEN


def _log_ratio(top: Threshold, bottom: Threshold) -> float:
    return math.log2(top.value / bottom.value)


def helps(comparison: Comparison) -> bool:
    """Judged on the fresh measurements only, never on the scores used to pick."""
    off, on = comparison.off, comparison.on
    gains = [_log_ratio(off[axis], on[axis]) for axis in comparison.judged]
    harmed = any(_log_ratio(on[axis], off[axis]) > MAX_OTHER_LOSS for axis in comparison.guarded)
    return not harmed and sum(gains) / len(gains) >= MIN_CONFIRMED_GAIN
