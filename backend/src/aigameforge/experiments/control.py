"""Steering a running experiment from another thread."""

from threading import Condition

from aigameforge.core.cancel import CancelToken


class RunControl:
    """Pause, stop and speed of one run.

    The API changes it from its own thread. The thread that plays checks it after every move.

    Attributes:
        cancel: Signal that also interrupts waiting for a model.
        interrupted: Whether the program is closing, as opposed to a stop by the user.
    """

    def __init__(self) -> None:
        """Start unpaused and without waiting."""
        self.cancel = CancelToken()
        self.interrupted = False
        self._changed = Condition()
        self._paused = False
        self._watch_next = False
        self._delay = 0.0

    def stop(self, *, interrupted: bool = False) -> None:
        """Stop the run, also while it is paused.

        Args:
            interrupted: Whether the program is closing, as opposed to a stop by the user.
        """
        with self._changed:
            self.interrupted = self.interrupted or interrupted
            self.cancel.cancel()
            self._changed.notify_all()

    def pause(self) -> None:
        """Stop after the current move until `resume`."""
        with self._changed:
            self._paused = True

    def resume(self) -> None:
        """Continue after a pause."""
        with self._changed:
            self._paused = False
            self._changed.notify_all()

    def set_delay(self, delay_ms: int) -> None:
        """Change the pause between moves of a watched game, also the current one.

        Args:
            delay_ms: New pause after each move, in milliseconds.
        """
        with self._changed:
            self._delay = delay_ms / 1000
            self._changed.notify_all()

    def watch_next(self) -> None:
        """Ask for the next game to be live."""
        with self._changed:
            self._watch_next = True

    def take_watch_request(self) -> bool:
        """Return whether the next game should be live, and forget the request.

        Returns:
            `True` only once after every request.
        """
        with self._changed:
            wanted, self._watch_next = self._watch_next, False
            return wanted

    def between_moves(self, *, slow: bool) -> None:
        """Wait after a move when the game is watched or paused.

        Args:
            slow: Whether the game is watched, so the pause between moves applies.

        Raises:
            RunCancelledError: When the run was stopped.
        """
        with self._changed:
            if slow and self._delay:
                delay = self._delay
                self._changed.wait_for(
                    lambda: self.cancel.is_cancelled or self._delay != delay, delay
                )
            self._changed.wait_for(lambda: self.cancel.is_cancelled or not self._paused)
        self.cancel.raise_if_cancelled()
