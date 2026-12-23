"""What is different on Windows, where the person moves the settings."""

import random
import sys

import pytest
from observers import drive
from people import helped_by_red

from colorblind_tuner import __main__ as cli
from colorblind_tuner import summary, wording
from colorblind_tuner.app import App
from colorblind_tuner.filters import FilterUnavailable, MacFilter, ManualFilter
from colorblind_tuner.records import Progress, Records
from colorblind_tuner.report import describe_result
from colorblind_tuner.session import Session
from colorblind_tuner.steps import Candidate
from colorblind_tuner.store import GuardedFilter


def finish(seed, fixed):
    screen = ManualFilter()
    session = Session(screen, random.Random(seed), lambda *_: (), lambda *_: (), fixed=fixed)
    return drive(session, screen, helped_by_red, random.Random(seed + 10_000))


def helped(fixed):
    runs = (finish(seed, fixed) for seed in range(20))
    return next(steps for steps in runs if steps[-1].result.verdict == "recommend")


def test_steps_use_windows_names_and_reset_color_boost(windows):
    steps = " ".join(wording.manual_steps(Candidate("protan", 0.5)))
    assert "Red-green (red weak, protanopia)" in steps
    assert "Press Reset" in steps and "Color boost" in steps
    assert "about 50 percent" in steps
    assert "System Settings" not in steps


def test_the_left_end_of_the_slider_is_never_used(windows):
    assert wording.slider_percent(wording.MIN_STRENGTH) == 25
    assert wording.slider_percent(wording.MAX_STRENGTH) == 100


@pytest.mark.parametrize("fixed", [False, True])
def test_a_whole_run_never_mentions_the_mac(windows, fixed):
    steps = helped(fixed)
    shown = describe_result(steps[-1].result, manual=True)
    said = " ".join(line for step in steps for line in step.instructions) + str(shown)
    assert "System Settings" not in said and "Red/Green filter" not in said
    assert "Red-green (red weak, protanopia)" in said
    assert not shown["can_apply"]


def test_without_a_slider_each_filter_is_tried_once_at_its_own_strength(windows):
    steps = helped(fixed=True)
    result = steps[-1].result
    tried = [item.candidate for item in result.tried]
    assert tried and all(item.fixed and item.strength == 1.0 for item in tried)
    assert len({item.kind for item in tried}) == len(tried)
    said = " ".join(line for step in steps for line in step.instructions)
    assert "Set Intensity" not in said and "Drag Intensity" not in said
    assert "no Intensity slider" in str(describe_result(result, manual=True))
    assert len(steps) < len(helped(fixed=False))


@pytest.mark.parametrize("fixed", [False, True])
def test_the_work_left_ends_at_zero(windows, fixed):
    screen = ManualFilter()
    session = Session(screen, random.Random(3), lambda *_: (), lambda *_: (), fixed=fixed)
    drive(session, screen, helped_by_red, random.Random(4))
    assert session.remaining() == (0, 0)


def test_an_unfinished_test_without_a_slider_continues_without_one(windows, tmp_path):
    records = Records(tmp_path / "data")
    first = App(GuardedFilter(ManualFilter(), tmp_path / "a.json"), records=records)
    step = first.start(fixed=True)
    first.answer(step["id"], None)
    assert records.progress().fixed is True
    second = App(GuardedFilter(ManualFilter(), tmp_path / "b.json"), records=records)
    second.resume()
    assert second._session._run.fixed is True


def test_progress_from_before_windows_support_has_a_slider(tmp_path):
    records = Records(tmp_path / "data")
    records.save_progress(Progress(1, ("up",), "abc", "2026-03-14T09:00+00:00"))
    text = records.progress_path.read_text(encoding="utf-8")
    assert ', "fixed": false' in text
    records.progress_path.write_text(text.replace(', "fixed": false', ""), encoding="utf-8")
    assert records.progress().fixed is False
    records.progress_path.write_text(text.replace("false", '"no"'), encoding="utf-8")
    assert records.progress() is None


def test_the_program_never_opens_a_real_filter(windows, monkeypatch, caplog):
    monkeypatch.setattr(cli, "MacFilter", lambda: pytest.fail("opened the Mac filter"))
    served = []
    monkeypatch.setattr(cli, "serve", served.append)
    for flags in ([], ["--manual"]):
        assert cli.main([*flags, "--port", "0"]) == 0
        served[-1].server_close()
        assert type(served[-1].app.guard.inner) is ManualFilter
    assert cli.main(["--check-filter"]) == 1
    assert "for Macs" in caplog.text


def test_other_systems_are_told_to_use_the_demo(monkeypatch, caplog):
    monkeypatch.setattr(cli, "ON_MAC", False)
    assert cli.main([]) == 1
    assert "--demo" in caplog.text


@pytest.mark.native
@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_a_real_windows_computer_is_recognized():
    assert wording.system() is wording.WINDOWS
    assert cli.ON_WINDOWS
    with pytest.raises(FilterUnavailable):
        MacFilter()


def test_no_filter_is_named_the_way_windows_spells_it(windows):
    assert summary._setting(None) == "Color filters off"
