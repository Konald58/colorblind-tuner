"""All saved runs side by side, and what they say together."""

from collections import Counter
from dataclasses import replace

from colorblind_tuner import model
from colorblind_tuner.color import AXES
from colorblind_tuner.records import PastRun
from colorblind_tuner.staircase import combine
from colorblind_tuner.summary import ROW_NAMES, WEAK_NAMES, ratio, times
from colorblind_tuner.wording import setting_words

SHOWN = 10  # more rows than this stop being readable
# More runs shrink luck, but not what the screen or the fit gets wrong every time.
MOST_READINGS = 4


def _date(run: PastRun) -> str:
    when = run.finished
    return f"{when.day} {when:%b %Y, %H:%M}"


def _setting(run: PastRun) -> str:
    if run.verdict != "recommend" or run.best is None:
        return "None"
    return setting_words(run.best)


def _natural(run: PastRun) -> str:
    if run.natural is None or run.best is None:
        return "Not measured"
    if run.natural == 0:
        return "Filter off"
    return setting_words(replace(run.best, strength=run.natural))


def _type(run: PastRun) -> str:
    estimate = model.estimate(run.baseline, run.readings)
    if estimate.kind not in WEAK_NAMES:
        return {"normal": "Normal range"}.get(estimate.kind, "Unclear")
    lean = ", close call" if estimate.ambiguous else ""
    return f"{WEAK_NAMES[estimate.kind]}, {estimate.label}{lean}"


def _row(run: PastRun, axis: str) -> dict:
    """The fresh check's own pair where there is one, so both dots come from one sitting."""
    paired = run.off is not None and axis in run.off
    off = run.off[axis] if paired else run.baseline[axis]
    on = run.on[axis] if paired else None
    text = f"{times(axis, off)} without"
    return {
        "name": _date(run),
        "off": round(ratio(axis, off), 3),
        "on": round(ratio(axis, on), 3) if on else None,
        "text": f"{text}, {times(axis, on)} with" if on else text,
        "note": "",
    }


def _together(runs: list[PastRun]) -> list[str]:
    if len(runs) < 2:
        return ["Do the test again another day and the runs will be combined here."]
    pooled = {
        axis: combine(*(run.baseline[axis] for run in runs for _ in range(run.readings)))
        for axis in AXES
    }
    estimate = model.estimate(pooled, min(MOST_READINGS, sum(run.readings for run in runs)))
    count = len(runs)
    if estimate.kind == "normal":
        lines = [f"Your {count} runs together are in the normal range."]
    elif estimate.kind == "mixed":
        lines = [f"Your {count} runs together do not point to one type."]
    else:
        lines = [
            f"Your {count} runs together fit {WEAK_NAMES[estimate.kind].lower()} vision best "
            f"({estimate.kind}), {estimate.label}."
        ]
        if estimate.ambiguous:
            lines.append("Red-weak and green-weak are still too close to be sure which.")
    settings = Counter(_setting(run) for run in runs)
    settings.pop("None", None)
    if settings:
        name, wins = settings.most_common(1)[0]
        if 2 * wins > count:
            lines.append(f"Most often recommended: {name}, in {wins} of {count} runs.")
        else:
            lines.append("No single setting was recommended in more than half of your runs.")
    return lines


def describe_history(runs: list[PastRun]) -> dict:
    """Oldest first, so the newest run is the last row."""
    shown = runs[-SHOWN:]
    return {
        "count": len(runs),
        "together": _together(runs) if runs else [],
        "charts": [
            {"name": ROW_NAMES[axis], "rows": [_row(run, axis) for run in shown]} for axis in AXES
        ],
        "table": [
            {
                "date": _date(run),
                "type": _type(run),
                "setting": _setting(run),
                "natural": _natural(run),
            }
            for run in shown
        ],
        "hidden": len(runs) - len(shown),
    }
