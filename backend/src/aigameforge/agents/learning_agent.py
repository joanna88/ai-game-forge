"""Agents that learn from their own games."""

from abc import abstractmethod
from collections import deque
from random import Random

from aigameforge.agents.base import Agent, Decision, EpisodeContext
from aigameforge.agents.llm_agent import LLMAgent
from aigameforge.core.cancel import CancelToken
from aigameforge.games.base import Action, GameResult, GameSpec, Observation
from aigameforge.learning.base import StrategyChange, Transition
from aigameforge.learning.reflective import (
    LISTED_GAMES,
    PlayedGame,
    PlayedMove,
    ReflectiveStrategy,
    reflect,
)
from aigameforge.learning.strategies import Revision, Strategy
from aigameforge.learning.value import ValueLearner
from aigameforge.llm.base import LLMProvider, LLMSettings


class TrainableAgent(Agent):
    """An agent with a strategy that changes only through training games.

    A learning experiment plays training games, calls `revise` to get a new strategy and then
    checks it on other boards.

    Attributes:
        trains_on_rejected: Whether training goes on from a strategy that was not accepted.
            True for ratings, which are collected facts and may need many rounds. False
            for lessons, because a bad one would spoil later games.
    """

    trains_on_rejected = False

    @abstractmethod
    def strategy(self) -> Strategy:
        """Return an independent copy of the strategy used for choosing moves.

        Returns:
            The copy; later games do not change it.
        """

    @abstractmethod
    def revise(self, seed: int, cancel: CancelToken) -> Revision:
        """Turn the training games played since the last call into a new strategy.

        Args:
            seed: Randomness of the answer, for agents that ask a model.
            cancel: Cancellation signal.

        Returns:
            The proposal, or only an explanation when nothing new was learned.

        Raises:
            LLMUnavailableError: When the agent needs a model and it does not work.
            RunCancelledError: When the operation was cancelled.
        """


