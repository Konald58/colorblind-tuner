import random

import pytest
from observers import drive
from people import PROTAN, helped_by_red, unhelped

from colorblind_tuner import model
from colorblind_tuner.filters import TYPE_CODES, FakeFilter, FilterState, ManualFilter
from colorblind_tuner.naming import SWATCHES, Naming, truest
from colorblind_tuner.run import ADAPT_SECONDS, PAIR_TRIALS
from colorblind_tuner.session import CannotContinue, Session
from colorblind_tuner.staircase import Threshold
from colorblind_tuner.steps import Candidate, Comparison

BEFORE = FilterState(True, 8, 0.4, 0.6, 0.8)
SEEDS = range(100)


def no_field(*_args):
    return ()


def run(person, seed, screen=None, **fields):
    screen = screen or FakeFilter(BEFORE)
    fields = fields or {"trial_field": no_field, "pair_field": no_field}
    session = Session(screen, random.Random(seed), **fields)
    steps = drive(session, screen, person, random.Random(seed + 10_000))
    return session, screen, steps


def test_a_filter_that_helps_is_usually_recommended_near_its_best_strength():
    near = 0
    for seed in SEEDS:
        result = run(helped_by_red, seed)[2][-1].result
        if result.verdict == "recommend":
            assert result.best.kind == "protan"
            assert result.state.type_code == TYPE_CODES["protan"]
            near += abs(result.best.strength - 0.75) <= 0.125
    # Measured over 1000 seeds: about 0.74. Test noise makes certainty impossible.
    assert near >= 65


def test_a_filter_that_does_not_help_is_rarely_recommended():
    verdicts = [run(unhelped(PROTAN), seed)[2][-1].result.verdict for seed in SEEDS]
    assert verdicts.count("none") >= 90


def test_normal_vision_gets_no_filter_and_no_tuning():
    _, screen, steps = run(unhelped(model.NORMAL_TYPICAL), 1)
    result = steps[-1].result
    assert (result.verdict, result.best, result.state) == ("normal", None, None)
    assert [s.kind for s in steps].count("switch_filter") == 1
    assert screen.state == BEFORE


def test_thresholds_that_fit_no_type_are_mixed():
    everything = dict.fromkeys(("protan", "deutan", "tritan"), 10.0)
    result = run(unhelped(everything), 1)[2][-1].result
    assert result.verdict == "mixed"
    assert all(t.at_limit for t in result.baseline.values())


def test_full_run_order_waits_and_restoration():
    session, screen, steps = run(helped_by_red, 3)
    result = steps[-1].result
    assert screen.state == BEFORE
    assert screen.history[0].enabled is False
    assert all(s.wait_seconds == ADAPT_SECONDS for s in steps if s.kind == "switch_filter")
    assert all(s.instructions == () for s in steps)
    assert sum(s.kind == "trial" and s.axis is None for s in steps) in (3, 6)
    assert 0 <= result.pair_off <= PAIR_TRIALS and 0 <= result.pair_on <= PAIR_TRIALS
    assert result.comparison.judged == result.comparison.guarded == ("protan", "deutan")
    assert set(result.comparison.off) == set(result.comparison.on) == {"protan", "deutan"}
    assert session.finished
    assert session.answer(steps[-1].id, None) is False
    session.cancel()
    assert session.next().result == result


def test_real_fields_are_drawn_for_trials():
    screen = FakeFilter()
    session = Session(screen, random.Random(0))
    session.answer(session.next().id, None)
    step = session.next()
    assert step.kind == "trial" and len(step.patches) >= 150


def test_duplicate_and_unknown_answers_change_nothing():
    screen = FakeFilter()
    session = Session(screen, random.Random(0), no_field, no_field)
    assert session.answer("early", None) is False
    first = session.next()
    assert session.next() is first
    assert session.answer(first.id, None)
    second = session.next()
    assert session.answer(first.id, "up") is False
    assert session.answer("nonsense", "up") is False
    assert session.next() is second


