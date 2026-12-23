import http.client
import json
import random
import signal
import threading
import time

import pytest
from people import helped_by_red

from colorblind_tuner import __main__ as cli
from colorblind_tuner import color, server
from colorblind_tuner.app import App
from colorblind_tuner.filters import FakeFilter, FilterError, FilterState, ManualFilter
from colorblind_tuner.lock import AlreadyRunning, single_copy
from colorblind_tuner.session import Session
from colorblind_tuner.store import GuardedFilter, OriginalUnreadable, load_previous, save_previous

BEFORE = FilterState(True, 8, 0.4, 0.6, 0.8)


@pytest.fixture
def running(tmp_path):
    screen = FakeFilter(BEFORE)
    web = server.Server(App(GuardedFilter(screen, tmp_path / "p.json"), random.Random(3)), 0)
    thread = threading.Thread(target=web.serve_forever, daemon=True)
    thread.start()
    yield web, screen
    web.shutdown()
    web.server_close()


def send(web, method, path, body=None, **headers):
    link = http.client.HTTPConnection("127.0.0.1", web.port, timeout=10)
    given = {"X-Tuner-Token": web.token} if method == "POST" else {}
    given.update({name.replace("_", "-"): value for name, value in headers.items()})
    link.request(method, path, body, given)
    reply = link.getresponse()
    data = reply.read()
    link.close()
    return reply.status, data


def api(web, action, **body):
    status, data = send(web, "POST", f"/api/{action}", json.dumps(body))
    return status, json.loads(data)


def test_page_carries_the_token_and_files_are_served(running):
    web, _ = running
    status, page = send(web, "GET", f"/?key={web.token}")
    assert status == 200 and web.token.encode() in page and b"__TOKEN__" not in page
    assert send(web, "GET", "/app.js")[0] == 200
    assert send(web, "GET", "/history.js")[0] == 200
    assert send(web, "GET", "/style.css", Host=f"localhost:{web.port}")[0] == 200


@pytest.mark.parametrize("path", ["/", "/?key=", "/?key=wrong", "/?key=%C3%A9", "/?other=1"])
def test_the_page_needs_the_full_address(running, path):
    web, _ = running
    status, data = send(web, "GET", path)
    assert status == 403 and b"full address" in data and web.token.encode() not in data


@pytest.mark.parametrize(
    "path",
    [f"/api/{name}" for name in server.ACTIONS],
)
@pytest.mark.parametrize("token", ["", "wrong", "\u00e9"])
def test_missing_or_wrong_token_is_403(running, path, token):
    web, screen = running
    assert send(web, "POST", path, "{}", X_Tuner_Token=token)[0] == 403
    assert screen.history == []


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1", "localhost:1"])
def test_foreign_host_is_403(running, method, host):
    web, screen = running
    path = "/" if method == "GET" else "/api/start"
    status, data = send(web, method, path, Host=host)
    assert status == 403 and web.token.encode() not in data
    assert screen.history == []


def test_oversize_body_is_413(running):
    assert send(running[0], "POST", "/api/start", "x" * 4097)[0] == 413


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/../server.py"),
        ("GET", "/index.html"),
        ("POST", "/api/shutdown"),
        ("POST", "/"),
    ],
)
def test_path_outside_the_list_is_404(running, method, path):
    assert send(running[0], method, path)[0] == 404


def test_an_address_that_cannot_be_read_is_404(running):
    web, _ = running
    assert send(web, "GET", "http://[/", Host=f"localhost:{web.port}")[0] == 404


@pytest.mark.parametrize("body", ["{", "[1]"])
def test_unreadable_body_is_400(running, body):
    assert send(running[0], "POST", "/api/start", body)[0] == 400


def test_negative_length_is_400(running):
    assert send(running[0], "POST", "/api/start", None, Content_Length="-1")[0] == 400


def test_bad_answer_is_400_and_early_requests_are_409(running):
    web, _ = running
    assert api(web, "answer", id=3, side="up")[0] == 400
    assert api(web, "answer", id="a", side="north")[0] == 400
    status, data = api(web, "next")
    assert status == 409 and "Press Start" in data["error"]


