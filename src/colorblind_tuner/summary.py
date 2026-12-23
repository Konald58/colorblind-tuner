"""The result in plain words, with the numbers the page draws as charts.

Scores are shown as multiples of the published normal limit, so 1 means the edge of
normal on every line and all lines share one scale.
"""

import math
from collections import Counter

from colorblind_tuner.color import Axis
from colorblind_tuner.model import NORMAL_LIMIT
from colorblind_tuner.naming import CLOSE, SAME, SWATCHES, Naming
from colorblind_tuner.run import MAX_OTHER_LOSS, PAIR_TRIALS
from colorblind_tuner.staircase import Threshold
from colorblind_tuner.steps import Candidate, Comparison, Result
from colorblind_tuner.wording import menu_name, setting_words, slider_percent, system

WEAK_NAMES = {"protan": "Red-weak", "deutan": "Green-weak", "tritan": "Blue-weak"}
ROW_NAMES: dict[Axis, str] = {
    "protan": "Red cone test",
    "deutan": "Green cone test",
    "tritan": "Blue cone test",
}
STRENGTH_LEVELS = ("mild", "moderate", "strong")
PAIR_GUESS = PAIR_TRIALS // 4
DRIFT = 1.25  # a bigger change between two no-filter scores gets a warning

HEADLINES = {
    "recommend": "This filter helped you tell colors apart",
    "none": "No filter clearly helped this time",
    "normal": "Your color vision tested in the normal range",
    "mixed": "Your answers did not match one type",
}


def ratio(axis: Axis, threshold: Threshold) -> float:
    return threshold.value / NORMAL_LIMIT[axis]


def times(axis: Axis, threshold: Threshold) -> str:
    value = ratio(axis, threshold)
    # Near the limit one decimal could read "1.0" on either side of it.
    text = f"{value:.2f}" if 0.95 <= value < 1.05 else f"{value:.1f}"
    return f"{text} or more" if threshold.at_limit else text


def _gain_words(comparison: Comparison) -> str:
    """How many times smaller a difference was seen, averaged over the judged lines."""
    logs = [
        math.log(comparison.off[axis].value / comparison.on[axis].value)
        for axis in comparison.judged
    ]
    # A capped score hides how large the real one is, so the figure is only approximate.
    off_capped = any(comparison.off[axis].at_limit for axis in comparison.judged)
    on_capped = any(comparison.on[axis].at_limit for axis in comparison.judged)
    word = "at least" if off_capped and not on_capped else "about"
    return f"{word} {math.exp(sum(logs) / len(logs)):.1f} times smaller"


def _change(off: Threshold, on: Threshold) -> str:
    if off.at_limit and on.at_limit:
        return "Too large to compare"
    gain = off.value / on.value
    if 1 / SAME < gain < SAME:
        return "About the same"
    least = "At least " if off.at_limit or on.at_limit else ""
    return least + (f"{gain:.1f} times better" if gain > 1 else f"{1 / gain:.1f} times worse")


def _worse(comparison: Comparison, by: float) -> list[Axis]:
    """Lines where the filter made the smallest visible difference grow by more than `by`."""
    return [
        axis for axis, off in comparison.off.items() if comparison.on[axis].value / off.value > by
    ]


def _names(axes: list[Axis]) -> str:
    return " and ".join(ROW_NAMES[axis].lower() for axis in axes)


def _type_words(result: Result) -> str:
    kind = result.estimate.kind
    if not result.estimate.ambiguous:
        return f"The pattern of your answers fits {WEAK_NAMES[kind].lower()} vision best."
    other = "protan" if kind == "deutan" else "deutan"
    both = {item.candidate.kind for item in result.tried} >= {"protan", "deutan"}
    tried = ", so both filters were tried." if both else "."
    return (
        f"Your answers lean {WEAK_NAMES[kind].lower()}, but {WEAK_NAMES[other].lower()} fits "
        "almost as well. The two look alike in a test like this" + tried
    )


def _why_none(result: Result) -> str:
    retest = "One run can miss a setting that helps, so it is worth testing again another day."
    if result.comparison is None:
        return f"Every setting tried made another color line clearly worse. {retest}"
    if harmed := _worse(result.comparison, 2**MAX_OTHER_LOSS):
        return (
            "The best setting was turned down because it made you clearly worse on the "
            f"{_names(harmed)}. {retest}"
        )
    return f"No setting beat having no filter by enough to recommend it. {retest}"