@pytest.mark.parametrize("stop", [0, 1, 60, 95, 100, 130, 200, 280, 330, 380, 100_000])
def test_cancel_at_any_step_restores(stop):
    screen = FakeFilter(BEFORE)
    session = Session(screen, random.Random(5), no_field, no_field)
    drive(session, screen, helped_by_red, random.Random(6), stop_after=stop)
    session.cancel()
    assert screen.state == BEFORE
    assert session.next().kind == "result"


def test_cancel_before_the_first_step():
    screen = FakeFilter(BEFORE)
    session = Session(screen, random.Random(0))
    session.cancel()
    assert session.next().result.verdict == "cancelled"
    assert screen.history == [BEFORE]


def test_a_filter_error_ends_the_run_and_says_why():
    screen = FakeFilter(BEFORE)
    screen.fail_writes = 1
    session = Session(screen, random.Random(0), no_field, no_field)
    result = session.next().result
    assert result.verdict == "cancelled"
    assert "could not be changed" in result.reason
    assert screen.state == BEFORE


def test_a_filter_that_cannot_be_put_back_is_said_too():
    screen = FakeFilter(BEFORE)
    session = Session(screen, random.Random(0), no_field, no_field)
    session.next()
    screen.fail_writes = 1
    session.cancel()
    result = session.next().result
    assert result.verdict == "cancelled" and "could not be put back" in result.reason


def test_an_unexpected_error_still_ends_the_run():
    def broken(*_args):
        raise RuntimeError("x")

    screen = FakeFilter(BEFORE)
    session = Session(screen, random.Random(0), broken, broken)
    with pytest.raises(RuntimeError):
        session.answer(session.next().id, None)
    assert screen.state == BEFORE
    assert "Something went wrong" in session.next().result.reason


def test_manual_mode_says_what_to_change():
    screen = ManualFilter()
    _, _, steps = run(helped_by_red, 3, screen=screen)
    switches = [s.instructions for s in steps if s.kind == "switch_filter"]
    assert "Turn Color Filters off" in " ".join(switches[0])
    assert any("Red/Green filter" in " ".join(lines) for lines in switches)


def fresh(off, on):
    def thresholds(values):
        return {axis: Threshold(value, False) for axis, value in values.items()}

    return thresholds(off), thresholds(on)


RED_GREEN = ("protan", "deutan")


@pytest.mark.parametrize(
    ("protan", "deutan", "helps"),
    [
        (0.01, 0.01, True),  # both halved
        (0.02, 0.005, True),  # mean gain 1.0, the weaker line alone did not move
        (0.015, 0.015, False),  # mean gain 0.42
        (0.04, 0.0025, False),  # large mean gain, but protan got a whole step worse
        (0.0025, 0.04, False),  # the same, the other way round
    ],
)
def test_red_green_is_judged_on_both_lines(protan, deutan, helps):
    from colorblind_tuner.run import helps as is_helped

    off, on = fresh({"protan": 0.02, "deutan": 0.02}, {"protan": protan, "deutan": deutan})
    assert is_helped(Comparison(RED_GREEN, RED_GREEN, off, on)) is helps


@pytest.mark.parametrize(
    ("tritan", "protan", "helps"),
    [(0.01, 0.01, True), (0.02, 0.005, False), (0.01, 0.02, False), (0.01, 0.014, True)],
)
def test_blue_loss_is_judged_on_tritan_and_guards_the_other_line(tritan, protan, helps):
    from colorblind_tuner.run import helps as is_helped

    off, on = fresh({"tritan": 0.02, "protan": 0.01}, {"tritan": tritan, "protan": protan})
    assert is_helped(Comparison(("tritan",), ("protan",), off, on)) is helps