@pytest.mark.parametrize(
    ("error", "words"), [(FilterError("No."), "restored"), (RuntimeError("x"), "Something went")]
)
def test_failures_become_plain_sentences(running, monkeypatch, error, words):
    web, _ = running

    def broken(**_options):
        raise error

    monkeypatch.setattr(web.app, "start", broken)
    status, data = api(web, "start")
    assert status == 500 and words in data["error"] and "Traceback" not in data["error"]


def test_full_session_over_http_reaches_a_result(running, monkeypatch):
    web, screen = running
    # The page only sees patches, so the simulated person reads the answer off the session.
    monkeypatch.setattr(
        "colorblind_tuner.app.Session",
        lambda guard, rng, **options: Session(guard, rng, lambda *_: (), lambda *_: (), **options),
    )
    step = api(web, "start")[1]
    while step["kind"] != "result":
        hidden = web.app._session.next()
        side = step["kind"] == "name" and hidden.name or None
        if step["kind"] == "trial":
            # No noise: right exactly when the difference is at or above the threshold.
            seen = hidden.axis and hidden.level >= helped_by_red(screen.read())[hidden.axis]
            side = hidden.side if seen else None
        status, step = api(web, "answer", id=step["id"], side=side)
        assert status == 200
    assert step["result"]["title"] == "A setting that measurably helped"
    assert screen.state == BEFORE
    assert load_previous(web.app.guard.path) is None
    status = api(web, "status")[1]
    assert status == {
        "can_restore": False,
        "unfinished": None,
        "runs": 1,
        "result": True,
        "demo": False,
    }
    # What a reloaded page asks for to get the finished result back.
    assert api(web, "next")[1]["result"] == step["result"]
    assert api(web, "history")[1]["count"] == 1
    assert api(web, "apply", which="other")[0] == 400
    assert api(web, "apply")[1]["applied"] is True
    assert screen.state.type_code == 2
    assert api(web, "status")[1]["can_restore"] is True
    assert api(web, "restore")[1]["applied"] is False
    assert screen.state == BEFORE


def test_real_patches_cross_the_wire(running):
    web, _ = running
    step = api(web, "start")[1]
    step = api(web, "answer", id=step["id"], side=None)[1]
    assert step["kind"] == "trial" and len(step["patches"]) >= 150
    assert api(web, "cancel")[1]["result"]["title"] == "Test stopped"
    assert api(web, "status")[1]["result"] is False
    assert set(color.SIDES) == {"up", "right", "down", "left"}


@pytest.mark.parametrize("number", server.STOP_SIGNALS)
def test_a_stop_signal_mid_run_restores(tmp_path, number):
    screen = FakeFilter(BEFORE)
    web = server.Server(App(GuardedFilter(screen, tmp_path / "p.json")), 0)
    changed = []

    def start_then_stop():
        api(web, "start")
        changed.append(screen.state != BEFORE)
        signal.raise_signal(number)  # os.kill would end the whole test run on Windows

    before = signal.getsignal(number)
    threading.Timer(0.1, start_then_stop).start()
    server.serve(web)
    assert changed == [True]
    assert screen.state == BEFORE
    assert signal.getsignal(number) == before


def test_the_timer_checks_the_heartbeat_and_survives_errors(caplog):
    stopped, calls = threading.Event(), []

    class Flaky:
        def check_heartbeat(self):
            calls.append(time.monotonic())
            if len(calls) == 1:
                raise FilterError("No.")
            stopped.set()

    server._watch(Flaky(), stopped, 0.01)
    assert len(calls) == 2 and "Could not restore" in caplog.text


def test_demo_uses_a_fake_filter_and_a_scratch_file(monkeypatch):
    served = []
    monkeypatch.setattr(cli, "serve", served.append)
    assert cli.main(["--demo", "--port", "0"]) == 0
    guard = served[0].app.guard
    served[0].server_close()
    assert type(guard.inner) is FakeFilter
    assert "Application Support" not in str(guard.path)


def test_missing_functions_fall_back_to_manual_mode(caplog):
    guard = cli.open_filter(demo=False)
    assert isinstance(guard.inner, ManualFilter)
    assert "Application Support" not in str(guard.path)
    assert "Manual mode" in caplog.text


