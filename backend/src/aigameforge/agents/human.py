"""A person playing through the interface."""

from collections.abc import Callable
from threading import Condition

from aigameforge.agents.base import Agent, Decision, EpisodeContext
from aigameforge.core.errors import AppError
from aigameforge.games.base import Action, Observation

_POLL_SECONDS = 0.1


class HumanAgent(Agent):
    """Wait for a move sent from another thread.

    The game waits in `decide` in its own thread. The API calls `submit` when the person clicks
    a move.

    Attributes:
        on_turn: Called with the legal moves when a move is needed.
    """

    on_turn: Callable[[tuple[Action, ...]], None] | None = None

    def __init__(self) -> None:
        """Start with no question asked."""
        self._changed = Condition()
        self._legal: tuple[Action, ...] = ()
        self._action: Action | None = None

    def start_episode(self, context: EpisodeContext) -> None:
        """Remember how to notice that the game was stopped.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """
        self._cancel = context.cancel

    @property
    def legal(self) -> tuple[Action, ...]:
        """Moves the person can choose from now; empty when it is not their turn."""
        with self._changed:
            return self._legal if self._action is None else ()

    def submit(self, action: Action) -> None:
        """Make a move for the person.

        Args:
            action: Identifier of the move.

        Raises:
            AppError: When it is not their turn or the move is illegal.
        """
        with self._changed:
            if not self._legal or self._action is not None:
                raise AppError("not_your_turn", "It is not your turn.", 409)
            if action not in self._legal:
                raise AppError("illegal_action", "This move is not allowed now.", 422)
            self._action = action
            self._changed.notify()

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Wait for a move.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The move sent by the person.

        Raises:
            RunCancelledError: When the game was stopped.
        """
        with self._changed:
            self._legal, self._action = legal, None
        if self.on_turn:
            self.on_turn(legal)
        with self._changed:
            try:
                while self._action is None:
                    self._cancel.raise_if_cancelled()
                    self._changed.wait(_POLL_SECONDS)
                return Decision(self._action, "Move chosen by a person.")
            finally:
                self._legal, self._action = (), None
