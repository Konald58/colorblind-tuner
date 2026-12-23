"""Finished runs and the unfinished one, kept in files only this user can read."""

import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import get_args

from colorblind_tuner.color import AXES, SIDES, Axis
from colorblind_tuner.filters import TYPE_CODES
from colorblind_tuner.naming import NAMES
from colorblind_tuner.staircase import CEILING, Threshold
from colorblind_tuner.steps import Answer, Candidate, Result, Verdict
from colorblind_tuner.store import write_atomic

log = logging.getLogger(__name__)

# Raise this when the order or number of questions changes: old answers no longer fit.
PROGRESS_VERSION = 1
MAX_READINGS = 10  # a run has 1 or 2; more means a damaged file

Scores = dict[Axis, Threshold]

DAMAGE = (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError)


@dataclass(frozen=True)
class Progress:
    seed: int
    answers: tuple[Answer | None, ...]
    step_id: str
    started: str
    fixed: bool = False  # this computer has no Intensity slider


@dataclass(frozen=True)
class PastRun:
    finished: datetime
    verdict: Verdict
    baseline: Scores
    readings: int = 1
    best: Candidate | None = None
    off: Scores | None = None  # the fresh check, without and with the best setting
    on: Scores | None = None
    # Intensity of the true-color setting. 0 is no filter, None is not measured.
    natural: float | None = None
    # When the test began. Tells one test saved twice from two tests.
    started: str = ""


def past_run(result: Result, finished: datetime, started: str = "") -> PastRun:
    comparison = result.comparison
    return PastRun(
        finished,
        result.verdict,
        result.baseline,
        result.readings,
        result.best,
        comparison.off if comparison else None,
        comparison.on if comparison else None,
        _natural_strength(result),
        started,
    )


def _natural_strength(result: Result) -> float | None:
    if result.natural is None:
        return None
    return result.natural.candidate.strength if result.natural.candidate else 0.0


def _pack(scores: Scores | None) -> dict | None:
    return scores and {axis: [t.value, t.at_limit] for axis, t in scores.items()}


def _unpack(data: dict | None, complete: bool = False) -> Scores | None:
    if data is None and not complete:
        return None
    if not set(data) <= set(AXES) or (complete and set(data) != set(AXES)):
        raise ValueError("unknown or missing color line")
    scores = {axis: Threshold(float(value), limit) for axis, (value, limit) in data.items()}
    for score in scores.values():
        in_range = math.isfinite(score.value) and 0 < score.value <= CEILING * 1.001
        if not in_range or type(score.at_limit) is not bool:
            raise ValueError("score out of range")
    return scores


def _to_line(run: PastRun) -> str:
    best = run.best and [run.best.kind, run.best.strength, run.best.fixed]
    return json.dumps(
        {
            "finished": run.finished.isoformat(timespec="seconds"),
            "verdict": run.verdict,
            "baseline": _pack(run.baseline),
            "readings": run.readings,
            "best": best,
            "off": _pack(run.off),
            "on": _pack(run.on),
            "natural": run.natural,
            "started": run.started,
        }
    )


def _candidate(kind: str, strength: float, fixed: bool = False) -> Candidate:
    """Runs from before Windows support have no third value."""
    if type(fixed) is not bool:
        raise ValueError("bad slider flag")
    return Candidate(kind, float(strength), fixed)


def _from_line(line: str) -> PastRun:
    data = json.loads(line)
    finished = datetime.fromisoformat(data["finished"])
    if finished.tzinfo is None or data["verdict"] not in get_args(Verdict):
        raise ValueError("unknown time zone or verdict")
    if type(data["readings"]) is not int or not 1 <= data["readings"] <= MAX_READINGS:
        raise ValueError("bad reading count")
    best = data["best"] and _candidate(*data["best"])
    if best and (best.kind not in TYPE_CODES or not 0 <= best.strength <= 1):
        raise ValueError("unknown setting")
    off, on = _unpack(data["off"]), _unpack(data["on"])
    if (off is None) != (on is None) or (off and set(off) != set(on)):
        raise ValueError("half a comparison")
    baseline = _unpack(data["baseline"], complete=True)
    natural = data.get("natural")
    if natural is not None and not (type(natural) in (int, float) and 0 <= natural <= 1):
        raise ValueError("unknown true-color setting")
    started = data.get("started", "")
    if type(started) is not str:
        raise ValueError("bad start time")
    return PastRun(
        finished,
        data["verdict"],
        baseline,
        data["readings"],
        best or None,
        off,
        on,
        natural,
        started,
    )


class Records:
    def __init__(self, folder: Path) -> None:
        self.runs_path = folder / "runs.jsonl"
        self.progress_path = folder / "progress.json"

    def add_run(self, run: PastRun) -> None:
        """Everything already in the file stays, including lines this version cannot read."""
        if run.started and any(run.started == other.started for other in self.runs()):
            return
        try:
            earlier = self.runs_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            earlier = ""
        if earlier and not earlier.endswith("\n"):
            earlier += "\n"
        write_atomic(self.runs_path, f"{earlier}{_to_line(run)}\n")

    def runs(self) -> list[PastRun]:
        """Oldest first. A damaged line is skipped, not fatal."""
        try:
            lines = self.runs_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            log.warning("Could not read saved runs at %s: %s", self.runs_path, error)
            return []
        found = []
        for number, line in enumerate(lines, start=1):
            try:
                found.append(_from_line(line))
            except DAMAGE as error:
                log.warning("Skipping line %d of %s: %s", number, self.runs_path, error)
        return sorted(found, key=lambda run: run.finished)

    def save_progress(self, progress: Progress) -> None:
        data = {
            "version": PROGRESS_VERSION,
            "seed": progress.seed,
            "answers": progress.answers,
            "step_id": progress.step_id,
            "started": progress.started,
            "fixed": progress.fixed,
        }
        write_atomic(self.progress_path, json.dumps(data))

    def progress(self) -> Progress | None:
        try:
            data = json.loads(self.progress_path.read_text(encoding="utf-8"))
            if data["version"] != PROGRESS_VERSION:
                return None
            answers = tuple(data["answers"])
            if not answers or any(item not in (None, *SIDES, *NAMES) for item in answers):
                raise ValueError("bad answers")
            datetime.fromisoformat(data["started"])
            if type(data["seed"]) is not int or type(data["step_id"]) is not str:
                raise ValueError("bad seed or step")
            fixed = data.get("fixed", False)
            if type(fixed) is not bool:
                raise ValueError("bad slider flag")
            return Progress(data["seed"], answers, data["step_id"], data["started"], fixed)
        except FileNotFoundError:
            return None
        except (OSError, *DAMAGE) as error:
            log.warning("Ignoring the unfinished test at %s: %s", self.progress_path, error)
            return None

    def set_progress_aside(self) -> None:
        """Out of the way but not deleted: the answers may still be worth having."""
        self.progress_path.replace(self.progress_path.with_name("progress-unusable.json"))

    def clear_progress(self) -> None:
        self.progress_path.unlink(missing_ok=True)
