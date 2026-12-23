"""The macOS color filter, a stand-in for tests, and a stand-in for manual mode.

The MediaAccessibility functions are undocumented. Evidence for every signature
used here is in docs/filter-api.md.
"""

import ctypes
from dataclasses import dataclass, replace
from typing import Protocol

from colorblind_tuner.model import Deficiency
from colorblind_tuner.wording import MAX_STRENGTH, MIN_STRENGTH

FRAMEWORK = "/System/Library/Frameworks/MediaAccessibility.framework/MediaAccessibility"
COLOR_CATEGORY = 1
TYPE_CODES: dict[Deficiency, int] = {"protan": 2, "deutan": 4, "tritan": 8}
DEFAULT_STRENGTH = 0.5
CHANNELS = ("Red", "Green", "Blue")


class FilterError(Exception):
    """The filter could not be read or changed."""


class FilterUnavailable(FilterError):
    """This Mac does not offer the functions, so only manual mode works."""


@dataclass(frozen=True)
class FilterState:
    enabled: bool
    type_code: int
    red: float
    green: float
    blue: float


OFF = FilterState(False, TYPE_CODES["deutan"], DEFAULT_STRENGTH, DEFAULT_STRENGTH, DEFAULT_STRENGTH)


class Filter(Protocol):
    manual: bool

    def read(self) -> FilterState: ...

    def write(self, state: FilterState) -> None: ...


class MacFilter:
    manual = False

    def __init__(self, library: object | None = None) -> None:
        try:
            lib = library if library is not None else ctypes.CDLL(FRAMEWORK)
            self._bind(lib)
        except (OSError, AttributeError) as error:
            raise FilterUnavailable("The macOS color filter functions were not found.") from error

    def _bind(self, lib: object) -> None:
        def function(name: str, result: type | None, *arguments: type):
            found = getattr(lib, "MADisplayFilterPref" + name)
            found.restype, found.argtypes = result, list(arguments)
            return found

        number, flag, real = ctypes.c_long, ctypes.c_bool, ctypes.c_double
        self._get_type = function("GetType", number, number)
        self._set_type = function("SetType", None, number, number)
        self._get_enabled = function("GetCategoryEnabled", flag, number)
        self._set_enabled = function("SetCategoryEnabled", None, number, flag)
        self._get_strength = [function(f"Get{c}ColorCorrectionIntensity", real) for c in CHANNELS]
        self._set_strength = [
            function(f"Set{c}ColorCorrectionIntensity", None, real) for c in CHANNELS
        ]

    def read(self) -> FilterState:
        red, green, blue = (get() for get in self._get_strength)
        return FilterState(
            bool(self._get_enabled(COLOR_CATEGORY)),
            int(self._get_type(COLOR_CATEGORY)),
            red,
            green,
            blue,
        )

    def write(self, state: FilterState) -> None:
        # Switching off goes first so the old filter never flashes with new values.
        if not state.enabled:
            self._set_enabled(COLOR_CATEGORY, False)
        for setter, value in zip(
            self._set_strength, (state.red, state.green, state.blue), strict=True
        ):
            setter(value)
        self._set_type(COLOR_CATEGORY, state.type_code)
        if state.enabled:
            self._set_enabled(COLOR_CATEGORY, True)
        if not _matches(self.read(), state):
            raise FilterError(
                "The Mac did not keep the color filter setting. "
                "To move the settings yourself, start again with --manual."
            )


def _matches(actual: FilterState, wanted: FilterState) -> bool:
    if (actual.enabled, actual.type_code) != (wanted.enabled, wanted.type_code):
        return False
    pairs = zip(
        (actual.red, actual.green, actual.blue),
        (wanted.red, wanted.green, wanted.blue),
        strict=True,
    )
    return all(abs(a - max(MIN_STRENGTH, w)) < 0.01 for a, w in pairs)


class FakeFilter:
    """In memory only. `fail_writes` makes the next writes fail part way."""

    manual = False

    def __init__(self, state: FilterState = OFF) -> None:
        self.state = state
        self.history: list[FilterState] = []
        self.fail_writes = 0

    def read(self) -> FilterState:
        return self.state

    def write(self, state: FilterState) -> None:
        if self.fail_writes:
            self.fail_writes -= 1
            self.state = replace(self.state, enabled=state.enabled)
            raise FilterError("The color filter could not be changed.")
        self.state = state
        self.history.append(state)


class ManualFilter(FakeFilter):
    """Used on Windows, or when the Mac functions are missing: the person moves the settings."""

    manual = True


def recommended_state(kind: Deficiency, strength: float) -> FilterState:
    value = min(MAX_STRENGTH, max(MIN_STRENGTH, strength))
    levels = {name: DEFAULT_STRENGTH for name in TYPE_CODES}
    levels[kind] = value
    return FilterState(True, TYPE_CODES[kind], *levels.values())
