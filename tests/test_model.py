import pytest

from colorblind_tuner import model
from colorblind_tuner.color import AXES
from colorblind_tuner.staircase import CEILING, Threshold


def thresholds(values):
    return {axis: Threshold(values[axis], values[axis] >= CEILING) for axis in AXES}


@pytest.mark.parametrize("kind", ["protan", "deutan"])
@pytest.mark.parametrize("severity", [0.6, 0.8, 1.0])
def test_predicted_thresholds_fit_back(kind, severity):
    got = model.estimate(thresholds(model.predict(kind, severity)))
    assert got.kind == kind
    assert got.severity == pytest.approx(severity, abs=0.1)


@pytest.mark.parametrize("kind", ["protan", "deutan"])
def test_mild_red_green_is_ambiguous(kind):
    got = model.estimate(thresholds(model.predict(kind, 0.4)))
    assert got.ambiguous


@pytest.mark.parametrize("kind", ["protan", "deutan"])
def test_strength_0_2_is_inside_the_normal_limits(kind):
    predicted = model.predict(kind, 0.2)
    assert all(predicted[axis] <= model.NORMAL_LIMIT[axis] for axis in AXES)
    assert model.estimate(thresholds(predicted)).kind == "normal"


def test_typical_normal():
    got = model.estimate(thresholds(model.NORMAL_TYPICAL))
    assert (got.kind, got.ambiguous, got.label) == ("normal", False, "none")


def test_everything_at_the_limit_is_mixed():
    got = model.estimate(thresholds(dict.fromkeys(AXES, CEILING)))
    assert got.kind == "mixed"


def test_blue_loss_is_tritan_and_never_red_green_ambiguous():
    got = model.estimate(thresholds(model.predict("tritan", 1.0)))
    assert (got.kind, got.ambiguous, got.label) == ("tritan", False, "strong")


@pytest.mark.parametrize(("severity", "label"), [(0.3, "mild"), (0.5, "moderate"), (0.7, "strong")])
def test_labels(severity, label):
    assert model._label(severity) == label


def test_simulation_interpolates_between_listed_strengths():
    colour = (0.5, 0.2, 0.1)
    low, mid, high = (model.simulate(colour, "protan", s) for s in (0.2, 0.3, 0.4))
    assert mid == pytest.approx([(a + b) / 2 for a, b in zip(low, high, strict=True)])
    assert model.simulate(colour, "deutan", 0.0) == pytest.approx(colour)
