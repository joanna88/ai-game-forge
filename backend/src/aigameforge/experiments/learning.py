"""Learning experiment: train, check every new strategy and judge the result.

The seeds of training, validation and test games are separate. Only training games
change a strategy, and test games never influence which strategy is chosen.
"""

from dataclasses import dataclass
from statistics import fmean

from pydantic import BaseModel, ConfigDict

from aigameforge.agents.learning_agent import TrainableAgent
from aigameforge.agents.random_agent import RandomAgent
from aigameforge.agents.registry import LLMAccess, create_trainable_agent
from aigameforge.core.seeds import derive_seed
from aigameforge.experiments.arena import Arena, Played, phase_seeds
from aigameforge.experiments.config import LearningConfig
from aigameforge.experiments.records import Phase
from aigameforge.experiments.store import ExperimentStore
from aigameforge.learning.strategies import Strategy
from aigameforge.metrics.comparison import RECOMMENDED_GAMES, Comparison, compare

NOTABLE_FALLBACK = 0.1  # share of random moves that makes a result doubtful


class RoundResult(BaseModel):
    """One round of learning.

    Attributes:
        round: Number of the round, from 1.
        training_outcome: Average outcome of the training games.
        version: Number of the proposed strategy, or `None` when nothing was proposed.
        accepted: Whether the proposal replaced the previous strategy.
        validation_before: Average outcome of the previous strategy on validation seeds.
        validation_after: Average outcome of the proposal on the same seeds.
        summary: What changed, or why nothing did.
    """

    model_config = ConfigDict(allow_inf_nan=False)

    round: int
    training_outcome: float
    version: int | None
    accepted: bool
    validation_before: float
    validation_after: float | None
    summary: str


class LearningResult(BaseModel):
    """Outcome of a learning experiment.

    Attributes:
        comparison: Test games before and after learning, with the verdict.
        random_outcome: Average outcome of a random player on the same test seeds.
        fallback_before: Share of moves drawn at random after failed answers, before learning.
        fallback_after: The same after learning.
        final_version: Number of the strategy used in the final test.
        rounds: Course of learning.
        warnings: Reasons for caution.
    """

    model_config = ConfigDict(allow_inf_nan=False)

    comparison: Comparison
    random_outcome: float
    fallback_before: float
    fallback_after: float
    final_version: int
    rounds: list[RoundResult]
    warnings: list[str]


@dataclass(frozen=True, slots=True)
class _Checked:
    """A stored strategy with its average outcome on validation seeds.

    Attributes:
        id: Identifier.
        version: Consecutive number within the experiment, from 0.
        strategy: Contents of the strategy.
        validation: Average outcome on validation seeds.
    """

    id: str
    version: int
    strategy: Strategy
    validation: float


