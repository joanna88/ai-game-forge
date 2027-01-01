"""Learning move ratings with tabular Q-learning.

Each pair of a situation and a move has a rating. A good result raises it and a bad one lowers
it.
"""

from random import Random
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from aigameforge.games.base import Action, GameSpec, Observation
from aigameforge.learning.base import BaseStrategy, Learner, StrategyChange, Suggestion, Transition


class ValueEntry(BaseModel):
    """Rating of one move in one situation.

    Attributes:
        value: Rating of the move. The higher, the better.
        visits: How many times the move was tried in this situation.
    """

    model_config = ConfigDict(extra="forbid")

    value: float = Field(default=0.0, allow_inf_nan=False)
    visits: int = Field(default=0, ge=0)


class ValueStrategy(BaseStrategy):
    """Ratings of moves in the situations met so far.

    Attributes:
        kind: Always `value`.
        values: Ratings by situation and move.
    """

    kind: Literal["value"] = "value"
    values: dict[str, dict[Action, ValueEntry]] = Field(default_factory=dict)


class ValueLearner(Learner):
    """Remember how good moves turned out to be in similar situations.

    `propose` uses the ratings to choose a move and `learn` updates them after a game.
    """

    DISCOUNT = 0.9
    MIN_LEARNING_RATE = 0.05
    MIN_EXPLORATION = 0.05
    EXPLORATION_HALF_LIFE = 100
    MAX_STATES = 200_000

    def __init__(self, game: GameSpec, strategy: ValueStrategy | None = None) -> None:
        """Start from an empty strategy or from a copy of the given one.

        Args:
            game: Description of the game.
            strategy: Ratings to start from.

        Raises:
            AppError: When the strategy is for another game or another rules version.
        """
        if strategy is None:
            strategy = ValueStrategy(game_id=game.id, rules_version=game.rules_version)
        strategy.require_for(game)
        self._strategy = strategy.model_copy(deep=True)

    def propose(
        self, observation: Observation, legal: tuple[Action, ...], rng: Random, *, explore: bool
    ) -> Suggestion:
        """Choose the highest-rated move, drawing at random between ties.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.
            rng: Source of randomness.
            explore: Whether random moves are allowed in order to find better ones.

        Returns:
            The move with its rating as the reason.
        """
        if explore and rng.random() < self._exploration():
            return Suggestion(rng.choice(legal), "Trying a random move while learning.")
        known = self._strategy.values.get(observation.state_key, {})
        if not known:
            return Suggestion(rng.choice(legal), "Unknown situation, random move.")
        values = {a: known[a].value if a in known else 0.0 for a in legal}
        best = max(values.values())
        action = rng.choice([a for a, value in values.items() if value == best])
        visits = known[action].visits if action in known else 0
        return Suggestion(action, f"Highest rating {best:.2f}, earlier tries: {visits}.")

    def learn(self, episode: list[Transition]) -> StrategyChange:
        """Revise ratings from the last move back to the first.

        Going backwards lets the result of the game reach earlier moves at once.

        Args:
            episode: Decisions of one player in the order they were made, with their rewards.

        Returns:
            The number of new and revised ratings.
        """
        values = self._strategy.values
        new = updated = 0
        following = 0.0
        for step in reversed(episode):
            target = step.reward + self.DISCOUNT * following
            if step.state_key in values or len(values) < self.MAX_STATES:
                known = values.setdefault(step.state_key, {})
                if step.action in known:
                    updated += 1
                else:
                    new += 1
                entry = known.setdefault(step.action, ValueEntry())
                entry.visits += 1
                rate = max(self.MIN_LEARNING_RATE, 1 / entry.visits)
                entry.value += rate * (target - entry.value)
                following = max(e.value for e in known.values())
            else:
                following = target
        self._strategy.episodes += 1
        return StrategyChange(self._strategy.episodes, new, updated)

    def export_strategy(self) -> ValueStrategy:
        """Return an independent copy of the strategy.

        Returns:
            The copy; later games do not change it.
        """
        return self._strategy.model_copy(deep=True)

    def _exploration(self) -> float:
        """Return the chance of a random move, which falls with the number of games.

        Returns:
            Probability from 0 to 1.
        """
        half = self.EXPLORATION_HALF_LIFE
        return max(self.MIN_EXPLORATION, half / (half + self._strategy.episodes))
