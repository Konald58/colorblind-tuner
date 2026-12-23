"""Color math and patch fields. Pure functions, no I/O.

Chromaticities are CIE 1976 u'v'. Field coordinates are a unit disk in screen
orientation: x grows to the right, y grows downward.
"""

import math
import random
from dataclasses import dataclass
from typing import Literal

Axis = Literal["protan", "deutan", "tritan"]
Side = Literal["up", "right", "down", "left"]
Vector = tuple[float, float, float]
UV = tuple[float, float]

AXES: tuple[Axis, ...] = ("protan", "deutan", "tritan")
SIDES: tuple[Side, ...] = ("up", "right", "down", "left")

BACKGROUND_UV: UV = (0.19783, 0.46832)
COPUNCTAL: dict[Axis, UV] = {
    "protan": (0.658, 0.501),
    "deutan": (-1.217, 0.783),
    "tritan": (0.257, 0.0),
}
# Deutan runs away from its co-punctal point: toward it leaves sRGB too early.
DIRECTION_SIGN: dict[Axis, int] = {"protan": 1, "deutan": -1, "tritan": 1}
MAX_EXCURSION = 0.11
LUMINANCE_RANGE = (0.08, 0.24)
# One per wedge and field, so a darker or lighter wedge says nothing about the answer.
WEDGE_FACTOR = (0.6, 1.25)

RGB_TO_XYZ = (
    (0.4123908, 0.3575843, 0.1804808),
    (0.2126390, 0.7151687, 0.0721923),
    (0.0193308, 0.1191948, 0.9505322),
)
XYZ_TO_RGB = (
    (3.2409699, -1.5373832, -0.4986108),
    (-0.9692436, 1.8759675, 0.0415551),
    (0.0556301, -0.2039770, 1.0569715),
)

MIN_RADIUS = 0.028
MAX_RADIUS = 0.07
GAP = 0.004
PLACEMENT_ATTEMPTS = 2500
TARGET_INNER, TARGET_OUTER = 0.35, 0.95
TARGET_HALF_WIDTH = math.radians(35)
SIDE_ANGLE: dict[Side, float] = {
    "up": -math.pi / 2,
    "right": 0.0,
    "down": math.pi / 2,
    "left": math.pi,
}


@dataclass(frozen=True)
class Patch:
    x: float
    y: float
    r: float
    rgb: tuple[int, int, int]


def multiply(matrix: tuple[Vector, Vector, Vector], vector: Vector) -> Vector:
    return tuple(sum(a * b for a, b in zip(row, vector, strict=True)) for row in matrix)


def uv(rgb_linear: Vector) -> UV:
    x, y, z = multiply(RGB_TO_XYZ, rgb_linear)
    denominator = x + 15 * y + 3 * z
    return 4 * x / denominator, 9 * y / denominator


def linear_from_uv(chroma: UV, luminance: float) -> Vector:
    u, v = chroma
    xyz = (
        luminance * 9 * u / (4 * v),
        luminance,
        luminance * (12 - 3 * u - 20 * v) / (4 * v),
    )
    return multiply(XYZ_TO_RGB, xyz)


def srgb_encode(value: float) -> float:
    if value <= 0.0031308:
        return 12.92 * value
    return 1.055 * value ** (1 / 2.4) - 0.055


def srgb_decode(value: float) -> float:
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def target_uv(axis: Axis, excursion: float) -> UV:
    dx = COPUNCTAL[axis][0] - BACKGROUND_UV[0]
    dy = COPUNCTAL[axis][1] - BACKGROUND_UV[1]
    step = DIRECTION_SIGN[axis] * excursion / math.hypot(dx, dy)
    return BACKGROUND_UV[0] + step * dx, BACKGROUND_UV[1] + step * dy


def patch_rgb8(chroma: UV, luminance: float) -> tuple[int, int, int]:
    linear = linear_from_uv(chroma, luminance)
    return tuple(round(255 * srgb_encode(min(1.0, max(0.0, c)))) for c in linear)


def hex_uv(code: str) -> UV:
    channels = (int(code[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return uv(tuple(srgb_decode(c) for c in channels))


def in_target(x: float, y: float, side: Side) -> bool:
    if not TARGET_INNER <= math.hypot(x, y) <= TARGET_OUTER:
        return False
    offset = math.atan2(y, x) - SIDE_ANGLE[side]
    wrapped = math.atan2(math.sin(offset), math.cos(offset))
    return abs(wrapped) <= TARGET_HALF_WIDTH


def _circles(rng: random.Random) -> list[tuple[float, float, float]]:
    """Random non-overlapping circles, each as large as its spot allows."""
    circles: list[tuple[float, float, float]] = []
    for _ in range(PLACEMENT_ATTEMPTS):
        x, y = rng.uniform(-1, 1), rng.uniform(-1, 1)
        room = min(MAX_RADIUS, 1 - math.hypot(x, y))
        for cx, cy, cr in circles:
            if room < MIN_RADIUS:
                break
            room = min(room, math.hypot(x - cx, y - cy) - cr - GAP)
        if room >= MIN_RADIUS:
            circles.append((x, y, room))
    return circles


def _field(target: UV, ground: UV, side: Side, rng: random.Random) -> list[Patch]:
    """Luminance varies by circle and by wedge, for the target and the other three alike."""
    factors = {wedge: rng.uniform(*WEDGE_FACTOR) for wedge in SIDES}
    patches = []
    for x, y, r in _circles(rng):
        chroma = target if in_target(x, y, side) else ground
        factor = next((factors[w] for w in SIDES if in_target(x, y, w)), 1.0)
        patches.append(Patch(x, y, r, patch_rgb8(chroma, rng.uniform(*LUMINANCE_RANGE) * factor)))
    return patches


def trial_patches(axis: Axis, excursion: float, side: Side, rng: random.Random) -> list[Patch]:
    return _field(target_uv(axis, excursion), BACKGROUND_UV, side, rng)


def pair_patches(target_hex: str, ground_hex: str, side: Side, rng: random.Random) -> list[Patch]:
    return _field(hex_uv(target_hex), hex_uv(ground_hex), side, rng)