def _paragraphs(result: Result) -> list[str]:
    if result.verdict == "normal":
        return [
            "You saw differences as small as people with normal color vision do.",
            "No filter is recommended.",
        ]
    if result.verdict == "mixed":
        return [
            "Your scores were outside the normal range, but not in a pattern that points to "
            "one type. Tiredness, glare or guessing can cause this, so it is worth a retest.",
            "No filter is recommended.",
        ]
    if result.verdict == "none":
        return [_type_words(result), _why_none(result)]
    colors = "blue-yellow" if result.comparison.judged == ("tritan",) else "red-green"
    text = f"With it on, you could spot {colors} differences {_gain_words(result.comparison)}"
    axes = result.comparison.judged
    if all(ratio(a, result.comparison.on[a]) <= 1 for a in axes) and any(
        ratio(a, result.comparison.off[a]) > 1 for a in axes
    ):
        text += f". Your {colors} scores moved from outside the normal range to inside it"
    lines = [f"{text}."]
    if worse := _worse(result.comparison, SAME):
        lines.append(f"One trade-off: you did worse on the {_names(worse)} with the filter on.")
    return [*lines, _type_words(result)]


def _slider_note(best: Candidate) -> str:
    if best.fixed:
        return "Your version of Windows has no Intensity slider"
    return f"Intensity slider at {slider_percent(best.strength)} percent"


def _tiles(result: Result) -> list[dict]:
    if result.estimate.kind not in WEAK_NAMES:
        return []
    kind, label = result.estimate.kind, result.estimate.label
    lean = "Most likely" if result.estimate.ambiguous else "Best fit"
    tiles = [
        {"label": "Your type", "value": WEAK_NAMES[kind], "note": f"{lean} ({kind})"},
        {
            "label": "How strong",
            "value": label.capitalize(),
            "level": label,
            "levels": list(STRENGTH_LEVELS),
        },
    ]
    if result.verdict == "recommend":
        tiles.append(
            {
                "label": "Best for telling apart",
                "value": menu_name(result.best.kind),
                "note": _slider_note(result.best),
            }
        )
    if result.natural is not None:
        note = "Colors keep the names other people use"
        value = _setting(result.natural.candidate)
        tiles.append({"label": "Closest to what others see", "value": value, "note": note})
    return tiles


def _baseline(result: Result) -> list[dict]:
    rows = []
    for axis, threshold in result.baseline.items():
        value = ratio(axis, threshold)
        inside = value <= 1 and not threshold.at_limit
        rows.append(
            {
                "name": ROW_NAMES[axis],
                "value": round(value, 3),
                "text": times(axis, threshold),
                "note": "Inside normal" if inside else "Outside normal",
            }
        )
    return rows


def _compared(comparison: Comparison) -> list[dict]:
    return [
        {
            "name": ROW_NAMES[axis],
            "off": round(ratio(axis, off), 3),
            "on": round(ratio(axis, comparison.on[axis]), 3),
            "text": f"{times(axis, off)} without, {times(axis, comparison.on[axis])} with",
            "note": _change(off, comparison.on[axis]),
        }
        for axis, off in comparison.off.items()
    ]


def _tried(result: Result) -> dict | None:
    """Every setting's quick score, as doublings either side of no change."""
    if not result.tried:
        return None
    rows = []
    for item in sorted(result.tried, key=lambda t: (t.candidate.kind, t.candidate.strength)):
        gain = 2**item.gain
        note = ""
        if item.harmed:
            note = f"Turned down: worse on the {ROW_NAMES[item.other].lower()}"
        elif item.candidate == result.best:
            note = "Picked for the full check"
        same = 1 / SAME < gain < SAME
        rows.append(
            {
                "name": _setting(item.candidate),
                "gain": round(item.gain, 3),
                "harmed": item.harmed,
                "note": note,
                "text": "About the same as no filter"
                if same
                else f"{gain:.1f} times better"
                if gain > 1
                else f"{1 / gain:.1f} times worse",
            }
        )
    return {"line": ROW_NAMES[result.tried[0].weak].lower(), "rows": rows}


def _setting(candidate: Candidate | None) -> str:
    if candidate is None:
        return f"{system().feature} off"
    return setting_words(candidate)


