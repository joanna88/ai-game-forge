"""Interface of learning mechanisms."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from random import Random

from pydantic import BaseModel, ConfigDict, Field

from aigameforge.core.errors import AppError
from aigameforge.games.base import Action, GameSpec, Observation


class BaseStrategy(BaseModel):
    """Common part of strategy snapshots, which can be stored as JSON and loaded again.

    A strategy belongs to one game and one version of its rules, because in another game its
    contents would make no sense.

    Attributes:
        game_id: Identifier of the game.
        rules_version: Version of the rules under which it was learned.
        episodes: Number of training games it has learned from.
    """

    model_config = ConfigDict(extra="forbid")

    game_id: str
    rules_version: str
    episodes: int = Field(default=0, ge=0)

    def require_for(self, game: GameSpec) -> None:
        """Check that the strategy fits the game.

        Args:
            game: Description of the game.

        Raises:
            AppError: When the strategy is for another game or another rules version.
        """
        if (self.game_id, self.rules_version) != (game.id, game.rules_version):
            raise AppError(
                "strategy_mismatch", "The strategy is for another game or rules version.", 409
            )


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A move proposed by the strategy with a short justification.

    Attributes:
        action: The move.
        reason: Why the move was proposed.
    """

    action: Action
    reason: str


@dataclass(slots=True)
class Transition:
    """One decision and the reward received until the next decision or the end of the game.

    Attributes:
        state_key: Simplified description of the situation for learning agents.
        action: The move.
        reward: Reward received until the next decision or the end of the game.
    """

    state_key: str
    action: Action
    reward: float = 0.0


@dataclass(frozen=True, slots=True)
class StrategyChange:
    """Summary of changes after one game.

    Attributes:
        episodes: Number of games the strategy has learned from so far.
        new_entries: Number of newly met situation-move pairs.
        updated_entries: Number of revised ratings of known pairs.
    """

    episodes: int
    new_entries: int
    updated_entries: int


class Learner(ABC):
    """A strategy that can change through experience."""

    @abstractmethod
    def propose(
        self, observation: Observation, legal: tuple[Action, ...], rng: Random, *, explore: bool
    ) -> Suggestion:
        """Propose a move; with `explore`, sometimes try one other than the best known.

        Args:
            observation: What the player sees.
            legal: Moves to choose from.
            rng: Source of randomness.
            explore: Whether to look for better moves instead of playing the best known.

        Returns:
            The move with a short reason.
        """

    @abstractmethod
    def learn(self, episode: list[Transition]) -> StrategyChange:
        """Update the strategy from a finished game.

        Args:
            episode: Decisions of one player in the order they were made, with their rewards.

        Returns:
            The number of new and revised entries.
        """
