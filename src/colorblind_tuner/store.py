"""Remember the filter as it was, on disk, before anything changes it."""

import json
import logging
import os
import shutil
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from colorblind_tuner.filters import Filter, FilterError, FilterState

log = logging.getLogger(__name__)


FOLDER = "Colorblind Tuner"
# What the program was called before its first public version.
OLD_FOLDER = "hueshift"


def _data_home() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return Path.home() / "Library" / "Application Support"


def default_path() -> Path:
    return _data_home() / FOLDER / "previous.json"


def old_folder() -> Path:
    return _data_home() / OLD_FOLDER


def copy_old_data() -> bool:
    """Bring over saved runs from under the old name, once. The old folder is left as it was."""
    source, target = old_folder(), default_path().parent
    if target.exists() or not source.is_dir():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    # Built next to its final place, so a copy that is cut short is never mistaken for a full one.
    building = Path(tempfile.mkdtemp(dir=target.parent, prefix=f"{FOLDER} "))
    try:
        for file in (*source.glob("*.json"), *source.glob("*.jsonl")):
            shutil.copy2(file, building / file.name)
        building.rename(target)
    except OSError:
        shutil.rmtree(building, ignore_errors=True)
        raise
    return True


def write_atomic(target: Path, text: str) -> None:
    """Replace the file in one step. Only this user can read it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save_previous(state: FilterState, path: Path | None = None) -> None:
    write_atomic(path or default_path(), json.dumps(asdict(state)))


def _parse(data: object) -> FilterState:
    state = FilterState(**data)
    numbers = (state.red, state.green, state.blue)
    if (
        type(state.enabled) is not bool
        or type(state.type_code) is not int
        or not all(type(n) in (int, float) and 0 <= n <= 1 for n in numbers)
    ):
        raise ValueError("saved filter values have the wrong shape")
    return state


def load_previous(path: Path | None = None) -> FilterState | None:
    target = path or default_path()
    try:
        return _parse(json.loads(target.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError) as error:
        log.warning("Ignoring unreadable saved filter settings at %s: %s", target, error)
        return None


def clear_previous(path: Path | None = None) -> None:
    (path or default_path()).unlink(missing_ok=True)


class OriginalUnreadable(FilterError):
    """Raised before any change, so there is nothing to put back."""


class GuardedFilter:
    """A filter whose original state is on disk for as long as it is changed."""

    def __init__(self, inner: Filter, path: Path | None = None) -> None:
        self.inner = inner
        self.path = path or default_path()
        # What to go back to after Apply. Crash recovery never reads it.
        self.original = self.path.with_name("original.json")

    @property
    def manual(self) -> bool:
        return self.inner.manual

    def read(self) -> FilterState:
        return self.inner.read()

    def write(self, state: FilterState) -> None:
        if load_previous(self.path) is None:
            save_previous(self.inner.read(), self.path)
        try:
            self.inner.write(state)
        except Exception:
            self._restore_after_failure()
            raise

    def _restore_after_failure(self) -> None:
        try:
            self.restore()
        except Exception:
            # The saved file stays, so the next start tries again.
            log.exception("Could not restore the color filter")

    def restore(self) -> bool:
        """Put the saved state back. The file is only removed once that worked."""
        previous = load_previous(self.path)
        if previous is None:
            return False
        self.inner.write(previous)
        clear_previous(self.path)
        return True

    def has_original(self) -> bool:
        return load_previous(self.original) is not None

    def apply(self, state: FilterState) -> None:
        """Change the filter to stay, remembering what was there before the first apply."""
        self._set_aside_unreadable_original()
        first = not self.has_original()
        if first:
            save_previous(load_previous(self.path) or self.inner.read(), self.original)
        try:
            self.write(state)
        except Exception:
            # Nothing changed for good, so there is nothing to undo later.
            if first and load_previous(self.path) is None:
                clear_previous(self.original)
            raise
        clear_previous(self.path)

    def _set_aside_unreadable_original(self) -> None:
        """Never replace a lost original silently with whatever is on screen now."""
        if not self.original.exists() or self.has_original():
            return
        os.replace(self.original, self.original.with_name("original-unreadable.json"))
        raise OriginalUnreadable(
            "Your saved earlier setting could not be read, so nothing was changed. "
            "Check Color Filters in System Settings, then press Apply again."
        )

    def restore_original(self) -> bool:
        """Undo every apply. The file is only removed once that worked."""
        original = load_previous(self.original)
        if original is None:
            return False
        self.write(original)
        clear_previous(self.path)
        clear_previous(self.original)
        return True
