import itertools
import math
import random
import statistics

import pytest
from observers import is_correct

from colorblind_tuner.staircase import CEILING, FLOOR, Staircase, Threshold

R2 = math.sqrt(2)


def run(stair, threshold, rng):
    while not stair.done:
        stair = stair.answer(is_correct(stair.level, threshold, rng))
    return stair


def test_level_sequence_for_a_scripted_answer_list():
    stair = Staircase.full()
    levels = [stair.level]
    for correct in [True, True, True, True, False, True, True, False]:
        stair = stair.answer(correct)
        levels.append(stair.level)
    top = CEILING
    expected = [top, top, top / 2, top / 2, top / 4, top / 4 * R2, top / 4 * R2]
    expected += [top / 4, top / 4 * R2]
    assert levels == pytest.approx(expected)
    assert stair.reversals == pytest.approx((top / 4, top / 4 * R2, top / 4))


def test_answer_does_not_change_the_original():
    stair = Staircase.full()
    stair.answer(False)
    assert stair == Staircase.full()


def test_three_misses_at_the_ceiling_end_at_the_limit():
    stair = Staircase.full()
    for _ in range(3):
        assert not stair.done
        stair = stair.answer(False)
    assert stair.done
    assert stair.result() == Threshold(CEILING, True)
    with pytest.raises(ValueError):
        stair.answer(True)


def test_misses_at_the_ceiling_count_in_total():
    stair = Staircase.full()
    for correct in [False, False, True, True, False, False, False]:
        if not stair.done:
            stair = stair.answer(correct)
    assert stair.result().at_limit


def test_floor_holds_and_trial_cap_ends_a_perfect_run():
    stair = run(Staircase.full(), threshold=1e-9, rng=random.Random(0))
    assert stair.level >= FLOOR
    stair = Staircase.full()
    while not stair.done:
        stair = stair.answer(True)
    assert stair.trials == 40
    assert stair.result() == Threshold(FLOOR, False)


def test_short_staircase_caps_and_start():
    assert Staircase.short(1.0).level == CEILING
    assert Staircase.short(0.0).level == FLOOR
    stair = Staircase.short(0.02)
    while not stair.done:
        stair = stair.answer(True)
    assert stair.trials == 24


@pytest.mark.parametrize("make", [Staircase.full, lambda: Staircase.short(0.03)])
def test_reversals_stop_the_run(make):
    stair = make().answer(True).answer(True)
    answers = itertools.cycle([False, True, True])
    while not stair.done:
        stair = stair.answer(next(answers))
    assert len(stair.reversals) == stair.max_reversals


@pytest.mark.parametrize("threshold", [0.004, 0.015, 0.05])
def test_simulated_observer_threshold_is_recovered(threshold):
    errors = []
    for seed in range(200):
        result = run(Staircase.full(), threshold, random.Random(seed)).result()
        errors.append(abs(math.log(result.value / threshold)))
    assert statistics.median(errors) <= math.log(1.5)
