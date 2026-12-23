"""Fit a deficiency type and strength to three measured thresholds.

Simulation matrices: Machado, Oliveira, Fernandes 2009. Applied to linear RGB (assumed).
"""

import math
from dataclasses import dataclass
from functools import cache
from typing import Literal

from colorblind_tuner import color
from colorblind_tuner.color import AXES, Axis, Vector
from colorblind_tuner.staircase import CEILING, Threshold

Deficiency = Literal["protan", "deutan", "tritan"]
Kind = Literal["normal", "protan", "deutan", "tritan", "mixed"]

# fmt: off
_IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1)
MATRICES: dict[Deficiency, tuple[tuple[float, ...], ...]] = {
    "protan": (
        _IDENTITY,
        (0.734766, 0.334872, -0.069637, 0.051840, 0.919198, 0.028963, -0.004928, -0.004209, 1.009137),  # noqa: E501
        (0.539009, 0.579343, -0.118352, 0.082546, 0.866121, 0.051332, -0.007136, -0.011959, 1.019095),  # noqa: E501
        (0.385450, 0.769005, -0.154455, 0.100526, 0.829802, 0.069673, -0.007442, -0.022190, 1.029632),  # noqa: E501
        (0.259411, 0.923008, -0.182420, 0.110296, 0.804340, 0.085364, -0.006276, -0.034346, 1.040622),  # noqa: E501
        (0.152286, 1.052583, -0.204868, 0.114503, 0.786281, 0.099216, -0.003882, -0.048116, 1.051998),  # noqa: E501
    ),
    "deutan": (
        _IDENTITY,
        (0.760729, 0.319078, -0.079807, 0.090568, 0.889315, 0.020117, -0.006027, 0.013325, 0.992702),  # noqa: E501
        (0.605511, 0.528560, -0.134071, 0.155318, 0.812366, 0.032316, -0.009376, 0.023176, 0.986200),  # noqa: E501
        (0.498864, 0.674741, -0.173604, 0.205199, 0.754872, 0.039929, -0.011131, 0.030969, 0.980162),  # noqa: E501
        (0.422823, 0.781057, -0.203881, 0.245752, 0.709602, 0.044646, -0.011843, 0.037423, 0.974421),  # noqa: E501
        (0.367322, 0.860646, -0.227968, 0.280085, 0.672501, 0.047413, -0.011820, 0.042940, 0.968881),  # noqa: E501
    ),
    "tritan": (
        _IDENTITY,
        (0.895720, 0.133330, -0.029050, 0.029997, 0.945400, 0.024603, 0.013027, 0.104707, 0.882266),  # noqa: E501
        (0.948035, 0.089490, -0.037526, 0.014364, 0.946792, 0.038844, 0.010853, 0.193991, 0.795156),  # noqa: E501
        (1.104996, -0.046633, -0.058363, -0.032137, 0.971635, 0.060503, 0.001336, 0.317922, 0.680742),  # noqa: E501
        (1.257728, -0.139648, -0.118081, -0.078003, 0.975409, 0.102594, -0.003316, 0.501214, 0.502102),  # noqa: E501
        (1.255528, -0.076749, -0.178779, -0.078411, 0.930809, 0.147602, 0.004733, 0.691367, 0.303900),  # noqa: E501
    ),
}
# fmt: on

NORMAL_LIMIT: dict[Axis, float] = {"protan": 0.010, "deutan": 0.010, "tritan": 0.015}
# Assumption, not published: a typical normal threshold is half the upper limit.
NORMAL_TYPICAL: dict[Axis, float] = {axis: limit / 2 for axis, limit in NORMAL_LIMIT.items()}
PREDICT_EXCURSION = 0.03
PREDICT_LUMINANCE = 0.15
SEVERITIES = tuple(step / 20 for step in range(21))
AMBIGUOUS_GAP = 0.5
MIXED_ERROR = 3.0


@dataclass(frozen=True)
class Estimate:
    kind: Kind
    severity: float
    ambiguous: bool
    label: str


def simulate(rgb_linear: Vector, kind: Deficiency, severity: float) -> Vector:
    position = min(1.0, max(0.0, severity)) * 5
    low = min(int(position), 4)
    weight = position - low
    table = MATRICES[kind]
    flat = [a + weight * (b - a) for a, b in zip(table[low], table[low + 1], strict=True)]
    matrix = (tuple(flat[0:3]), tuple(flat[3:6]), tuple(flat[6:9]))
    return color.multiply(matrix, rgb_linear)


def _seen(chroma: color.UV, kind: Deficiency, severity: float) -> color.UV:
    linear = color.linear_from_uv(chroma, PREDICT_LUMINANCE)
    return color.uv(simulate(linear, kind, severity))


@cache
def _predict(kind: Deficiency, severity: float) -> tuple[float, ...]:
    ground = _seen(color.BACKGROUND_UV, kind, severity)
    predicted = []
    for axis in AXES:
        target = _seen(color.target_uv(axis, PREDICT_EXCURSION), kind, severity)
        distance = math.dist(target, ground)
        needed = NORMAL_TYPICAL[axis] * PREDICT_EXCURSION / distance if distance else CEILING
        predicted.append(min(CEILING, needed))
    return tuple(predicted)


def predict(kind: Deficiency, severity: float) -> dict[Axis, float]:
    return dict(zip(AXES, _predict(kind, severity), strict=True))


def _best_fit(measured: dict[Axis, float], kind: Deficiency) -> tuple[float, float]:
    """(squared log2 error, severity) of the closest strength for one kind."""
    fits = []
    for severity in SEVERITIES:
        predicted = predict(kind, severity)
        error = sum(math.log2(measured[a] / predicted[a]) ** 2 for a in AXES)
        fits.append((error, severity))
    return min(fits)


def _label(severity: float) -> str:
    if severity < 0.35:
        return "mild"
    return "moderate" if severity < 0.7 else "strong"


def estimate(thresholds: dict[Axis, Threshold], readings: int = 1) -> Estimate:
    """`readings`: how many times red and green were measured. Averages of more are steadier,
    so a smaller gap is enough to tell the two apart.
    """
    if all(not thresholds[a].at_limit and thresholds[a].value <= NORMAL_LIMIT[a] for a in AXES):
        return Estimate("normal", 0.0, False, "none")
    measured = {axis: thresholds[axis].value for axis in AXES}
    fits = {kind: _best_fit(measured, kind) for kind in MATRICES}
    kind = min(fits, key=lambda k: fits[k][0])
    error, severity = fits[kind]
    if error > MIXED_ERROR:
        return Estimate("mixed", 0.0, False, "unclear")
    close = abs(fits["protan"][0] - fits["deutan"][0]) < AMBIGUOUS_GAP / readings
    return Estimate(kind, severity, kind != "tritan" and close, _label(severity))
