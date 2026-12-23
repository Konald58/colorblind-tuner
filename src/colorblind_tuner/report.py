"""Turn steps and results into what the page shows. No color carries meaning here."""

from colorblind_tuner import model
from colorblind_tuner.color import Axis
from colorblind_tuner.naming import NAMES, SWATCHES, Naming
from colorblind_tuner.run import PAIR_TRIALS
from colorblind_tuner.staircase import CEILING, Threshold
from colorblind_tuner.steps import Candidate, Comparison, Result, Step
from colorblind_tuner.summary import summarize
from colorblind_tuner.wording import manual_steps, menu_name, off_steps, put_back

KIND_NAMES = {
    "protan": "protan (the red-sensing cones)",
    "deutan": "deutan (the green-sensing cones)",
    "tritan": "tritan (the blue-sensing cones)",
}
LINE_NAMES: dict[Axis, str] = {"protan": "Protan", "deutan": "Deutan", "tritan": "Tritan"}
TITLES = {
    "recommend": "A setting that measurably helped",
    "none": "No setting clearly helped",
    "normal": "Inside the normal range",
    "mixed": "No single type fits",
    "cancelled": "Test stopped",
}


def _score(threshold: Threshold) -> str:
    """Thresholds in ten-thousandths of u'v', the unit the published limits use."""
    if threshold.at_limit:
        return f"at the limit ({round(CEILING * 10_000)} or more)"
    return str(round(threshold.value * 10_000))


def _estimate_lines(result: Result) -> list[str]:
    lines = []
    estimate = result.estimate
    if estimate.kind in KIND_NAMES:
        lines.append(f"Estimated type: {KIND_NAMES[estimate.kind]}.")
        lines.append(f"Estimated strength: {estimate.label}.")
        if estimate.ambiguous:
            lines.append("Protan and deutan were too close to call.")
    lines.append("Smallest difference you could see without a filter. Lower is better.")
    for axis, threshold in result.baseline.items():
        limit = round(model.NORMAL_LIMIT[axis] * 10_000)
        lines.append(f"{LINE_NAMES[axis]} line: {_score(threshold)}. Normal is {limit} or lower.")
    return lines


def _rule_line(comparison: Comparison) -> str:
    if len(comparison.judged) > 1:
        return (
            "To be recommended, the protan and deutan lines had to improve on average, "
            "with neither getting clearly worse."
        )
    judged, guarded = comparison.judged[0], comparison.guarded[0]
    return (
        f"To be recommended, the {judged} line had to improve, "
        f"with the {guarded} line not getting clearly worse."
    )


def _setting_name(candidate: Candidate | None) -> str:
    if candidate is None:
        return "no filter"
    if candidate.fixed:
        return menu_name(candidate.kind)
    return f"{menu_name(candidate.kind)}, intensity {candidate.strength:g}"


def _named(item: Naming) -> str:
    missed = ", ".join(f"{name} seen as {said}" for name, said in item.missed)
    text = f"{item.right} of {len(SWATCHES)} the usual way"
    return f"{text} ({missed})" if missed else text


def _natural_steps(result: Result) -> list[str]:
    if result.natural is None:
        return []
    candidate = result.natural.candidate
    return manual_steps(candidate) if candidate else off_steps()


def _comparison_lines(result: Result) -> list[str]:
    lines = []
    if result.best is not None:
        lines.append(f"Best setting tried: {_setting_name(result.best)}.")
    if result.comparison is not None:
        comparison = result.comparison
        for axis in comparison.off:
            lines.append(
                f"Fresh check, {LINE_NAMES[axis]} line: {_score(comparison.off[axis])} "
                f"without the filter, {_score(comparison.on[axis])} with it."
            )
        lines.append(_rule_line(comparison))
    lines += [
        f"Quick test of {_setting_name(item.candidate)}: {LINE_NAMES[item.weak]} line "
        f"{2**item.gain:.2f} times as good"
        + (f", {LINE_NAMES[item.other]} line clearly worse." if item.harmed else ".")
        for item in result.tried
    ]
    lines += [f"Color names, {_setting_name(n.candidate)}: {_named(n)}." for n in result.namings]
    if result.pair_off is not None:
        text = f"Two close shades: {result.pair_off} of {PAIR_TRIALS} right without a filter"
        if result.pair_on is not None:
            text += f", {result.pair_on} of {PAIR_TRIALS} with the best setting"
        lines.append(f"{text}. Guessing gives about {PAIR_TRIALS // 4}.")
    return lines


def _stopped_line(saved: bool) -> str:
    if saved:
        return (
            "Your answers so far are saved. To finish later, go back to the first page and "
            "choose Continue my unfinished test."
        )
    return "Nothing was recorded."


def describe_result(result: Result, manual: bool, saved: bool = False) -> dict:
    lines: list[str] = [result.reason] if result.reason else []
    if result.verdict == "cancelled":
        lines.append(_stopped_line(saved))
    else:
        lines += _estimate_lines(result) + _comparison_lines(result)
    if result.verdict in ("none", "mixed", "normal"):
        lines.append("No filter is recommended.")
    lines.append("This is an estimate for you on this screen, not a diagnosis.")
    recommended = result.verdict == "recommend"
    unless = ", unless you choose to use the setting listed here" if recommended else ""
    reminder = f"{put_back()}{unless}." if manual else ""
    if reminder:
        lines.append(reminder)
    return {
        "title": TITLES[result.verdict],
        "lines": lines,
        "summary": summarize(result),
        "reminder": reminder,
        "warning": result.reason,
        "steps": manual_steps(result.best) if recommended else [],
        "natural_steps": _natural_steps(result),
        "can_apply": recommended and not manual,
    }


def describe_step(step: Step, manual: bool, pace: dict | None = None, saved: bool = False) -> dict:
    """The step as JSON. The answer and what is being tested stay on the server."""
    return {
        "kind": step.kind,
        "id": step.id,
        "title": step.title,
        "progress": step.progress,
        "feedback": step.feedback,
        "pace": pace,
        "manual": manual,
        "wait_seconds": step.wait_seconds,
        "instructions": list(step.instructions),
        "swatch": step.swatch,
        "names": NAMES if step.kind == "name" else [],
        "patches": [
            [round(p.x, 4), round(p.y, 4), round(p.r, 4), list(p.rgb)] for p in step.patches
        ],
        "result": describe_result(step.result, manual, saved) if step.result else None,
    }
