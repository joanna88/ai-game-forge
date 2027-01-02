"""Weakening an opponent according to the difficulty level."""

from random import Random

from aigameforge.agents.base import Agent, Decision, EpisodeContext
from aigameforge.core.seeds import derive_seed
from aigameforge.games.base import Action, Difficulty, GameResult, Observation

MISTAKE_RATES: dict[Difficulty, float] = {"easy": 0.5, "medium": 0.2, "hard": 0.0}


class MistakeAgent(Agent):
    """Sometimes replace another agent's move with a random one.

    It makes the Fixed Rules opponent weaker on lower difficulty levels. The share of random
    moves is set in `MISTAKE_RATES`.
    """

    def __init__(self, agent: Agent, difficulty: Difficulty) -> None:
        """Take the agent to weaken and the difficulty level.

        Args:
            agent: The agent whose moves are sometimes replaced.
            difficulty: Difficulty level, which sets the share of random moves.
        """
        self._agent = agent
        self._rate = MISTAKE_RATES[difficulty]

    def start_episode(self, context: EpisodeContext) -> None:
        """Start the game for both, each with its own randomness.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """
        self._rng = Random(derive_seed(context.seed, "mistakes"))
        self._agent.start_episode(context)

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Return the agent's move or a deliberate mistake.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The move; the reason says when it is a deliberate mistake.
        """
        if self._rng.random() < self._rate:
            return Decision(
                self._rng.choice(legal), "Deliberate mistake set by the difficulty level."
            )
        return self._agent.decide(observation, legal)

    def feedback(self, reward: float) -> None:
        """Pass the reward on.

        Args:
            reward: Reward received by this agent.
        """
        self._agent.feedback(reward)

    def end_episode(self, result: GameResult) -> None:
        """Pass the result on.

        Args:
            result: Result of the game for all players.
        """
        self._agent.end_episode(result)