class LearningRun:
    """The course of one learning experiment.

    The order is: a test before learning, rounds of training with a check of each new strategy,
    and the same test again at the end.
    """

    def __init__(
        self, config: LearningConfig, arena: Arena, store: ExperimentStore, llm: LLMAccess | None
    ) -> None:
        """Prepare the starting strategy; no game is played yet.

        Args:
            config: Settings of the experiment.
            arena: Where the games are played.
            store: Where strategies are stored.
            llm: The chosen model, for agents that need one.

        Raises:
            AppError: When the agent does not learn or the chosen strategy does not fit.
        """
        self._config = config
        self._arena = arena
        self._store = store
        self._llm = llm
        chosen = store.strategy(config.strategy_id).strategy if config.strategy_id else None
        self._initial = self._agent(chosen).strategy()

    def run(self) -> LearningResult:
        """Play all phases and return the verdict.

        Returns:
            The comparison of test games before and after learning, with the course of all rounds.

        Raises:
            AppError: When the experiment could not be finished, e.g. the model stopped.
            RunCancelledError: When it was cancelled. Finished games stay in the database.
        """
        config = self._config
        experiment = self._arena.experiment_id
        test_seeds = phase_seeds(config.seed, "test", config.test_games)
        first = self._store.add_strategy(
            experiment,
            0,
            self._initial,
            status="initial",
            summary="Copy of an earlier strategy." if config.strategy_id else "Starting point.",
            parent_id=config.strategy_id,
        )
        before = self._evaluate(first, self._initial, "baseline", test_seeds)
        current = _Checked(first, 0, self._initial, self._validate(first, self._initial))
        self._store.judge_strategy(first, "initial", current.validation)
        trained = current
        rounds = []
        for number in range(1, config.rounds + 1):
            current, trained, summary = self._round(number, current, trained)
            rounds.append(summary)

        warnings = []
        if current.version == 0:
            after = before
            warnings.append("No new strategy was accepted, so the final test was not needed.")
        else:
            after = self._evaluate(current.id, current.strategy, "test", test_seeds)
        if config.test_games < RECOMMENDED_GAMES:
            warnings.append(
                f"Only {config.test_games} test games; use at least {RECOMMENDED_GAMES}."
            )
        guessed = max(_fallback_share(before), _fallback_share(after))
        if guessed >= NOTABLE_FALLBACK:
            warnings.append(
                f"Up to {guessed:.0%} of the moves in the test games were random, because the "
                "model gave no valid move. The result says little about the model."
            )
        random = self._arena.reference(RandomAgent(), test_seeds)
        return LearningResult(
            comparison=compare(_outcomes(before), _outcomes(after), config.seed),
            random_outcome=fmean(random),
            fallback_before=_fallback_share(before),
            fallback_after=_fallback_share(after),
            final_version=current.version,
            rounds=rounds,
            warnings=warnings,
        )

    def _round(
        self, number: int, current: _Checked, trained: _Checked
    ) -> tuple[_Checked, _Checked, RoundResult]:
        """Train a copy of `trained` and accept it only if it is no worse than `current`.

        `trained` can differ from `current`, because some agents continue from a strategy that
        was not accepted.

        Args:
            number: Number of the round, from 1.
            current: The accepted strategy, used for playing.
            trained: The strategy that training continues from.

        Returns:
            The strategy to play with, the one to train next, and a summary.
        """
        config = self._config
        agent = self._agent(trained.strategy)
        start = (number - 1) * config.games_per_round
        seeds = phase_seeds(config.seed, "train", config.games_per_round, start)
        games = self._arena.play(
            agent, seeds, "train", strategy_id=trained.id, start=start, training=True
        )
        revision = agent.revise(
            derive_seed(config.seed, "revise", number), self._arena.control.cancel
        )
        summary = RoundResult(
            round=number,
            training_outcome=fmean(_outcomes(games)),
            version=None,
            accepted=False,
            validation_before=current.validation,
            validation_after=None,
            summary=revision.summary,
        )
        if revision.strategy is None:
            return current, trained, summary
        identifier = self._store.add_strategy(
            self._arena.experiment_id,
            number,
            revision.strategy,
            status="rejected",  # until the check says otherwise
            summary=revision.summary,
            parent_id=trained.id,
            prompt_tokens=revision.prompt_tokens,
            completion_tokens=revision.completion_tokens,
        )
        outcome = self._validate(identifier, revision.strategy)
        accepted = outcome >= current.validation
        self._store.judge_strategy(identifier, "accepted" if accepted else "rejected", outcome)
        summary = summary.model_copy(
            update={"version": number, "accepted": accepted, "validation_after": outcome}
        )
        candidate = _Checked(identifier, number, revision.strategy, outcome)
        if accepted:
            return candidate, candidate, summary
        return current, candidate if agent.trains_on_rejected else current, summary

    def _validate(self, strategy_id: str, strategy: Strategy) -> float:
        """Return the average outcome of a strategy on validation seeds.

        Args:
            strategy_id: Identifier of the strategy version.
            strategy: The strategy to check.

        Returns:
            Average outcome from 0 to 1.
        """
        seeds = phase_seeds(self._config.seed, "validation", self._config.validation_games)
        return fmean(_outcomes(self._evaluate(strategy_id, strategy, "validation", seeds)))

    def _evaluate(
        self, strategy_id: str, strategy: Strategy, phase: Phase, seeds: list[int]
    ) -> list[Played]:
        """Play without learning, using a new agent, so nothing can leak out of the games.

        Args:
            strategy_id: Identifier of the strategy version.
            strategy: The strategy to play with, or `None` for a new agent.
            phase: Part of the experiment.
            seeds: One seed per game.

        Returns:
            Results of the games, in the order of seeds.
        """
        return self._arena.play(self._agent(strategy), seeds, phase, strategy_id=strategy_id)

    def _agent(self, strategy: Strategy | None) -> TrainableAgent:
        """Create the tested agent with a given strategy.

        Args:
            strategy: The strategy to start from, or `None` for a new agent.

        Returns:
            A new agent without any experience from earlier games.
        """
        return create_trainable_agent(
            self._config.agent_id, self._arena.game.spec, self._llm, strategy
        )


def _outcomes(games: list[Played]) -> list[float]:
    """Return the outcomes of games.

    Args:
        games: Finished games.

    Returns:
        Outcomes from 0 to 1, in the order of games.
    """
    return [game.outcome for game in games]


def _fallback_share(games: list[Played]) -> float:
    """Return the share of moves that were drawn because the agent gave no valid one.

    Args:
        games: Finished games.

    Returns:
        Share from 0 to 1.
    """
    moves = sum(game.moves for game in games)
    return sum(game.fallback_moves for game in games) / moves if moves else 0.0
