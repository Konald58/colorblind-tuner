import math
import random

import pytest
from observers import brightness_score

from colorblind_tuner import color

SIDES = color.SIDES


def test_white_maps_to_background():
    u, v = color.uv((1.0, 1.0, 1.0))
    assert math.dist((u, v), color.BACKGROUND_UV) < 1e-4


@pytest.mark.parametrize("axis", color.AXES)
@pytest.mark.parametrize("luminance", [0.064, 0.288])
def test_largest_excursion_stays_in_gamut(axis, luminance):
    chroma = color.target_uv(axis, color.MAX_EXCURSION)
    linear = color.linear_from_uv(chroma, luminance)
    assert all(0.0 <= channel <= 1.0 for channel in linear)


@pytest.mark.parametrize("axis", color.AXES)
@pytest.mark.parametrize("luminance", [0.08, 0.16, 0.24])
def test_eight_bit_round_trip(axis, luminance):
    chroma = color.target_uv(axis, color.MAX_EXCURSION)
    rgb8 = color.patch_rgb8(chroma, luminance)
    back = color.uv(tuple(color.srgb_decode(c / 255) for c in rgb8))
    assert math.dist(back, chroma) < 0.004


def test_deutan_direction_points_away_from_copunctal():
    target = color.target_uv("deutan", 0.05)
    assert math.dist(target, color.COPUNCTAL["deutan"]) > math.dist(
        color.BACKGROUND_UV, color.COPUNCTAL["deutan"]
    )


@pytest.mark.parametrize("side", SIDES)
def test_field_circles_do_not_overlap(side):
    patches = color.trial_patches("protan", 0.05, side, random.Random(1))
    assert len(patches) >= 150
    for i, a in enumerate(patches):
        assert math.hypot(a.x, a.y) + a.r <= 1.0 + 1e-9
        for b in patches[i + 1 :]:
            assert math.dist((a.x, a.y), (b.x, b.y)) >= a.r + b.r
    assert sum(color.in_target(p.x, p.y, side) for p in patches) >= 15


def test_side_positions_follow_screen_coordinates():
    assert color.in_target(0.0, -0.6, "up")
    assert color.in_target(0.6, 0.0, "right")
    assert color.in_target(0.0, 0.6, "down")
    assert color.in_target(-0.6, 0.0, "left")
    assert not color.in_target(0.0, -0.2, "up")


def _luminance(patch):
    r, g, b = (color.srgb_decode(c / 255) for c in patch.rgb)
    return 0.2126390 * r + 0.7151687 * g + 0.0721923 * b


def test_brightness_gives_the_target_away_in_no_field_average():
    rng = random.Random(7)
    inside, outside = [], []
    for seed in range(200):
        side = SIDES[seed % 4]
        for patch in color.trial_patches(color.AXES[seed % 3], 0.11, side, rng):
            (inside if color.in_target(patch.x, patch.y, side) else outside).append(
                _luminance(patch)
            )
    mean_in, mean_out = sum(inside) / len(inside), sum(outside) / len(outside)
    assert abs(mean_in - mean_out) / mean_out < 0.10


def test_pair_field_uses_the_two_chromaticities():
    patches = color.pair_patches("#378ADD", "#7F77DD", "left", random.Random(3))
    wanted = {True: color.hex_uv("#378ADD"), False: color.hex_uv("#7F77DD")}
    for patch in patches:
        got = color.uv(tuple(color.srgb_decode(c / 255) for c in patch.rgb))
        assert math.dist(got, wanted[color.in_target(patch.x, patch.y, "left")]) < 0.006


@pytest.mark.parametrize("kind", ["protan", "deutan"])
@pytest.mark.parametrize(("excursion", "ceiling"), [(0.11, 0.37), (0.03, 0.33)])
def test_brightness_alone_says_little(kind, excursion, ceiling):
    # Chance is 0.25. Without the wedge factors this observer scores 0.90 at 0.11 (protan).
    assert brightness_score(kind, excursion, kind, 300, 7) < ceiling