def _natural(result: Result) -> dict | None:
    """The second result: colors named the way other people name them."""
    if result.natural is None:
        return None
    pick, total = result.natural, len(SWATCHES)
    best = next(n for n in result.namings if n.candidate == result.best)
    text = f"With this setting you named {pick.right} of {total} colors the way most people do"
    if pick.candidate == result.best:
        text += ". It is the same setting as the one above, so you do not have to choose."
    else:
        text += f", against {best.right} with the setting above."
        if pick.candidate is None:
            text += " For true colors, leaving the filter off worked best for you."
        else:
            text += (
                " In its short test it also helped you tell colors apart, but only the setting "
                "above got the full check."
            )
    ahead = max(result.namings, key=lambda n: n.right)
    if ahead.right > pick.right:
        close = ahead.right - pick.right <= CLOSE
        why = "close enough to be luck" if close else "but it did not pass its short test"
        text += f" {_setting(ahead.candidate)} got {ahead.right}, {why}."
    order = sorted(result.namings, key=lambda n: n.candidate.strength if n.candidate else 0)
    return {
        "setting": _setting(pick.candidate),
        "text": text,
        "same": pick.candidate == result.best,
        "total": total,
        "rows": [
            {
                "name": _setting(item.candidate),
                "right": item.right,
                "missed": _missed_words(item),
            }
            for item in order
        ],
    }


def _missed_words(item: Naming) -> str:
    if not item.missed:
        return "Every color got its usual name"
    pairs = Counter(f"{name} looked {said}" for name, said in item.missed if said != "not sure")
    unsure = sum(said == "not sure" for _, said in item.missed)
    words = [f"{pair} twice" if count > 1 else pair for pair, count in pairs.items()] + (
        [f"{unsure} not sure"] if unsure else []
    )
    text = ", ".join(words)
    return text[0].upper() + text[1:]


def _changes(result: Result) -> list[str]:
    """Why the screen looks different with the filter on."""
    if result.verdict != "recommend":
        return []
    red_green = result.best.kind != "tritan"
    example = (
        "An orange or red can turn pinkish, because blue is added so you can tell it from green."
        if red_green
        else "Blues and yellows can shift toward other colors you can tell apart."
    )
    return [
        "The filter takes the difference your eyes miss and moves it into colors you do see. "
        f"{example} That is the filter working, not a fault.",
        "It makes colors easier to tell apart. It does not show you what other people see, and "
        "no screen filter can: the signal is missing in the eye, not on the screen.",
    ]


def _drifted(result: Result) -> bool:
    if result.comparison is None:
        return False
    return any(
        max(off.value / result.baseline[axis].value, result.baseline[axis].value / off.value)
        > DRIFT
        for axis, off in result.comparison.off.items()
    )


def _trust(result: Result) -> list[str]:
    lines = []
    if _drifted(result):
        lines.append(
            "Your two no-filter scores differed from each other. That is common in one sitting, "
            "so read the numbers as rough sizes, not exact measurements."
        )
    limit = (
        "The normal limit comes from a published lab test on calibrated screens. Yours is not "
        "calibrated, so treat the comparison to other people as rough."
    )
    if result.comparison is not None:
        limit += " Your own before and after is more reliable."
    lines.append(limit)
    if result.natural is not None:
        lines.append(
            "The usual color names are what most people would say on a typical screen. "
            "That is assumed, not measured on yours."
        )
    lines.append("This is an estimate for you on this screen, not a diagnosis.")
    return lines


def summarize(result: Result) -> dict | None:
    """What the result page draws, or None when the test was stopped."""
    if result.verdict == "cancelled":
        return None
    pair = None
    if result.pair_off is not None:
        pair = {
            "total": PAIR_TRIALS,
            "off": result.pair_off,
            "on": result.pair_on,
            "guess": PAIR_GUESS,
        }
    return {
        "headline": HEADLINES[result.verdict],
        "paragraphs": _paragraphs(result),
        "tiles": _tiles(result),
        "baseline": _baseline(result),
        "comparison": _compared(result.comparison) if result.comparison else [],
        "pair": pair,
        "tried": _tried(result),
        "natural": _natural(result),
        "changes": _changes(result),
        "trust": _trust(result),
    }
