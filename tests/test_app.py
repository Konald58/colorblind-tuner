import random
from dataclasses import replace

import pytest

from colorblind_tuner.app import App, Refused
from colorblind_tuner.filters import (
    FakeFilter,
    FilterError,
    FilterState,
    ManualFilter,
    recommended_state,
)
from colorblind_tuner.steps import Result, Step
from colorblind_tuner.store import GuardedFilter, load_previous, save_previous

BEFORE = FilterState(True, 8, 0.4, 0.6, 0.8)
WANTED = recommended_state("protan", 0.75)


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Finished:
    """A session that already ended with a recommendation."""

    finished = True

    answers = ()

    def remaining(self):
        return 0, 0

    def __init__(self, state=WANTED, natural=None):
        result = Result("cancelled", state=state, natural_state=natural)
        self.step = Step("result", "r", result=result)

    def next(self):
        return self.step


@pytest.fixture
def parts(tmp_path):
    screen, clock = FakeFilter(BEFORE), Clock()
    app = App(GuardedFilter(screen, tmp_path / "p.json"), random.Random(0), clock)
    return app, screen, clock


def test_recover_restores_what_a_killed_run_left(parts):
    app, screen, _ = parts
    save_previous(WANTED, app.guard.path)
    app.recover()
    assert screen.state == WANTED
    assert load_previous(app.guard.path) is None


def test_recover_logs_and_keeps_the_file_when_it_fails(parts, caplog):
    app, screen, _ = parts
    save_previous(WANTED, app.guard.path)
    screen.fail_writes = 1
    app.recover()
    assert load_previous(app.guard.path) == WANTED
    assert "Could not restore" in caplog.text


def test_missing_heartbeat_restores(parts):
    app, screen, clock = parts
    app.check_heartbeat()
    step = app.start()
    assert screen.state != BEFORE
    clock.now = 149
    app.next(step["id"])
    clock.now = 298
    app.check_heartbeat()
    assert screen.state != BEFORE
    clock.now = 300
    app.check_heartbeat()
    assert screen.state == BEFORE
    assert load_previous(app.guard.path) is None
    result = app.next()["result"]
    assert result["title"] == "Test stopped"
    assert any("stopped answering" in line for line in result["lines"])


def test_a_forgotten_tab_does_not_keep_the_run_alive(parts):
    app, screen, clock = parts
    old = app.start()
    app.answer(old["id"], None)
    clock.now = 149
    app.next(old["id"])
    app.next()
    app.answer(old["id"], "up")
    clock.now = 151
    app.check_heartbeat()
    assert screen.state == BEFORE


def test_an_answer_counts_as_a_heartbeat(parts):
    app, screen, clock = parts
    step = app.start()
    clock.now = 149
    app.answer(step["id"], None)
    clock.now = 298
    app.check_heartbeat()
    assert screen.state != BEFORE


def test_a_filter_error_is_in_the_result(parts):
    app, screen, _ = parts
    screen.fail_writes = 1
    result = app.start()["result"]
    assert result["title"] == "Test stopped"
    assert any("could not be changed" in line for line in result["lines"])
    assert screen.state == BEFORE


def test_a_result_is_shown_even_when_putting_back_fails(parts):
    app, screen, _ = parts
    app.start()
    screen.fail_writes = 9
    result = app.cancel()["result"]
    assert any("could not be put back" in line for line in result["lines"])
    assert load_previous(app.guard.path) == BEFORE


def test_starting_again_restores_first(parts):
    app, screen, _ = parts
    app.start()
    app.start()
    app.cancel()
    assert screen.state == BEFORE


def test_shutdown_restores_and_refuses_more(parts):
    app, screen, _ = parts
    app.start()
    app.shutdown()
    assert screen.state == BEFORE
    for call in (app.start, app.next, app.apply, app.restore):
        with pytest.raises(Refused):
            call()


def test_shutdown_keeps_the_file_when_restoring_fails(parts, caplog):
    app, screen, _ = parts
    app.start()
    screen.fail_writes = 3
    app.shutdown()
    assert load_previous(app.guard.path) == BEFORE
    assert "Start Colorblind Tuner again" in caplog.text


def test_requests_before_start_are_refused(parts):
    app = parts[0]
    for call in (app.next, app.cancel, app.apply, app.restore):
        with pytest.raises(Refused):
            call()
    with pytest.raises(Refused):
        app.answer("x", None)


