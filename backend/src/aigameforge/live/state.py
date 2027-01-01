"""The latest picture of a running game, for viewers who join late or lost events."""

from collections.abc import Mapping
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True, slots=True)
class LiveGame:
    """A game that is being watched.

    Attributes:
        state: The board.
        last: The latest event without the board: the start, a move or the result.
    """

    state: Mapping[str, object]
    last: Mapping[str, object]


class LiveState:
    """Remember the latest board from the stream of events.

    Events carry only changes, so a viewer who joins later needs the current board first.
    """

    def __init__(self) -> None:
        """Start without a game."""
        self._lock = Lock()
        self._game: LiveGame | None = None

    def update(self, data: Mapping[str, object]) -> None:
        """Take over an event about a game. The result keeps the last board.

        Args:
            data: Contents of the event.
        """
        state = data.get("state")
        rest = {k: v for k, v in data.items() if k not in ("state", "experiment_id")}
        with self._lock:
            if isinstance(state, Mapping):
                self._game = LiveGame(state, rest)
            elif self._game:
                self._game = LiveGame(self._game.state, rest)

    def clear(self) -> None:
        """Forget the game."""
        with self._lock:
            self._game = None

    def current(self) -> LiveGame | None:
        """Return the latest board, or `None` when nothing has been watched.

        Returns:
            The board with the latest event.
        """
        with self._lock:
            return self._game
