from dataclasses import replace

import pytest

from colorblind_tuner.model import Estimate
from colorblind_tuner.naming import Naming
from colorblind_tuner.staircase import CEILING, Threshold
from colorblind_tuner.steps import Candidate, Comparison, Result, Tried
from colorblind_tuner.summary import summarize


def scores(protan, deutan, tritan=None):
    given = {"protan": protan, "deutan": deutan, "tritan": tritan}
    return {axis: Threshold(v / 10_000, False) for axis, v in given.items() if v is not None}


RED_GREEN = ("protan", "deutan")
# Made up: helped a lot, type unclear, no-filter scores that moved.
HELPED = Result(
    "recommend",
    Estimate("deutan", 0.5, True, "moderate"),
    scores(160, 240, 70),
    Candidate("deutan", 1.0),
    Comparison(RED_GREEN, RED_GREEN, scores(200, 320), scores(80, 64)),
    4,
    9,
)


def test_a_helpful_filter_is_explained_in_plain_words():
    shown = summarize(HELPED)
    text = " ".join(shown["paragraphs"])
    assert "about 3.5 times smaller" in text
    assert "red-green scores moved from outside the normal range to inside it" in text
    assert "lean green-weak, but red-weak fits almost as well" in text
    assert [tile["value"] for tile in shown["tiles"]] == [
        "Green-weak",
        "Moderate",
        "Green/Red filter (Deuteranopia)",
    ]
    assert "100 percent" in shown["tiles"][2]["note"]


def test_chart_numbers_are_multiples_of_each_lines_own_limit():
    shown = summarize(HELPED)
    assert [row["value"] for row in shown["baseline"]] == [1.6, 2.4, 0.467]
    assert [row["note"] for row in shown["baseline"]] == [
        "Outside normal",
        "Outside normal",
        "Inside normal",
    ]
    assert [(row["off"], row["on"]) for row in shown["comparison"]] == [(2.0, 0.8), (3.2, 0.64)]
    assert [row["note"] for row in shown["comparison"]] == ["2.5 times better", "5.0 times better"]
    assert shown["pair"] == {"total": 12, "off": 4, "on": 9, "guess": 3}


def test_inside_normal_is_not_claimed_when_one_line_stays_outside():
    fresh = replace(HELPED.comparison, on=scores(80, 120))
    text = " ".join(summarize(replace(HELPED, comparison=fresh))["paragraphs"])
    assert "times smaller" in text and "inside it" not in text


def test_moving_scores_are_flagged_and_steady_ones_are_not():
    assert "differed from each other" in summarize(HELPED)["trust"][0]
    steady = replace(HELPED, baseline=scores(195, 310, 70))
    assert not any("differed" in line for line in summarize(steady)["trust"])


def test_worse_and_unchanged_lines_are_named_as_such():
    fresh = replace(HELPED.comparison, off=scores(100, 100), on=scores(200, 105))
    rows = summarize(replace(HELPED, verdict="none", comparison=fresh))["comparison"]
    assert [row["note"] for row in rows] == ["2.0 times worse", "About the same"]


def test_a_score_at_the_limit_says_or_more():
    baseline = {**HELPED.baseline, "protan": Threshold(CEILING, True)}
    row = summarize(replace(HELPED, baseline=baseline))["baseline"][0]
    assert row["text"] == "11.0 or more" and row["note"] == "Outside normal"


def test_blue_yellow_results_say_so():
    fresh = Comparison(
        ("tritan",),
        ("protan",),
        {"tritan": Threshold(0.06, False), "protan": Threshold(0.005, False)},
        {"tritan": Threshold(0.02, False), "protan": Threshold(0.005, False)},
    )
    result = replace(
        HELPED,
        estimate=Estimate("tritan", 0.8, False, "strong"),
        best=Candidate("tritan", 0.5),
        comparison=fresh,
    )
    text = " ".join(summarize(result)["paragraphs"])
    assert "blue-yellow differences about 3.0 times smaller" in text
    assert "fits blue-weak vision best" in text


@pytest.mark.parametrize("verdict", ["normal", "mixed"])
def test_no_type_means_no_tiles_and_no_recommendation(verdict):
    shown = summarize(Result(verdict, Estimate(verdict, 0.0, False, "none"), HELPED.baseline))
    assert shown["tiles"] == [] and shown["comparison"] == [] and shown["pair"] is None
    assert "No filter is recommended." in shown["paragraphs"]


def test_no_helpful_filter_suggests_a_retest_and_shows_no_setting():
    shown = summarize(replace(HELPED, verdict="none", best=None, comparison=None, pair_on=None))
    assert "Every setting tried made another" in " ".join(shown["paragraphs"])
    assert len(shown["tiles"]) == 2 and shown["pair"]["on"] is None