def test_apply_keeps_the_setting_and_restore_undoes_it(parts):
    app, screen, _ = parts
    assert app.status()["can_restore"] is False
    app._session = Finished()
    assert app.apply()["applied"]
    assert app.apply()["applied"]
    assert screen.state == WANTED
    assert load_previous(app.guard.path) is None
    app.next()
    app.shutdown()
    assert screen.state == WANTED


def test_the_original_can_be_restored_after_a_restart(parts):
    app, screen, _ = parts
    app._session = Finished()
    app.apply()
    app._session = Finished(recommended_state("deutan", 1.0))
    app.apply()
    app.shutdown()
    later = App(GuardedFilter(screen, app.guard.path))
    later.recover()
    assert later.status()["can_restore"] is True
    assert not later.restore()["applied"]
    assert screen.state == BEFORE
    assert later.status()["can_restore"] is False
    with pytest.raises(Refused):
        later.restore()


def test_restore_during_a_run_stops_it_first(parts):
    app, screen, _ = parts
    app._session = Finished()
    app.apply()
    app.start()
    app.restore()
    assert screen.state == BEFORE
    assert app.next()["result"]["title"] == "Test stopped"


def test_a_failed_apply_leaves_the_old_setting(parts):
    app, screen, _ = parts
    app._session = Finished()
    screen.fail_writes = 1
    with pytest.raises(FilterError):
        app.apply()
    assert screen.state == BEFORE


@pytest.mark.parametrize(("screen", "state"), [(FakeFilter(), None), (ManualFilter(), WANTED)])
def test_nothing_to_apply(screen, state, tmp_path):
    app = App(GuardedFilter(screen, tmp_path / "p.json"))
    app._session = Finished(state)
    with pytest.raises(Refused):
        app.apply()


def test_either_result_can_be_applied_and_the_original_comes_back(parts):
    app, screen, _ = parts
    gentle = recommended_state("deutan", 0.25)
    app._session = Finished(natural=gentle)
    app.apply("natural")
    assert screen.state == gentle
    app.apply()
    assert screen.state == WANTED
    app.restore()
    assert screen.state == BEFORE


def answer_some(app, step, count):
    for _ in range(count):
        step = app.answer(step["id"], None)
    return step


def test_a_stopped_test_can_be_continued_after_a_restart(parts):
    app, screen, _ = parts
    step = answer_some(app, app.start(), 12)
    stopped = app.cancel()
    assert any("answers so far are saved" in line for line in stopped["result"]["lines"])
    app.shutdown()
    later = App(GuardedFilter(screen, app.guard.path))
    assert later.status()["unfinished"]["answers"] == 12
    first = later.resume()
    assert first["kind"] == "switch_filter"
    assert screen.state != BEFORE
    assert later.answer(first["id"], None)["id"] == step["id"]
    # The page was reloaded: continuing again picks up the same question.
    again = later.resume()
    assert later.answer(again["id"], None)["id"] == step["id"]
    later.cancel()
    assert screen.state == BEFORE


def test_nothing_to_continue_is_refused(parts):
    with pytest.raises(Refused):
        parts[0].resume()


def test_an_unfinished_test_that_no_longer_fits_is_dropped(parts):
    app, screen, _ = parts
    answer_some(app, app.start(), 6)
    app.cancel()
    saved = app._records.progress()
    app._records.save_progress(replace(saved, step_id="other"))
    with pytest.raises(Refused):
        app.resume()
    assert app.status()["unfinished"] is None
    assert app._records.progress_path.with_name("progress-unusable.json").exists()
    assert screen.state == BEFORE


def test_answers_that_cannot_be_saved_do_not_stop_the_test(parts, monkeypatch, caplog):
    app, _, _ = parts

    def full(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(app._records, "save_progress", full)
    step = app.start()
    assert app.answer(step["id"], None)["kind"] == "trial"
    assert "Could not save" in caplog.text
    lines = app.cancel()["result"]["lines"]
    assert "Nothing was recorded." in lines


def test_stopping_reminds_a_person_who_moved_the_settings_themselves(tmp_path, caplog):
    app = App(GuardedFilter(ManualFilter(), tmp_path / "p.json"), random.Random(1))
    app.start()
    app.shutdown()
    assert "back to how you had them before the test" in caplog.text


def test_status_tells_the_page_it_is_a_demo(tmp_path):
    app = App(GuardedFilter(FakeFilter(), tmp_path / "p.json"), demo=True)
    assert app.status()["demo"] is True
    app._session = Finished()
    assert "demo changed nothing" in app.apply()["message"]
