"""Hands out one step at a time, takes answers, and can pick up a run that was left."""

import logging
import random
from collections.abc import Callable, Sequence
from dataclasses import replace

from colorblind_tuner import color
from colorblind_tuner.filters import Filter, FilterError, FilterState
from colorblind_tuner.run import ADAPT_SECONDS, Flow, Run
from colorblind_tuner.steps import Answer, Result, Step
from colorblind_tuner.wording import system

NOT_PUT_BACK = "Your earlier color filter setting could not be put back. Check System Settings."

log = logging.getLogger(__name__)


class CannotContinue(Exception):
    """The saved answers do not lead back to where the person stopped."""


class _Unchanged:
    """Stands in for the screen while saved answers are replayed."""

    def __init__(self, real: Filter) -> None:
        self.manual = real.manual

    def write(self, _state: FilterState) -> None:
        pass


class Session:
    def __init__(
        self,
        screen: Filter,
        rng: random.Random,
        trial_field: Callable = color.trial_patches,
        pair_field: Callable = color.pair_patches,
        fixed: bool = False,
    ) -> None:
        self._run = Run(screen, rng, trial_field, pair_field, fixed)
        self._flow: Flow | None = None
        self._current: Step | None = None
        # Shown first after a break in the run, so the eyes adjust again.
        self._warm_up: Step | None = None
        self.answers: tuple[Answer | None, ...] = ()

    @classmethod
    def resume(
        cls,
        screen: Filter,
        rng: random.Random,
        answers: Sequence[Answer | None],
        step_id: str,
        **options: Callable | bool,
    ) -> "Session":
        """Rebuild a run from the same random numbers and the answers given so far."""
        session = cls(screen, rng, **options)
        session._run.screen = _Unchanged(screen)
        for number, side in enumerate(answers, start=1):
            session._run.replaying = number < len(answers)
            if not session.answer(session.next().id, side):
                raise CannotContinue
        step = session.next()
        if step.id != step_id or step.kind == "result":
            raise CannotContinue
        session._run.screen = screen
        session._set_up_again(step)
        return session

    def _set_up_again(self, step: Step) -> None:
        """Breaks need it too: some lead straight into questions, with no filter change."""
        try:
            self._run.screen.write(self._run.state())
        except FilterError as error:
            log.error("%s", error)
            self._stop(str(error))
            return
        steps = self._run.instructions()
        warm_up = Step(
            "switch_filter",
            f"again-{step.id}",
            wait_seconds=ADAPT_SECONDS,
            instructions=(system().note_step, *steps) if steps else (),
        )
        if step.kind == "switch_filter":
            self._current = replace(step, instructions=warm_up.instructions)
        else:
            self._warm_up = warm_up

    @property
    def finished(self) -> bool:
        return self._current is not None and self._current.kind == "result"

    @property
    def place(self) -> str:
        """The id of the step the answers so far lead to."""
        return self._current.id if self._current else ""

    def remaining(self) -> tuple[float, int]:
        return (0, 0) if self.finished else self._run.remaining()

    def next(self) -> Step:
        """The step waiting for an answer. Asking again changes nothing."""
        if self._current is None:
            self._flow = self._run.flow()
            self._advance(None)
        return self._warm_up or self._current

    def answer(self, trial_id: str, side: Answer | None) -> bool:
        """Score the current step. A stale or repeated id is ignored."""
        if self._current is None or self.finished or trial_id != self.next().id:
            return False
        if self._warm_up is not None:
            self._warm_up = None
            return True
        self._advance(side)
        self.answers = (*self.answers, side)
        return True

    def cancel(self, reason: str = "") -> None:
        if self.finished:
            return
        if self._flow is not None:
            self._flow.close()
        self._stop(reason)

    def _stop(self, reason: str) -> None:
        """End as cancelled. The result exists even if the screen cannot be put back."""
        self._warm_up = None
        try:
            self._run.screen.write(self._run.previous)
        except FilterError as error:
            log.error("%s", error)
            reason = " ".join(part for part in (reason, str(error), NOT_PUT_BACK) if part)
        self._current = self._run.step("result", result=Result("cancelled", reason=reason))

    def _advance(self, value: Answer | None) -> None:
        try:
            if self._current is None:
                self._current = next(self._flow)
            else:
                self._current = self._flow.send(value)
        except FilterError as error:
            log.error("%s", error)
            self._stop(str(error))
        except Exception:
            self._stop("Something went wrong, so the test was stopped.")
            raise
