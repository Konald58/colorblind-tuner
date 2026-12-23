import ctypes

import pytest

from colorblind_tuner import __main__, filters, run, server, session, summary, wording


@pytest.fixture(autouse=True)
def never_touch_the_real_mac(monkeypatch, tmp_path):
    """No test may load the real filter library or write the real settings file."""
    for name in ("HOME", "USERPROFILE", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    real = ctypes.CDLL

    def guarded(name, *args, **kwargs):
        if name == filters.FRAMEWORK:
            raise OSError("real filter library is blocked in tests")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(ctypes, "CDLL", guarded)


def _pretend(monkeypatch, name):
    for module in (run, server, session, summary, wording):
        monkeypatch.setattr(module, "system", lambda: getattr(wording, name))
    monkeypatch.setattr(__main__, "ON_MAC", name == "MAC")
    monkeypatch.setattr(__main__, "ON_WINDOWS", name == "WINDOWS")


@pytest.fixture(autouse=True)
def mac(request, monkeypatch):
    """Most tests describe the Mac, on any system. `native` ones see the real computer."""
    if "native" not in request.keywords:
        _pretend(monkeypatch, "MAC")


@pytest.fixture
def windows(mac, monkeypatch):
    _pretend(monkeypatch, "WINDOWS")