def test_a_stopped_test_has_no_summary():
    assert summarize(Result("cancelled")) is None


def test_a_setting_turned_down_for_harm_says_which_line():
    fresh = replace(HELPED.comparison, off=scores(100, 400), on=scores(160, 50))
    text = " ".join(summarize(replace(HELPED, verdict="none", comparison=fresh))["paragraphs"])
    assert "clearly worse on the red cone test" in text and "No setting beat" not in text


def test_a_setting_that_did_too_little_says_so():
    fresh = replace(HELPED.comparison, off=scores(100, 100), on=scores(100, 95))
    text = " ".join(summarize(replace(HELPED, verdict="none", comparison=fresh))["paragraphs"])
    assert "No setting beat having no filter" in text


def test_a_recommendation_names_a_line_that_got_worse():
    fresh = replace(HELPED.comparison, off=scores(100, 400), on=scores(140, 100))
    text = " ".join(summarize(replace(HELPED, comparison=fresh))["paragraphs"])
    assert "worse on the red cone test" in text
    assert "trade-off" not in " ".join(summarize(HELPED)["paragraphs"])


def test_scores_at_the_measuring_limit_are_not_treated_as_exact():
    top = Threshold(CEILING, True)
    off = {"protan": top, "deutan": top}
    fresh = replace(HELPED.comparison, off=off, on={**scores(100, 100), "deutan": top})
    rows = summarize(replace(HELPED, comparison=fresh))["comparison"]
    assert [row["note"] for row in rows] == ["At least 11.0 times better", "Too large to compare"]
    fresh = replace(HELPED.comparison, off=off, on=scores(100, 100))
    text = summarize(replace(HELPED, comparison=fresh))["paragraphs"][0]
    assert "at least 11.0 times smaller" in text


def test_a_score_just_past_the_limit_does_not_read_as_the_limit():
    row = summarize(replace(HELPED, baseline=scores(104, 245, 82)))["baseline"][0]
    assert (row["text"], row["note"]) == ("1.04", "Outside normal")


def test_before_and_after_is_only_mentioned_when_measured():
    normal = Result("normal", Estimate("normal", 0.0, False, "none"), scores(50, 50, 50))
    assert "before and after" not in " ".join(summarize(normal)["trust"])
    assert "before and after" in " ".join(summarize(HELPED)["trust"])


FULL, HALF = Candidate("deutan", 1.0), Candidate("deutan", 0.5)
OFF_NAMES = Naming(None, 11, (("brown", "green"),))
FULL_NAMES = Naming(FULL, 7, (("orange", "pink"), ("orange", "pink"), ("red", "not sure")))
TWO_RESULTS = replace(
    HELPED,
    tried=(
        Tried(FULL, 2.0, False, "deutan", "tritan"),
        Tried(HALF, 1.0, True, "deutan", "tritan"),
    ),
    namings=(FULL_NAMES, OFF_NAMES),
    natural=OFF_NAMES,
)


def test_the_second_result_says_which_setting_keeps_color_names():
    shown = summarize(TWO_RESULTS)
    natural = shown["natural"]
    assert natural["setting"] == "Color Filters off" and not natural["same"]
    assert "11 of 12" in natural["text"] and "against 7" in natural["text"]
    assert [row["right"] for row in natural["rows"]] == [11, 7]
    assert natural["rows"][1]["missed"] == "Orange looked pink twice, 1 not sure"
    assert shown["tiles"][-1]["value"] == "Color Filters off"
    same = summarize(replace(TWO_RESULTS, natural=FULL_NAMES))["natural"]
    assert same["same"] and "do not have to choose" in same["text"]


def test_a_setting_that_named_one_more_is_mentioned():
    ten = replace(FULL_NAMES, right=10)
    text = summarize(replace(TWO_RESULTS, namings=(ten, OFF_NAMES), natural=ten))["natural"]["text"]
    assert "Color Filters off got 11, close enough to be luck." in text
    turned_down = (FULL_NAMES, replace(OFF_NAMES, right=8), Naming(HALF, 12))
    shown = summarize(replace(TWO_RESULTS, namings=turned_down, natural=turned_down[1]))
    assert "got 12, but it did not pass its short test." in shown["natural"]["text"]


def test_every_tried_setting_is_charted():
    rows = summarize(TWO_RESULTS)["tried"]["rows"]
    assert [row["gain"] for row in rows] == [1.0, 2.0]
    assert "Turned down: worse on the" in rows[0]["note"]
    assert rows[1]["text"] == "4.0 times better" and "Picked" in rows[1]["note"]
    assert summarize(HELPED)["tried"] is None


def test_the_pink_is_explained_only_when_a_filter_is_recommended():
    assert "pinkish" in " ".join(summarize(HELPED)["changes"])
    assert summarize(replace(HELPED, verdict="none"))["changes"] == []
