"""Random agent: the baseline for all others."""

from random import Random

from aigameforge.agents.base import Agent, Decision, EpisodeContext
from aigameforge.games.base import Action, Observation


class RandomAgent(Agent):
    """Choose a random legal move.

    An agent that is no better than this one has not learned the game.
    """

    def start_episode(self, context: EpisodeContext) -> None:
        """Set up randomness from the game's seed.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """
        self._rng = Random(context.seed)

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Draw a move.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            One of the legal moves, each equally likely.
        """
        return Decision(self._rng.choice(legal), "Random move.")