def test_blue_loss_improves_tritan_and_guards_protan():
    from colorblind_tuner.run import _axes

    thresholds = dict.fromkeys(("protan", "deutan", "tritan"), Threshold(0.02, False))
    assert _axes("tritan", thresholds) == ("tritan", "protan")


def test_no_setting_accepted_skips_the_check():
    def harmed(state):
        worse = 8.0 if state.enabled else 1.0
        return {**PROTAN, "tritan": PROTAN["tritan"] * worse}

    _, screen, steps = run(harmed, 2)
    result = steps[-1].result
    assert (result.verdict, result.best, result.comparison) == ("none", None, None)
    assert result.pair_on is None and result.pair_off is not None
    assert screen.state == BEFORE


def test_manual_mode_says_to_turn_the_filter_off_and_to_note_it_first():
    _, _, steps = run(helped_by_red, 3, screen=ManualFilter())
    switches = [" ".join(s.instructions) for s in steps if s.kind == "switch_filter"]
    assert switches[0].startswith("First write down your current Color Filters setting")
    off = [text for text in switches if "Turn Color Filters off" in text]
    # Baseline, one part each of the check, the two shades and the color names.
    assert len(off) == 4
    assert all("without a filter" in text for text in off)
    assert sum("write down" in text for text in switches) == 1


def practice(session, right):
    """Answer the practice, `right` saying which ones to get right. Returns what followed."""
    session.answer(session.next().id, None)
    seen = []
    for good in right:
        step = session.next()
        seen.append(step)
        session.answer(step.id, step.side if good else None)
    return seen, session.next()


def test_practice_gives_feedback_and_is_not_scored():
    session = Session(FakeFilter(), random.Random(0), no_field, no_field)
    seen, after = practice(session, [True, False, True])
    assert all("does not count" in step.progress and step.axis is None for step in seen)
    assert seen[1].feedback == "Right." and seen[2].feedback.startswith("Not quite. It was ")
    assert after.kind == "break" and after.title == "Now the real test"


def test_practice_repeats_once_at_most():
    session = Session(FakeFilter(), random.Random(0), no_field, no_field)
    _, after = practice(session, [False] * 6)
    assert after.kind == "break"


def test_practice_colors_fit_on_the_screen():
    from colorblind_tuner import color
    from colorblind_tuner.run import PRACTICE

    for pair in PRACTICE:
        for code in pair:
            chroma = color.hex_uv(code)
            for light in (color.LUMINANCE_RANGE[0], color.LUMINANCE_RANGE[1]):
                assert all(-0.001 <= c <= 1.001 for c in color.linear_from_uv(chroma, light))


def test_a_close_call_is_measured_again():
    looks = 0
    unclear = unhelped(model.predict("deutan", 0.6))
    for seed in range(30):
        steps = run(unclear, seed)[2]
        again = any("a second look" in step.progress for step in steps)
        assert steps[-1].result.readings == (2 if again else 1)
        looks += again
    assert looks > 0


@pytest.mark.parametrize("stop", [1, 3, 5, 40, 120, 170, 260, 330, 390, 420])
def test_a_run_picked_up_later_ends_the_same(stop):
    screen = FakeFilter(BEFORE)
    whole = Session(screen, random.Random(3), no_field, no_field)
    steps = drive(whole, screen, helped_by_red, random.Random(4))
    if stop >= len(steps) - 1:
        pytest.skip("this run was shorter")
    given = whole.answers
    screen = FakeFilter(BEFORE)
    later = Session.resume(
        screen,
        random.Random(3),
        given[:stop],
        steps[stop].id,
        trial_field=no_field,
        pair_field=no_field,
    )
    first = later.next()
    if steps[stop].kind != "switch_filter":
        assert first.kind == "switch_filter" and first.wait_seconds == ADAPT_SECONDS
        assert later.answer(first.id, None)
    # The replay itself must not flash filters: at most the one needed now.
    assert len(screen.history) <= 1
    for side in given[stop:]:
        assert later.answer(later.next().id, side)
    assert later.next().result == steps[-1].result
    assert later.answers == given
    assert screen.state == BEFORE


