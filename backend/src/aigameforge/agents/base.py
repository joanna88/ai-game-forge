"""Common agent interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from aigameforge.core.cancel import CancelToken
from aigameforge.games.base import Action, GameResult, GameSpec, Observation


@dataclass(frozen=True, slots=True)
class EpisodeContext:
    """Information given to an agent when a game starts.

    Attributes:
        game: Description of the game.
        player: Player number taken by the agent.
        seed: Source of randomness for this agent only.
        training: Whether the agent may learn. `False` during evaluation.
        cancel: Signal that the game should stop.
    """

    game: GameSpec
    player: int
    seed: int
    training: bool = False
    cancel: CancelToken = field(default_factory=CancelToken)


@dataclass(frozen=True, slots=True)
class Decision:
    """The chosen move and what can be said about it.

    Attributes:
        action: The chosen move.
        reason: Justification given by the agent, not a record of its reasoning.
        errors: Codes of consecutive failed attempts to get a move.
        fallback: Whether the move was drawn at random because no valid one was given.
        prompt_tokens: Tokens in the questions, or `None` when unknown.
        completion_tokens: Tokens in the answers, or `None` when unknown.
        response_excerpt: Shortened and cleaned model response.
    """

    action: Action
    reason: str = ""
    errors: tuple[str, ...] = ()
    fallback: bool = False
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    response_excerpt: str = ""


class ForfeitError(Exception):
    """The agent gives up because it could not provide a valid move.

    Attributes:
        errors: Codes of consecutive failed attempts.
    """

    def __init__(self, errors: tuple[str, ...]) -> None:
        """Store the codes of the failed attempts.

        Args:
            errors: Codes of consecutive failed attempts.
        """
        super().__init__("The agent forfeited the game")
        self.errors = errors


class Agent(ABC):
    """A player. One instance can play many games in sequence.

    Methods are called in this order: `start_episode`, then `decide` on the agent's turns and
    `feedback` after every move, and `end_episode` at the end.
    """

    def start_episode(self, context: EpisodeContext) -> None:  # noqa: B027 - optional
        """Prepare the agent for a new game.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """

    @abstractmethod
    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Choose one of the legal moves.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The chosen move with its reason.
        """

    def feedback(self, reward: float) -> None:  # noqa: B027 - optional
        """Receive the agent's reward after every move in the game, including the opponent's.

        Args:
            reward: Reward received by this agent.
        """

    def end_episode(self, result: GameResult) -> None:  # noqa: B027 - optional
        """Receive the result of a finished game. Not called after cancellation.

        Args:
            result: Result of the game for all players.
        """
