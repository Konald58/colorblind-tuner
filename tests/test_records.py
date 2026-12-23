import json
import stat
import sys
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from colorblind_tuner.history import describe_history
from colorblind_tuner.pace import Pace
from colorblind_tuner.records import PastRun, Progress, Records
from colorblind_tuner.staircase import CEILING, Threshold
from colorblind_tuner.steps import Candidate

WHEN = datetime(2026, 3, 14, 9, 30, tzinfo=UTC)


def scores(protan, deutan, tritan):
    given = {"protan": protan, "deutan": deutan, "tritan": tritan}
    return {axis: Threshold(v / 10_000, False) for axis, v in given.items()}


def pair(protan, deutan):
    return {"protan": Threshold(protan / 1e4, False), "deutan": Threshold(deutan / 1e4, False)}


RUN = PastRun(
    WHEN,
    "recommend",
    scores(160, 240, 70),
    1,
    Candidate("deutan", 1.0),
    pair(200, 320),
    pair(80, 64),
    0.25,
)
PROGRESS = Progress(2**64 - 1, (None, "up", "orange"), "abc", "2026-03-14T09:00+00:00")


@pytest.fixture
def records(tmp_path):
    return Records(tmp_path / "new")


def test_runs_come_back_oldest_first_and_only_the_user_can_read_them(records):
    limit = replace(RUN, finished=WHEN.replace(day=10), best=None, off=None, on=None, natural=None)
    limit = replace(limit, baseline={**RUN.baseline, "tritan": Threshold(CEILING, True)})
    records.add_run(RUN)
    records.add_run(limit)
    assert records.runs() == [limit, RUN]
    # Windows has no such bits: there the user folder itself is private.
    if sys.platform != "win32":
        assert stat.S_IMODE(records.runs_path.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "[]",
        "{}",
        lambda d: {**d, "verdict": "x"},
        lambda d: {**d, "finished": "2026-03-14"},
        lambda d: {**d, "readings": True},
        lambda d: {**d, "best": ["rm", 1]},
        lambda d: {**d, "best": ["deutan", 9]},
        lambda d: {**d, "baseline": {"protan": [0.01, False]}},
        lambda d: {**d, "baseline": {**d["baseline"], "protan": [float("nan"), False]}},
        lambda d: {**d, "off": None},
        lambda d: {**d, "natural": 7},
        lambda d: {**d, "started": 5},
        lambda d: {**d, "readings": 10**9},
        lambda d: {**d, "baseline": {**d["baseline"], "protan": [10**400, False]}},
    ],
)
def test_a_damaged_line_is_skipped_and_kept(records, bad, caplog):
    records.add_run(RUN)
    good = records.runs_path.read_text().strip()
    line = bad if isinstance(bad, str) else json.dumps(bad(json.loads(good)))
    records.runs_path.write_text(f"{line}\n{good}")
    assert records.runs() == [RUN]
    assert "Skipping line 1" in caplog.text
    records.add_run(RUN)
    assert len(records.runs()) == 2
    assert records.runs_path.read_text().startswith(line)


def test_progress_round_trip_and_clear(records):
    assert records.progress() is None
    records.save_progress(PROGRESS)
    assert records.progress() == PROGRESS
    records.clear_progress()
    records.clear_progress()
    assert records.progress() is None


@pytest.mark.parametrize(
    "change",
    [
        {"version": 0},
        {"answers": []},
        {"answers": ["sideways"]},
        {"answers": 3},
        {"answers": [["up"]]},
        {"seed": "1"},
        {"started": "yesterday"},
        {"step_id": None},
    ],
)
def test_unusable_progress_is_ignored(records, change):
    records.save_progress(PROGRESS)
    data = json.loads(records.progress_path.read_text())
    records.progress_path.write_text(json.dumps({**data, **change}))
    assert records.progress() is None


def test_history_combines_runs_and_uses_the_fresh_pair():
    shown = describe_history([RUN, RUN, replace(RUN, verdict="none")])
    text = " ".join(shown["together"])
    assert "Your 3 runs together fit green-weak vision best" in text
    assert "Green/Red filter (Deuteranopia), 100 percent, in 2 of 3 runs" in text
    red = shown["charts"][0]["rows"][0]
    assert (red["off"], red["on"]) == (2.0, 0.8)
    blue = shown["charts"][2]["rows"][0]
    assert (blue["off"], blue["on"]) == (0.467, None)
    assert shown["table"][0]["natural"].endswith("lowest intensity")
    assert shown["table"][2]["setting"] == "None"


def test_history_edges():
    assert describe_history([])["count"] == 0
    assert "another day" in describe_history([RUN])["together"][0]
    many = describe_history([RUN] * 13)
    assert many["hidden"] == 3 and len(many["table"]) == 10
    normal = PastRun(WHEN, "normal", scores(60, 60, 60))
    assert "normal range" in describe_history([normal, normal])["together"][0]
    assert describe_history([normal])["table"][0]["natural"] == "Not measured"


def test_pace_follows_the_person_and_never_goes_back():
    pace = Pace()
    before = pace.describe(0, 300, 10)
    assert before == {"share": 0.0, "left": "About 19 minutes left"}
    for _ in range(10):
        pace.add(6.0)
    pace.add(500)
    assert pace.describe(100, 300, 0) == {"share": 0.25, "left": "About 30 minutes left"}
    assert pace.describe(110, 500, 0)["share"] == 0.25
    assert pace.describe(400, 3, 0)["left"] == "About a minute left"
    assert Pace().describe(0, 0, 0)["share"] == 0.0


def test_one_test_saved_twice_counts_once(records):
    run = replace(RUN, started="2026-03-14T09:00+00:00")
    records.add_run(run)
    records.add_run(replace(run, finished=WHEN.replace(hour=10)))
    assert records.runs() == [run]


def test_a_setting_that_rarely_won_is_not_called_the_usual_one():
    lost = replace(RUN, verdict="none")
    text = " ".join(describe_history([RUN, lost, lost])["together"])
    assert "Most often" not in text and "No single setting" in text


def test_hundreds_of_runs_can_still_be_combined():
    assert "Your 400 runs together" in describe_history([RUN] * 400)["together"][0]
