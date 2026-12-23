"""Command line entry point: colorblind-tuner."""

import argparse
import logging
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from colorblind_tuner.app import App
from colorblind_tuner.filters import (
    FakeFilter,
    Filter,
    FilterError,
    FilterUnavailable,
    MacFilter,
    ManualFilter,
    recommended_state,
)
from colorblind_tuner.lock import AlreadyRunning, single_copy
from colorblind_tuner.records import Records
from colorblind_tuner.server import Server, serve
from colorblind_tuner.store import GuardedFilter, copy_old_data, default_path, old_folder

log = logging.getLogger("colorblind_tuner")
CHECK_SECONDS = 3
ON_MAC = sys.platform == "darwin"
ON_WINDOWS = sys.platform == "win32"
DEFAULT_PORT = 8765
ABOUT = "Find the screen color filter that helps your eyes. An estimate, not a diagnosis."


def check_filter(
    inner: Filter,
    path: Path | None = None,
    ask: Callable[[str], str] = input,
    pause: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = print,
) -> None:
    """Turn the red filter on briefly so a person can confirm the screen changes."""
    guard = GuardedFilter(inner, path)
    guard.restore()
    say(f"Current setting: {guard.read()}")
    ask(f"Press Enter to turn the red filter on for {CHECK_SECONDS} seconds. ")
    try:
        guard.write(recommended_state("protan", 1.0))
        say(f"While on: {guard.read()}")
        pause(CHECK_SECONDS)
    finally:
        guard.restore()
    say(f"Restored: {guard.read()}")
    say("Did the whole screen change and then change back?")


def _scratch_path() -> Path:
    """Where stand-in filters save. Never the real file: it gets restored onto the screen."""
    return Path(tempfile.mkdtemp(prefix="colorblind-tuner-")) / "previous.json"


def _recover_before_manual() -> None:
    """Undo a killed automatic run, so its filter is not mistaken for the person's own."""
    try:
        guard = GuardedFilter(MacFilter())
        if guard.restore():
            log.info("Restored the color filter left over from an earlier run.")
        if guard.has_original():
            log.warning(
                "A setting applied earlier is still saved. To undo it, stop this, "
                "start Colorblind Tuner without --manual and press Restore."
            )
    except FilterError as error:
        log.warning("%s Check Color Filters in System Settings before you start.", error)


def open_filter(demo: bool, manual: bool = False) -> GuardedFilter:
    if manual:
        log.info("Manual mode: the test does not change the filter. You move the settings.")
        return GuardedFilter(ManualFilter(), _scratch_path())
    if demo:
        return GuardedFilter(FakeFilter(), _scratch_path())
    if ON_WINDOWS:
        log.info("On Windows you change the color filter yourself. The page says when and how.")
        return GuardedFilter(ManualFilter(), _scratch_path())
    try:
        return GuardedFilter(MacFilter())
    except FilterUnavailable as error:
        log.warning("%s Manual mode: you move the settings when asked.", error)
        return GuardedFilter(ManualFilter(), _scratch_path())


def _run_server(port: int, demo: bool, manual: bool) -> int:
    try:
        # Manual mode keeps filter files in a scratch folder, but its runs count as real.
        records = None if demo else Records(default_path().parent)
        server = Server(App(open_filter(demo, manual), records=records, demo=demo), port)
    except (OSError, OverflowError) as error:
        log.error("Could not open port %s (%s). Is it already running?", port, error)
        return 1
    if demo:
        log.info("Demo: the screen filter is not touched.")
    serve(server)
    return 0


def _run_check() -> int:
    try:
        check_filter(MacFilter())
    except FilterError as error:
        log.error("%s", error)
        return 1
    return 0


def _not_possible(check_filter: bool) -> str:
    if not (ON_MAC or ON_WINDOWS):
        return "The real test needs a Mac or a Windows PC. Try it with --demo."
    if check_filter and ON_WINDOWS:
        return "--check-filter is for Macs. On Windows you change the filter yourself."
    return ""


def _copy_old_data() -> None:
    """The old name's lock is held too: copying under a running test would mix the two."""
    if default_path().parent.exists() or not old_folder().is_dir():
        return
    with single_copy(old_folder() / "hueshift.lock"):
        if copy_old_data():
            log.info(
                "Your saved runs from hueshift were copied over. The old folder is still there: "
                "delete both if you ever want them gone."
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="colorblind-tuner", description=ABOUT)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="never touch the screen filter")
    mode.add_argument("--manual", action="store_true", help="you move the filter settings yourself")
    mode.add_argument("--check-filter", action="store_true", help="test the real screen filter")
    options = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if options.demo:
        return _run_server(options.port, True, False)
    if problem := _not_possible(options.check_filter):
        log.error(problem)
        return 1
    try:
        try:
            _copy_old_data()
        except OSError as error:
            log.error("Your saved runs from hueshift could not be copied (%s).", error)
            return 1
        # Taken before recovery, which would otherwise undo another copy's filter.
        with single_copy():
            if options.check_filter:
                return _run_check()
            if options.manual and ON_MAC:
                _recover_before_manual()
            return _run_server(options.port, False, options.manual)
    except AlreadyRunning:
        log.error("Colorblind Tuner is already running. Close the other copy first.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
