"""Stopping long operations from another thread."""

from threading import Event

from aigameforge.core.errors import AppError


class RunCancelledError(AppError):
    """The operation was cancelled on request."""

    def __init__(self) -> None:
        """Create the error with a fixed message."""
        super().__init__("cancelled", "The operation was cancelled.", 409)


class CancelToken:
    """Cancellation signal that is safe to share between threads.

    Python cannot stop a running thread from outside. Long operations therefore check this
    signal between steps and end by themselves.
    """

    def __init__(self) -> None:
        """Create an inactive signal."""
        self._event = Event()

    def cancel(self) -> None:
        """Ask for cancellation."""
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        """Whether cancellation was requested."""
        return self._event.is_set()

    def wait(self, seconds: float) -> None:
        """Wait, but raise `RunCancelledError` as soon as cancellation is requested.

        Args:
            seconds: How long to wait.

        Raises:
            RunCancelledError: When cancellation was requested before the time passed.
        """
        if self._event.wait(seconds):
            raise RunCancelledError

    def raise_if_cancelled(self) -> None:
        """Raise `RunCancelledError` if cancellation was requested.

        Raises:
            RunCancelledError: When cancellation was requested.
        """
        if self._event.is_set():
            raise RunCancelledError
