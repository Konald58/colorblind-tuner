"""What a session hands to the page, and what it concludes."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from colorblind_tuner.color import Axis, Patch, Side
from colorblind_tuner.filters import FilterState
from colorblind_tuner.model import Deficiency, Estimate
from colorblind_tuner.staircase import Threshold

if TYPE_CHECKING:
    from colorblind_tuner.naming import Naming

Answer = str  # a side, or a color name when naming
StepKind = Literal["trial", "name", "switch_filter", "break", "result"]
Verdict = Literal["recommend", "none", "normal", "mixed", "cancelled"]


@dataclass(frozen=True)
class Candidate:
    kind: Deficiency
    strength: float
    # This computer has no Intensity slider, so the filter has one strength.
    fixed: bool = False


@dataclass(frozen=True)
class Tried:
    """One setting's quick test, against the scores without a filter."""

    candidate: Candidate
    gain: float  # doublings of what could be seen on the weak line
    harmed: bool  # the other line got clearly worse
    weak: Axis
    other: Axis


@dataclass(frozen=True)
class Comparison:
    """Thresholds measured fresh, without the filter and with the best setting."""

    judged: tuple[Axis, ...]  # their mean gain decides
    guarded: tuple[Axis, ...]  # none of these may get clearly worse
    off: dict[Axis, Threshold]
    on: dict[Axis, Threshold]


@dataclass(frozen=True)
class Result:
    verdict: Verdict
    estimate: Estimate | None = None
    baseline: dict[Axis, Threshold] | None = None
    best: Candidate | None = None
    comparison: Comparison | None = None
    pair_off: int | None = None
    pair_on: int | None = None
    state: FilterState | None = None
    tried: tuple[Tried, ...] = ()
    namings: tuple["Naming", ...] = ()
    natural: "Naming | None" = None  # the setting whose colors keep their names
    natural_state: FilterState | None = None
    readings: int = 1  # how many times the red and green lines went into the baseline
    reason: str = ""  # why a run was stopped, when it was not the person's choice


@dataclass(frozen=True)
class Step:
    kind: StepKind
    id: str
    title: str = ""
    progress: str = ""
    feedback: str = ""  # practice only
    patches: tuple[Patch, ...] = ()
    wait_seconds: int = 0
    instructions: tuple[str, ...] = ()
    result: Result | None = None
    swatch: tuple[int, int, int] | None = None
    # Never sent to the page: the color's usual name, the target's side, what was tested.
    name: str = ""
    side: Side | None = None
    axis: Axis | None = None
    level: float = 0.0