def test_the_real_filter_saves_to_the_real_place(monkeypatch):
    monkeypatch.setattr(cli, "MacFilter", FakeFilter)
    assert cli.open_filter(demo=False).path.parts[-2:] == ("Colorblind Tuner", "previous.json")


def test_a_busy_port_is_reported_and_nothing_is_restored(running, caplog):
    web, _ = running
    assert cli.main(["--demo", "--port", str(web.port)]) == 1
    assert "already running" in caplog.text


def test_check_filter_cannot_be_combined_with_demo():
    with pytest.raises(SystemExit):
        cli.main(["--demo", "--check-filter"])


def test_next_reads_the_step_id(running):
    web, _ = running
    step = api(web, "start")[1]
    assert api(web, "next", id=step["id"])[0] == 200
    assert api(web, "next", id=7)[0] == 400


def _run_manual(monkeypatch, screen):
    served = []
    monkeypatch.setattr(cli, "serve", served.append)
    monkeypatch.setattr(cli, "MacFilter", lambda: screen)
    assert cli.main(["--manual", "--port", "0"]) == 0
    served[0].server_close()
    return served[0].app.guard


def test_manual_flag_never_writes_when_nothing_is_left_over(monkeypatch):
    screen = FakeFilter(BEFORE)
    guard = _run_manual(monkeypatch, screen)
    assert screen.history == []
    assert type(guard.inner) is ManualFilter
    assert "Application Support" not in str(guard.path)


def test_manual_flag_first_undoes_a_killed_run(monkeypatch):
    screen = FakeFilter(FilterState(True, 2, 1.0, 1.0, 1.0))
    save_previous(BEFORE)
    _run_manual(monkeypatch, screen)
    assert screen.state == BEFORE and load_previous() is None


def test_manual_flag_says_when_an_applied_setting_can_be_undone(monkeypatch, caplog):
    screen = FakeFilter(BEFORE)
    applied = FilterState(True, 2, 1.0, 1.0, 1.0)
    GuardedFilter(screen).apply(applied)
    _run_manual(monkeypatch, screen)
    assert screen.state == applied
    assert "without --manual" in caplog.text


def test_manual_flag_still_runs_when_undoing_fails(monkeypatch, caplog):
    screen = FakeFilter(BEFORE)
    save_previous(BEFORE)
    screen.fail_writes = 1
    _run_manual(monkeypatch, screen)
    assert load_previous() == BEFORE
    assert "System Settings" in caplog.text


@pytest.mark.parametrize("flags", [["--port", "0"], ["--manual"], ["--check-filter"]])
def test_a_second_copy_touches_nothing(monkeypatch, caplog, flags):
    screen = FakeFilter(BEFORE)
    monkeypatch.setattr(cli, "MacFilter", lambda: screen)
    monkeypatch.setattr(cli, "serve", lambda *_: pytest.fail("the server ran"))
    save_previous(FilterState(False, 4, 0.5, 0.5, 0.5))
    with single_copy():
        assert cli.main(flags) == 1
    assert "already running" in caplog.text
    assert screen.history == []
    assert load_previous() is not None


def test_the_real_filter_run_holds_the_lock(monkeypatch):
    held = []

    def serve(web):
        with pytest.raises(AlreadyRunning), single_copy():
            pass
        held.append(True)
        web.server_close()

    monkeypatch.setattr(cli, "MacFilter", FakeFilter)
    monkeypatch.setattr(cli, "serve", serve)
    assert cli.main(["--port", "0"]) == 0
    assert held == [True]
    with single_copy():
        pass


@pytest.mark.parametrize("flags", [["--demo", "--manual"], ["--manual", "--check-filter"]])
def test_only_one_mode_at_a_time(flags):
    with pytest.raises(SystemExit):
        cli.main(flags)


def test_an_unreadable_original_is_explained_without_claiming_a_restore(running, monkeypatch):
    web, _ = running

    def refuse(_which):
        raise OriginalUnreadable("Nothing was changed.")

    monkeypatch.setattr(web.app, "apply", refuse)
    status, body = api(web, "apply")
    assert status == 409
    assert "restored" not in str(body) and "Nothing was changed." in str(body)
