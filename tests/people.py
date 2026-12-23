"""Simulated people, and how a filter changes what they can see."""

from colorblind_tuner import model
from colorblind_tuner.filters import TYPE_CODES

PROTAN = model.predict("protan", 0.8)


def unhelped(thresholds):
    return lambda _state: thresholds


def helped_by_red(state):
    """Red-green thresholds halve under red 0.75, less on either side."""
    if not (state.enabled and state.type_code == TYPE_CODES["protan"]):
        return PROTAN
    factor = 0.5 ** max(0.0, 1 - abs(state.red - 0.75) / 0.5)
    return {
        "protan": PROTAN["protan"] * factor,
        "deutan": PROTAN["deutan"] * factor,
        "tritan": PROTAN["tritan"],
    }
