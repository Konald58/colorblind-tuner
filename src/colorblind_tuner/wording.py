"""What the settings are called, and how to change them by hand, on each system."""

import sys
from dataclasses import dataclass
from typing import Protocol

from colorblind_tuner.model import Deficiency

# The Mac reports anything lower than this as this value.
MIN_STRENGTH, MAX_STRENGTH = 0.25, 1.0


class Setting(Protocol):
    kind: Deficiency
    strength: float
    fixed: bool


@dataclass(frozen=True)
class System:
    name: str
    feature: str
    menu_names: dict[Deficiency, str]
    note_step: str
    open_step: str
    off_step: str
    on_step: str
    before_slider: tuple[str, ...]
    # Slider position, 0 to 1, that the weakest and strongest settings stand for.
    slider_ends: tuple[float, float]


MAC = System(
    name="mac",
    feature="Color Filters",
    menu_names={
        "protan": "Red/Green filter (Protanopia)",
        "deutan": "Green/Red filter (Deuteranopia)",
        "tritan": "Blue/Yellow filter (Tritanopia)",
    },
    note_step="First write down your current Color Filters setting (on or off, filter type and "
    "intensity), so you can put it back afterward.",
    open_step="Open System Settings, then Accessibility, then Display, then Color Filters.",
    off_step="Turn Color Filters off.",
    on_step="Turn Color Filters on.",
    before_slider=(),
    # Assumed: the slider runs from the lowest to the highest value the system reports.
    slider_ends=(0.0, 1.0),
)
WINDOWS = System(
    name="windows",
    feature="Color filters",
    menu_names={
        "protan": "Red-green (red weak, protanopia)",
        "deutan": "Red-green (green weak, deuteranopia)",
        "tritan": "Blue-yellow (tritanopia)",
    },
    # The start page already asked for the note, before the look at the slider.
    note_step="Keep the note of your earlier Color filters setting (on or off, filter, Intensity "
    "and Color boost), so you can put it back afterward.",
    open_step="Open Settings, then Accessibility (Ease of Access on Windows 10), "
    "then Color filters.",
    off_step="Turn Color filters off.",
    on_step="Turn Color filters on.",
    before_slider=("Press Reset, so Color boost is at its usual value. Leave Color boost there.",),
    # Microsoft does not say what the left end does, so it is never used. A setting is
    # simply a place on the slider, the same in the test and in the result.
    slider_ends=(MIN_STRENGTH, MAX_STRENGTH),
)


def system() -> System:
    return WINDOWS if sys.platform == "win32" else MAC


def menu_name(kind: Deficiency) -> str:
    return system().menu_names[kind]


def slider_percent(strength: float) -> int:
    """How far right to move the Intensity slider."""
    value = min(MAX_STRENGTH, max(MIN_STRENGTH, strength))
    share = (value - MIN_STRENGTH) / (MAX_STRENGTH - MIN_STRENGTH)
    left, right = system().slider_ends
    return round(100 * (left + share * (right - left)))


def setting_words(setting: Setting) -> str:
    if setting.fixed:
        return menu_name(setting.kind)
    percent = slider_percent(setting.strength)
    # "0 percent" would read as off, but the filter still works at the slider's left end.
    amount = f"{percent} percent" if percent else "lowest intensity"
    return f"{menu_name(setting.kind)}, {amount}"


def put_back() -> str:
    return f"Now put {system().feature} back to how you had them before the test"


def off_steps() -> list[str]:
    return [system().open_step, system().off_step]


def _slider_step(percent: int) -> str:
    if percent == 0:
        return "Drag Intensity all the way to the left. The filter still works there, gently."
    if percent == 100:
        return "Drag Intensity all the way to the right."
    return f"Set Intensity about {percent} percent of the way from the left end to the right end."


def manual_steps(setting: Setting) -> list[str]:
    here = system()
    steps = [here.open_step, here.on_step, f"Choose {menu_name(setting.kind)}."]
    if setting.fixed:
        return steps
    return [*steps, *here.before_slider, _slider_step(slider_percent(setting.strength))]
