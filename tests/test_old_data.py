"""Saved runs from when the program was called hueshift."""

import pytest

from colorblind_tuner import __main__ as cli
from colorblind_tuner import store
from colorblind_tuner.filters import FakeFilter
from colorblind_tuner.lock import single_copy


@pytest.fixture
def old(monkeypatch):
    monkeypatch.setattr(cli, "MacFilter", FakeFilter)
    monkeypatch.setattr(cli, "serve", lambda web: web.server_close())
    folder = store.old_folder()
    folder.mkdir(parents=True)
    (folder / "runs.jsonl").write_text("saved run\n", encoding="utf-8")
    (folder / "hueshift.lock").touch()
    return folder


def contents(folder):
    return {file.name: file.read_bytes() for file in folder.iterdir()}


def test_runs_are_copied_once_and_the_old_folder_stays_as_it_was(old):
    before = contents(old)
    new = store.default_path().parent
    assert cli.main(["--port", "0"]) == 0
    assert (new / "runs.jsonl").read_text(encoding="utf-8") == "saved run\n"
    assert not (new / "hueshift.lock").exists()
    (new / "runs.jsonl").write_text("newer\n", encoding="utf-8")
    assert cli.main(["--port", "0"]) == 0
    assert (new / "runs.jsonl").read_text(encoding="utf-8") == "newer\n"
    assert contents(old) == before


def test_a_failed_copy_stops_the_start_and_leaves_nothing_half_done(old, monkeypatch, caplog):
    def full(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(store.shutil, "copy2", full)
    assert cli.main(["--port", "0"]) == 1
    assert "disk full" in caplog.text
    assert [folder.name for folder in old.parent.iterdir()] == ["hueshift"]


def test_nothing_is_copied_while_the_old_program_runs(old, caplog):
    with single_copy(old / "hueshift.lock"):
        assert cli.main(["--port", "0"]) == 1
    assert "already running" in caplog.text
    assert not store.default_path().parent.exists()


def test_the_demo_copies_nothing(old):
    assert cli.main(["--demo", "--port", "0"]) == 0
    assert not store.default_path().parent.exists()
