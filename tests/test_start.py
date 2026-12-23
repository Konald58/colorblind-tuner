"""Starts the program the way a person does and talks to its page."""

import json
import os
import re
import subprocess
import sys
import urllib.request

import pytest

pytestmark = pytest.mark.native


@pytest.fixture
def running(tmp_path):
    """Starts a copy whose saved files go to a temporary folder. Gives its address."""
    started = []

    def start(*flags):
        homes = {"LOCALAPPDATA": str(tmp_path), "HOME": str(tmp_path)}
        program = subprocess.Popen(
            [sys.executable, "-m", "colorblind_tuner", "--port", "0", *flags],
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, **homes},
        )
        started.append(program)
        for line in program.stderr:
            if found := re.search(r"http://\S+", line):
                return found[0]
        pytest.fail("the program stopped before it gave an address")

    yield start
    for program in started:
        program.kill()
        program.communicate()


def page(address):
    with urllib.request.urlopen(address, timeout=10) as reply:
        return reply.read().decode()


def call(address, action, **data):
    token = re.search(r'token" content="([^"]+)"', page(address))[1]
    request = urllib.request.Request(
        f"{address.split('?')[0]}api/{action}",
        json.dumps(data).encode(),
        {"X-Tuner-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)


@pytest.mark.skipif(sys.platform not in ("darwin", "win32"), reason="needs a Mac or Windows")
def test_the_demo_starts_and_hands_out_the_first_step(running):
    assert call(running("--demo"), "start")["id"]


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_the_real_test_on_windows_gives_windows_steps(running, tmp_path):
    address = running()
    assert 'data-system="windows"' in page(address)
    step = call(address, "start", sliders=False)
    assert "Turn Color filters off." in step["instructions"]
    assert (tmp_path / "Colorblind Tuner").is_dir()
    second = subprocess.run(
        [sys.executable, "-m", "colorblind_tuner", "--port", "0"],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "LOCALAPPDATA": str(tmp_path)},
    )
    assert second.returncode == 1 and "already running" in second.stderr