@pytest.mark.parametrize("answers", [(None, "up"), (None,) * 5])
def test_answers_that_do_not_fit_are_refused(answers):
    screen = FakeFilter(BEFORE)
    with pytest.raises(CannotContinue):
        Session.resume(screen, random.Random(3), answers, "not-the-step")
    assert screen.history == []


def finished_run(says):
    """The first simulated run that ends with a setting."""
    for seed in range(20):
        screen = FakeFilter(BEFORE)
        session = Session(screen, random.Random(seed), no_field, no_field)
        steps = drive(session, screen, helped_by_red, random.Random(seed + 10_000), says=says)
        if steps[-1].result.verdict == "recommend":
            return steps[-1].result, screen
    raise AssertionError("no run ended with a setting")


def test_colors_named_wrong_under_the_filter_give_a_gentler_second_result():
    def pinkish(step, state):
        return "pink" if state.enabled and state.red > 0.3 and step.name != "blue" else step.name

    result, screen = finished_run(pinkish)
    assert result.natural.candidate is None or result.natural.candidate.strength <= 0.3
    assert result.natural.right == len(SWATCHES)
    assert result.natural_state != result.state
    worst = next(n for n in result.namings if n.candidate == result.best)
    assert worst.right < 3 and ("orange", "pink") in worst.missed
    assert screen.state == BEFORE


def test_when_names_never_change_one_setting_does_both():
    result, _ = finished_run(lambda step, _state: step.name)
    assert result.natural.right == len(SWATCHES)
    assert result.natural.candidate is not None


@pytest.mark.parametrize("which", ["Now the real test", "measured once more"])
def test_stopping_at_a_break_without_a_filter_change_still_turns_the_filter_off(which):
    """The person's own filter must not stay on for the no-filter questions."""
    unclear = unhelped(model.predict("deutan", 0.6))
    for seed in range(60):
        screen = FakeFilter(BEFORE)
        whole = Session(screen, random.Random(seed), no_field, no_field)
        steps = drive(whole, screen, unclear, random.Random(seed + 10_000))
        stop = next((i for i, s in enumerate(steps) if which in s.title + s.progress), None)
        if stop is not None:
            break
    screen = FakeFilter(BEFORE)
    fields = {"trial_field": no_field, "pair_field": no_field}
    later = Session.resume(
        screen, random.Random(seed), whole.answers[:stop], steps[stop].id, **fields
    )
    assert later.next().kind == "switch_filter" and later.next().wait_seconds == ADAPT_SECONDS
    assert not screen.state.enabled
    assert later.answer(later.next().id, None) and later.next().id == steps[stop].id
    assert later.answer(later.next().id, None) and later.next().kind == "trial"
    assert not screen.state.enabled


def test_truest_prefers_more_names_then_more_help():
    mild, full = Candidate("deutan", 0.25), Candidate("deutan", 1.0)
    gains = {mild: 0.4, full: 2.0}
    off = Naming(None, 11)
    assert truest((off, Naming(mild, 11), Naming(full, 7)), full, gains).candidate == mild
    assert truest((off, Naming(mild, 8), Naming(full, 7)), full, gains).candidate is None
    assert truest((off, Naming(mild, 10), Naming(full, 10)), full, gains).candidate == full
    # A gentle setting that made things worse never counts, however well it did on names.
    three = (Naming(None, 9), Naming(mild, 11), Naming(full, 7))
    assert truest(three, full, {mild: -0.6, full: 2.0}).candidate is None
    assert truest(three, full, {mild: 0.01, full: 2.0}).candidate is None
    # The best setting passed the full check, so a poor short test does not count against it.
    near = (Naming(None, 10), Naming(full, 11))
    assert truest(near, full, {full: -0.1}).candidate == full
