from dataclasses import replace

import pytest

from colorblind_tuner import report
from colorblind_tuner.color import Patch
from colorblind_tuner.model import Estimate
from colorblind_tuner.staircase import CEILING, Threshold
from colorblind_tuner.steps import Candidate, Comparison, Result, Step

BASELINE = {
    "protan": Threshold(CEILING, True),
    "deutan": Threshold(0.02, False),
    "tritan": Threshold(0.007, False),
}
FRESH = Comparison(
    ("protan", "deutan"),
    ("protan", "deutan"),
    {"protan": Threshold(0.04, False), "deutan": Threshold(0.03, False)},
    {"protan": Threshold(0.02, False), "deutan": Threshold(0.025, False)},
)
RESULT = Result(
    "recommend",
    Estimate("protan", 0.8, True, "strong"),
    BASELINE,
    Candidate("protan", 0.75),
    FRESH,
    3,
    7,
)


def test_recommendation_says_type_numbers_pair_and_setting():
    shown = report.describe_result(RESULT, manual=False)
    text = " ".join(shown["lines"])
    for wanted in (
        "protan",
        "strong",
        "1100 or more",
        "400 without",
        "200 with",
        "3 of 12",
        "7 of 12",
    ):
        assert wanted in text
    assert "too close to call" in text
    assert "not a diagnosis" in text
    assert "intensity 0.75" in text
    assert shown["can_apply"] and shown["steps"]


def test_manual_mode_shows_steps_but_no_apply_button():
    shown = report.describe_result(RESULT, manual=True)
    assert shown["steps"] and not shown["can_apply"]
    assert any("back to how you had them" in line for line in shown["lines"])
    assert not any(
        "put Color Filters" in line
        for line in report.describe_result(RESULT, manual=False)["lines"]
    )


@pytest.mark.parametrize("verdict", ["normal", "mixed"])
def test_no_type_means_no_setting(verdict):
    result = Result(verdict, Estimate(verdict, 0.0, False, "none"), BASELINE)
    shown = report.describe_result(result, manual=False)
    assert shown["steps"] == [] and not shown["can_apply"]
    assert "No filter is recommended." in shown["lines"]
    assert not any("Estimated type" in line for line in shown["lines"])


def test_no_accepted_setting_still_reports_the_pair():
    result = Result("none", RESULT.estimate, BASELINE, pair_off=2)
    text = " ".join(report.describe_result(result, manual=False)["lines"])
    assert "2 of 12" in text and "with the best" not in text


def test_the_page_never_gets_the_answer():
    step = Step("trial", "a", patches=(Patch(0, 0, 0.05, (1, 2, 3)),), side="up", axis="protan")
    sent = report.describe_step(step, manual=False)
    assert sent["patches"] == [[0, 0, 0.05, [1, 2, 3]]]
    assert not {"side", "axis", "level"} & set(sent)


def test_the_rule_is_stated_with_both_fresh_lines():
    text = " ".join(report.describe_result(RESULT, manual=False)["lines"])
    assert "Deutan line: 300 without the filter, 250 with it." in text
    assert "protan and deutan lines had to improve on average" in text
    tritan = Comparison(("tritan",), ("protan",), BASELINE, BASELINE)
    blue = Result("none", Estimate("tritan", 0.8, False, "strong"), BASELINE, comparison=tritan)
    text = " ".join(report.describe_result(blue, manual=False)["lines"])
    assert "tritan line had to improve" in text and "protan line" in text


def test_a_stopped_test_keeps_the_reason():
    result = Result("cancelled", reason="The color filter could not be changed.")
    shown = report.describe_result(result, manual=False)
    assert "The color filter could not be changed." in shown["lines"]


def test_manual_mode_reminds_to_put_the_setting_back():
    for result in (RESULT, Result("cancelled")):
        lines = report.describe_result(result, manual=True)["lines"]
        assert any("put Color Filters back" in line for line in lines)


def test_a_failed_restore_is_handed_over_as_a_warning():
    result = replace(RESULT, reason="Could not be put back.")
    assert report.describe_result(result, manual=False)["warning"] == "Could not be put back."


def test_manual_reminder_only_offers_a_setting_that_was_recommended():
    assert "unless" in report.describe_result(RESULT, manual=True)["reminder"]
    none = replace(RESULT, verdict="none")
    assert "unless" not in report.describe_result(none, manual=True)["reminder"]