class LearningAgent(TrainableAgent):
    """Learn ratings of moves after every training game, without a language model.

    In training it sometimes tries a random move, to discover ones better than the best known.

    Attributes:
        last_change: Strategy change after the last game; `None` if nothing was learned.
    """

    trains_on_rejected = True

    def __init__(self, learner: ValueLearner) -> None:
        """Take the learner, which keeps its knowledge between games.

        Args:
            learner: Move ratings with the rules of updating them.
        """
        self._learner = learner
        self._games = self._new = self._updated = 0
        self.last_change: StrategyChange | None = None

    def start_episode(self, context: EpisodeContext) -> None:
        """Clear the previous game, which may have been cancelled.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """
        self._rng = Random(context.seed)
        self._training = context.training
        self._episode: list[Transition] = []
        self.last_change = None

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Ask the strategy for a move and remember it.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The move proposed by the strategy.
        """
        suggestion = self._learner.propose(observation, legal, self._rng, explore=self._training)
        self._episode.append(Transition(observation.state_key, suggestion.action))
        return Decision(suggestion.action, suggestion.reason)

    def feedback(self, reward: float) -> None:
        """Add the reward to the latest decision.

        Args:
            reward: Reward received by this agent.
        """
        if self._episode:
            self._episode[-1].reward += reward

    def end_episode(self, result: GameResult) -> None:
        """Learn, if this was a training game.

        Args:
            result: Result of the game for all players.
        """
        if self._training and self._episode:
            self.last_change = self._learner.learn(self._episode)
            self._games += 1
            self._new += self.last_change.new_entries
            self._updated += self.last_change.updated_entries

    def strategy(self) -> Strategy:
        """Return a copy of the move ratings.

        Returns:
            The copy; later games do not change it.
        """
        return self._learner.export_strategy()

    def revise(self, seed: int, cancel: CancelToken) -> Revision:
        """Return the ratings, which are already up to date.

        Args:
            seed: Randomness of the answer, for agents that ask a model.
            cancel: Cancellation signal.

        Returns:
            The ratings with a summary of changes, or only an explanation when no game was played.
        """
        games, new, updated = self._games, self._new, self._updated
        self._games = self._new = self._updated = 0
        if not games:
            return Revision(None, "No training games.")
        return Revision(
            self.strategy(),
            f"Learned from {games} games: {new} new move ratings, {updated} revisions.",
        )


class ReflectiveAgent(TrainableAgent):
    """Play with a language model that gets lessons from earlier games.

    After a series of training games the model writes short lessons, which are added to later
    questions. The weights of the model do not change.
    """

    def __init__(
        self,
        game: GameSpec,
        provider: LLMProvider,
        settings: LLMSettings,
        strategy: ReflectiveStrategy | None = None,
    ) -> None:
        """Start without lessons or from the given ones.

        Args:
            game: The game to be played.
            provider: Access to the model.
            settings: The model and its parameters.
            strategy: Lessons to start from.

        Raises:
            AppError: When the strategy is for another game or rules version.
        """
        if strategy is None:
            strategy = ReflectiveStrategy(game_id=game.id, rules_version=game.rules_version)
        strategy.require_for(game)
        self._game = game
        self._provider = provider
        self._settings = settings
        self._strategy = strategy
        self._player = LLMAgent(provider, settings, lessons=strategy.lessons)
        self._games: deque[PlayedGame] = deque(maxlen=LISTED_GAMES)
        self._played = 0

    def start_episode(self, context: EpisodeContext) -> None:
        """Clear the previous game, which may have been cancelled.

        Args:
            context: Description of the game, the player's number, the seed and the cancellation
                signal.
        """
        self._context = context
        self._moves: list[tuple[str, Action, float]] = []
        self._player.start_episode(context)

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Let the model choose and remember the position.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The model's decision, unchanged.
        """
        decision = self._player.decide(observation, legal)
        self._moves.append((observation.text, decision.action, 0.0))
        return decision

    def feedback(self, reward: float) -> None:
        """Add the reward to the latest decision.

        Args:
            reward: Reward received by this agent.
        """
        self._player.feedback(reward)
        if self._moves:
            position, action, total = self._moves[-1]
            self._moves[-1] = (position, action, total + reward)

    def end_episode(self, result: GameResult) -> None:
        """Keep the game for reflection, if this was a training game.

        Args:
            result: Result of the game for all players.
        """
        if self._context.training and self._moves:
            self._played += 1
            self._games.append(
                PlayedGame(
                    result.outcomes[self._context.player],
                    result.reason,
                    tuple(PlayedMove(*move) for move in self._moves),
                )
            )

    def strategy(self) -> Strategy:
        """Return the current lessons.

        Returns:
            The lessons with the number of games they come from.
        """
        return self._strategy

    def revise(self, seed: int, cancel: CancelToken) -> Revision:
        """Ask the model for lessons. They are used only by an agent created with them.

        Args:
            seed: Randomness of the answer, for agents that ask a model.
            cancel: Cancellation signal.

        Returns:
            New lessons, or the reason why there are none.

        Raises:
            LLMUnavailableError: When the model does not work.
            RunCancelledError: When the operation was cancelled.
        """
        games, played = list(self._games), self._played
        self._games.clear()
        self._played = 0
        if not games:
            return Revision(None, "No training games.")
        old = self._strategy.lessons
        answer = reflect(self._provider, self._settings, self._game, old, games, seed, cancel)
        used = answer.prompt_tokens, answer.completion_tokens
        if answer.lessons is None:
            return Revision(None, f"The model gave no usable lessons ({answer.error}).", *used)
        if set(answer.lessons) == set(old):
            return Revision(None, "The model repeated the current lessons.", *used)
        added, removed = len(set(answer.lessons) - set(old)), len(set(old) - set(answer.lessons))
        strategy = self._strategy.model_copy(
            update={"lessons": answer.lessons, "episodes": self._strategy.episodes + played}
        )
        summary = f"After {played} games: {added} lessons added, {removed} removed."
        return Revision(strategy, summary, *used)
