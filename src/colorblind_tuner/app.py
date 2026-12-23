"""The one run in progress, and the promise that the screen gets put back."""

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from colorblind_tuner.filters import FilterError
from colorblind_tuner.history import describe_history
from colorblind_tuner.pace import Pace
from colorblind_tuner.records import Progress, Records, past_run
from colorblind_tuner.report import describe_step
from colorblind_tuner.session import NOT_PUT_BACK, CannotContinue, Session
from colorblind_tuner.steps import Answer, Step
from colorblind_tuner.store import GuardedFilter
from colorblind_tuner.wording import put_back

log = logging.getLogger(__name__)

# Browsers may slow a hidden page to one request a minute.
HEARTBEAT_TIMEOUT = 150.0
STOPPED_ANSWERING = "The page stopped answering, so the test was stopped."


APPLIED = "The setting is on. Restore puts the old one back."
DEMO_APPLIED = "The real test would turn this setting on now. The demo changed nothing."
RUN_NOT_SAVED = "This run could not be added to your saved runs."


class Refused(Exception):
    """A request that makes no sense right now. The message is shown to the person."""


class App:
    def __init__(
        self,
        guard: GuardedFilter,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
        records: Records | None = None,
        demo: bool = False,
    ) -> None:
        self.guard = guard
        self._demo = demo
        # Patch positions and step ids only; the request token uses `secrets`.
        self._rng = rng or random.Random()  # nosec B311
        self._clock = clock
        self._lock = threading.RLock()
        self._session: Session | None = None
        self._records = records or Records(guard.path.parent)
        self._pace = Pace()
        self._seed = 0
        self._started = ""
        self._fixed = False
        self._shown_at = clock()
        # Whether the answers so far, or the finished run, are on disk.
        self._saved = False
        self._last_beat = clock()
        self._closed = False

    @property
    def _running(self) -> bool:
        return self._session is not None and not self._session.finished

    def recover(self) -> None:
        """Undo whatever a crashed or killed run left behind."""
        with self._lock:
            try:
                if self.guard.restore():
                    log.info("Restored the color filter left over from an earlier run.")
            except Exception:
                log.exception("Could not restore the earlier color filter setting")

    def start(self, fixed: bool = False) -> dict:
        """`fixed`: this computer has no Intensity slider, so filters have one strength."""
        with self._lock:
            self._check_open()
            if self._running:
                self._session.cancel()
            self.guard.restore()
            self._seed = self._rng.getrandbits(64)
            self._started = _now()
            self._fixed = fixed
            rng = random.Random(self._seed)  # nosec B311
            self._open(Session(self.guard, rng, fixed=fixed))
            return self._step()

    def resume(self) -> dict:
        """Carry on with the unfinished test, from the question it stopped at."""
        with self._lock:
            self._check_open()
            saved = self._records.progress()
            if saved is None:
                raise Refused("There is no unfinished test to continue.")
            if self._running:  # its page was closed or reloaded; the answers are on disk
                self._session.cancel()
            self.guard.restore()
            rng = random.Random(saved.seed)  # nosec B311
            try:
                session = Session.resume(
                    self.guard, rng, saved.answers, saved.step_id, fixed=saved.fixed
                )
            except CannotContinue:
                self._records.set_progress_aside()
                raise Refused(
                    "The unfinished test does not fit this version. Start a new one."
                ) from None
            self._seed, self._started, self._fixed = saved.seed, saved.started, saved.fixed
            self._open(session)
            self._saved = True
            return self._step()

    def _open(self, session: Session) -> None:
        self._session = session
        self._pace = Pace()
        self._saved = False
        self._shown_at = self._clock()
        self._beat()

    def next(self, step_id: str | None = None) -> dict:
        """The waiting step. Only a page that is showing it counts as still there."""
        with self._lock:
            self._need_session()
            if step_id == self._session.next().id:
                self._beat()
            return self._step()

    def answer(self, step_id: str, side: Answer | None) -> dict:
        with self._lock:
            self._need_session()
            was = self._session.next()
            if self._session.answer(step_id, side):
                if was.kind in ("trial", "name"):
                    self._pace.add(self._clock() - self._shown_at)
                self._shown_at = self._clock()
                self._beat()
                self._save()
            return self._step()

    def _save(self) -> None:
        """Keep the answers as they come, and the run once it is finished."""
        session = self._session
        try:
            if not session.finished:
                progress = Progress(
                    self._seed, session.answers, session.place, self._started, self._fixed
                )
                self._records.save_progress(progress)
                self._saved = True
                return
            result = session.next().result
            if result.verdict == "cancelled":
                return
            self._saved = False
            run = past_run(result, datetime.now().astimezone(), self._started)
            self._records.add_run(run)
            self._saved = True
        except (OSError, ValueError) as error:
            self._saved = False
            log.error("Could not save the test: %s", error)
            return
        try:
            self._records.clear_progress()
        except OSError as error:
            log.error("Could not clear the finished test: %s", error)

    def cancel(self) -> dict:
        with self._lock:
            self._need_session()
            self._session.cancel()
            return self._step()

    def apply(self, which: str = "tell") -> dict:
        """Turn on one of the two results: best for telling apart, or truest colors."""
        with self._lock:
            self._check_open()
            result = None if not self._session or self._running else self._session.next().result
            state = result and (result.natural_state if which == "natural" else result.state)
            if state is None or self.guard.manual:
                raise Refused("There is no setting to apply.")
            self.guard.apply(state)
            message = DEMO_APPLIED if self._demo else APPLIED
            return {"applied": True, "message": message}

    def status(self) -> dict:
        with self._lock:
            saved = self._records.progress()
            return {
                "can_restore": self.guard.has_original(),
                "unfinished": saved and {"started": saved.started, "answers": len(saved.answers)},
                "runs": len(self._records.runs()),
                "result": self._has_result(),
                "demo": self._demo,
            }

    def _has_result(self) -> bool:
        """A result is kept until the next test, so a reload does not lose its steps."""
        if self._session is None or self._running:
            return False
        return self._session.next().result.verdict != "cancelled"

    def history(self) -> dict:
        with self._lock:
            return describe_history(self._records.runs())

    def restore(self) -> dict:
        """Go back to the setting from before the first apply, stopping any run."""
        with self._lock:
            self._check_open()
            if not self.guard.has_original():
                raise Refused("There is nothing to restore.")
            if self._running:
                self._session.cancel("The test was stopped to restore your earlier setting.")
                self.guard.restore()
            self.guard.restore_original()
            return {"applied": False, "message": "Your earlier setting is back."}

    def check_heartbeat(self) -> None:
        """Called on a timer: a closed tab must not leave the screen changed."""
        with self._lock:
            if self._running and self._clock() - self._last_beat > HEARTBEAT_TIMEOUT:
                log.info("The page stopped answering. Restoring the color filter.")
                self._session.cancel(STOPPED_ANSWERING)
                self.guard.restore()
                self._remind()

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            self._remind()
            try:
                if self._running:
                    self._session.cancel()
                self.guard.restore()
            except Exception:
                log.exception(
                    "Could not restore the color filter. Start Colorblind Tuner again to retry."
                )

    def _remind(self) -> None:
        """The page may be gone, and only the person can put a setting they moved back."""
        if self.guard.manual and self._session is not None:
            log.warning(
                "%s, unless you want to keep a recommended one. Your note has the old setting.",
                put_back(),
            )

    def _check_open(self) -> None:
        if self._closed:
            raise Refused("Colorblind Tuner is stopping.")

    def _need_session(self) -> None:
        self._check_open()
        if self._session is None:
            raise Refused("No test is running. Press Start.")

    def _beat(self) -> None:
        self._last_beat = self._clock()

    def _step(self) -> dict:
        step = self._session.next()
        if step.kind == "result":
            if step.result.verdict != "cancelled" and not self._saved:
                step = _with_reason(step, RUN_NOT_SAVED)
            try:
                self.guard.restore()
            except FilterError as error:
                # The saved file stays, so the next start tries again.
                log.error("%s", error)
                step = _with_reason(step, NOT_PUT_BACK)
        pace = self._pace.describe(len(self._session.answers), *self._session.remaining())
        return describe_step(step, self.guard.manual, pace, self._saved)


def _with_reason(step: Step, reason: str) -> Step:
    known = step.result.reason
    if reason in known:
        return step
    return replace(step, result=replace(step.result, reason=f"{known} {reason}".strip()))


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
