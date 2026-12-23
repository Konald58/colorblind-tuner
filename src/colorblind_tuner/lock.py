"""One copy at a time may drive the real filter."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from colorblind_tuner.store import default_path

if sys.platform == "win32":
    import msvcrt

    def _lock(handle: IO[str]) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(handle: IO[str]) -> None:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


class AlreadyRunning(Exception):
    """Another copy holds the lock."""


@contextmanager
def single_copy(path: Path | None = None) -> Iterator[None]:
    """Held until the block ends. The system drops it if the process dies."""
    target = path or default_path().with_name("running.lock")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a") as handle:
        try:
            _lock(handle)
        except (BlockingIOError, PermissionError) as error:
            raise AlreadyRunning from error
        yield
