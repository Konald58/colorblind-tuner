import pytest
from fake_library import FakeLibrary

from colorblind_tuner import filters
from colorblind_tuner.__main__ import check_filter, main
from colorblind_tuner.filters import FilterState, MacFilter, recommended_state
from colorblind_tuner.steps import Candidate
from colorblind_tuner.store import load_previous
from colorblind_tuner.wording import manual_steps

BEFORE = FilterState(True, 8, 0.4, 0.6, 0.8)


def test_mac_filter_reads_and_writes_every_value():
    library = FakeLibrary()
    mac = MacFilter(library)
    mac.write(BEFORE)
    assert mac.read() == BEFORE
    assert library.calls[-1] == ("Enabled", True)
    mac.write(filters.OFF)
    assert mac.read() == filters.OFF


def test_switching_off_disables_first():
    library = FakeLibrary()
    MacFilter(library).write(filters.OFF)
    assert library.calls[0] == ("Enabled", False)


def test_a_write_the_mac_ignores_is_an_error():
    with pytest.raises(filters.FilterError):
        MacFilter(FakeLibrary(ignore_writes=True)).write(BEFORE)


def test_missing_function_or_framework_is_unavailable():
    with pytest.raises(filters.FilterUnavailable):
        MacFilter(object())
    with pytest.raises(filters.FilterUnavailable):
        MacFilter()


@pytest.mark.parametrize(("kind", "code"), [("protan", 2), ("deutan", 4), ("tritan", 8)])
def test_recommended_state(kind, code):
    state = recommended_state(kind, 0.75)
    assert (state.enabled, state.type_code) == (True, code)
    channel = {"protan": state.red, "deutan": state.green, "tritan": state.blue}[kind]
    assert channel == 0.75


def test_strength_is_kept_in_the_system_range():
    assert recommended_state("protan", 0.1).red == 0.25
    assert recommended_state("protan", 2.0).red == 1.0


def test_manual_steps_name_the_menu_and_slider_position():
    steps = " ".join(manual_steps(Candidate("deutan", 0.625)))
    assert "Green/Red filter (Deuteranopia)" in steps
    assert "50 percent" in steps


def test_check_filter_turns_red_on_then_restores(tmp_path):
    fake = filters.FakeFilter(BEFORE)
    said, waited = [], []
    check_filter(fake, tmp_path / "p.json", lambda _: "", waited.append, said.append)
    assert fake.history[0].type_code == 2
    assert fake.state == BEFORE
    assert waited == [3]
    assert load_previous(tmp_path / "p.json") is None
    assert any("Restored" in line for line in said)


def test_check_filter_restores_when_interrupted(tmp_path):
    fake = filters.FakeFilter(BEFORE)

    def interrupt(_seconds):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        check_filter(fake, tmp_path / "p.json", lambda _: "", interrupt, lambda _: None)
    assert fake.state == BEFORE


def test_main_reports_a_missing_library(caplog):
    assert main(["--check-filter"]) == 1
    assert "not found" in caplog.text
