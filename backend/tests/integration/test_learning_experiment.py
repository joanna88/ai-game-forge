"""The learning protocol from start to verdict, with a real database."""

import json
from random import Random
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aigameforge.agents.base import Decision, EpisodeContext
from aigameforge.agents.learning_agent import TrainableAgent
from aigameforge.core.cancel import CancelToken
from aigameforge.core.errors import AppError
from aigameforge.core.seeds import derive_seed
from aigameforge.experiments import learning
from aigameforge.experiments.arena import phase_seeds
from aigameforge.experiments.config import LearningConfig, ModelChoice
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.execution import check_config, execute
from aigameforge.experiments.learning import LearningResult, LearningRun
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import Action, Observation
from aigameforge.games.registry import create_game
from aigameforge.learning.base import StrategyChange, Transition
from aigameforge.learning.reflective import ReflectiveStrategy
from aigameforge.learning.strategies import Revision, Strategy
from aigameforge.learning.value import ValueLearner
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMSettings,
    LLMUnavailableError,
)
from aigameforge.llm.hub import ModelHub
from aigameforge.persistence.database import Database
from aigameforge.persistence.models import EpisodeRow, ExperimentRow
from tests.fakes import FirstLegalProvider


def config(**changes: Any) -> LearningConfig:
    """Return settings of a small experiment."""
    values = {
        "game_id": "snake",
        "agent_id": "learning_value",
        "rounds": 2,
        "games_per_round": 150,
        "validation_games": 20,
        "test_games": 40,
    }
    return LearningConfig.model_validate(values | changes)


def learn(
    config: LearningConfig, store: ExperimentStore, provider: LLMProvider | None = None
) -> tuple[str, LearningResult]:
    """Run an experiment to the end and return its identifier and result."""
    identifier = store.create(config)
    hub = ModelHub([provider] if provider else [])
    assert execute(identifier, store, hub, RunControl(), lambda _kind, _data: None) == "completed"
    return identifier, LearningResult.model_validate(store.experiment(identifier).result)


MODEL = ModelChoice(provider="fake", settings=LLMSettings(model="fake"))


def test_learning_agent_improves_on_new_seeds(database: Database) -> None:
    store = ExperimentStore(database)
    _experiment, result = learn(config(), store)
    assert result.comparison.verdict == "improved"
    assert result.comparison.after > result.random_outcome + 0.5
    assert result.warnings == ["Only 40 test games; use at least 100."]
    with Session(database.engine) as session:
        row = session.scalars(select(ExperimentRow)).one()
        counts = session.execute(
            select(EpisodeRow.phase, func.count()).group_by(EpisodeRow.phase)
        ).all()
    assert (row.status, row.error, row.finished_at is not None) == ("completed", "", True)
    assert row.result == json.loads(result.model_dump_json())
    assert row.config["agent_id"] == "learning_value"
    assert {phase: count for phase, count in counts} == {
        "baseline": 40,
        "train": 300,
        "validation": 60,
        "test": 40,
    }


class NoisyAgent(TrainableAgent):
    """Plays at random and only pretends to learn."""

    def __init__(self, strategy: ReflectiveStrategy) -> None:
        """Keep the strategy, which changes the randomness but not the skill."""
        self._strategy = strategy

    def start_episode(self, context: EpisodeContext) -> None:
        """Mix the strategy into the seed."""
        self._rng = Random(derive_seed(context.seed, *self._strategy.lessons))

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Choose at random."""
        return Decision(self._rng.choice(legal))

    def strategy(self) -> Strategy:
        """Return the pretended strategy."""
        return self._strategy

    def revise(self, seed: int, cancel: CancelToken) -> Revision:
        """Return a new strategy that is no better."""
        return Revision(self._strategy.model_copy(update={"lessons": (str(seed),)}), "Noise.")


def test_agent_that_does_not_learn_is_not_praised(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    def create(_id: str, game: Any, _llm: object, strategy: Any) -> NoisyAgent:
        empty = ReflectiveStrategy(game_id=game.id, rules_version=game.rules_version)
        return NoisyAgent(strategy or empty)

    monkeypatch.setattr(learning, "create_trainable_agent", create)
    verdicts = []
    changed = 0
    for seed in range(10):
        settings = config(
            game_id="tic_tac_toe", seed=seed, games_per_round=1, test_games=100, rounds=3
        )
        _, result = learn(settings, ExperimentStore(database))
        changed += result.final_version > 0
        verdicts.append(result.comparison.verdict)
    assert changed >= 3  # noise passes validation by luck, so the final test matters
    # One false alarm in ten is still expected from a 95% interval now and then.
    assert verdicts.count("improved") <= 1


def test_seed_sets_are_disjoint_and_stored_games_do_not_overlap(database: Database) -> None:
    sets = [set(phase_seeds(3, name, 5000)) for name in ("train", "validation", "test")]
    assert len(set.union(*sets)) == 15000
    learn(config(games_per_round=20), ExperimentStore(database))
    seeds: dict[str, set[int]] = {}
    with Session(database.engine) as session:
        for row in session.scalars(select(EpisodeRow)):
            seeds.setdefault(row.phase, set()).add(row.record["seed"])
    assert seeds["baseline"] == seeds["test"]
    assert len(seeds["train"]) == 40
    assert not seeds["train"] & (seeds["test"] | seeds["validation"])
    assert not seeds["validation"] & seeds["test"]


def test_evaluation_never_changes_a_strategy(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = ValueLearner.learn
    learned = []

    def counted(self: ValueLearner, episode: list[Transition]) -> StrategyChange:
        learned.append(1)
        return original(self, episode)

    monkeypatch.setattr(ValueLearner, "learn", counted)
    learn(config(games_per_round=7), ExperimentStore(database))
    assert len(learned) == 14


def test_worse_strategy_is_rejected_but_ratings_keep_growing(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcomes = iter((0.5, 0.4, 0.5, 0.3))
    monkeypatch.setattr(LearningRun, "_validate", lambda *_: next(outcomes))
    store = ExperimentStore(database)
    experiment, result = learn(config(games_per_round=5, rounds=3), store)
    versions = store.strategies(experiment)
    assert [v.status for v in versions] == ["initial", "rejected", "accepted", "rejected"]
    assert [v.validation_outcome for v in versions] == [0.5, 0.4, 0.5, 0.3]
    assert [v.strategy.episodes for v in versions] == [0, 5, 10, 15]
    assert [v.parent_id for v in versions] == [None, *(v.id for v in versions[:3])]
    assert result.final_version == 2


def test_nothing_accepted_means_no_improvement(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcomes = iter((0.5, 0.4, 0.4))
    monkeypatch.setattr(LearningRun, "_validate", lambda *_: next(outcomes))
    _experiment, result = learn(config(games_per_round=5), ExperimentStore(database))
    assert (result.final_version, result.comparison.verdict) == (0, "no_evidence")
    assert "No new strategy" in result.warnings[0]


def test_stored_experience_rebuilds_the_same_strategy(database: Database) -> None:
    store = ExperimentStore(database)
    for game_id in ("tic_tac_toe", "treasure_hunt"):
        settings = config(game_id=game_id, games_per_round=30, rounds=1)
        experiment, _result = learn(settings, store)
        first, second = store.strategies(experiment)
        learner = ValueLearner(create_game(game_id).spec)
        for episode in store.experience(first.id):
            learner.learn(episode)
        assert learner.export_strategy() == second.strategy


def test_changed_rules_block_old_experience(database: Database) -> None:
    store = ExperimentStore(database)
    experiment, _result = learn(config(games_per_round=1, rounds=1), store)
    with database.engine.begin() as connection:
        connection.execute(
            text("UPDATE episodes SET record = json_set(record, '$.rules_version', '0')")
        )
    with pytest.raises(AppError, match="rules have changed"):
        store.experience(store.strategies(experiment)[0].id)


def test_continuing_from_a_stored_strategy_does_not_change_it(database: Database) -> None:
    store = ExperimentStore(database)
    experiment, _result = learn(config(), store)
    chosen = store.strategies(experiment)[1]
    again, _ = learn(config(seed=9, strategy_id=chosen.id), store)
    first = store.strategies(again)[0]
    assert (first.parent_id, first.strategy) == (chosen.id, chosen.strategy)
    assert store.strategy(chosen.id) == chosen
    with pytest.raises(AppError, match="no such strategy"):
        store.strategy("missing")
    with pytest.raises(AppError, match="another game"):
        check_config(config(game_id="tic_tac_toe", strategy_id=chosen.id), store, ModelHub([]))


def test_same_seed_gives_same_result(database: Database) -> None:
    store = ExperimentStore(database)
    settings = config(game_id="connect_four", opponent_id="rule_based")
    assert learn(settings, store)[1] == learn(settings, store)[1]


class CoachedProvider(FirstLegalProvider):
    """Give a lesson when asked, otherwise the first legal move."""

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Tell questions apart by their expected shape."""
        if "lessons" in str(question.json_schema):
            return LLMResponse('{"lessons": ["Be careful."]}', 50, 5)
        return super().generate(question, cancel)


def test_reflective_agent_goes_through_the_same_protocol(database: Database) -> None:
    store = ExperimentStore(database)
    settings = config(agent_id="learning_reflective", games_per_round=2, model=MODEL)
    experiment, result = learn(settings, store, CoachedProvider())
    initial, coached = store.strategies(experiment)
    assert isinstance(coached.strategy, ReflectiveStrategy)
    assert coached.strategy.lessons == ("Be careful.",)
    assert (initial.status, coached.status) == ("initial", "accepted")
    assert "repeated" in result.rounds[1].summary
    assert result.comparison.verdict == "no_evidence"
    with Session(database.engine) as session:
        row = session.scalars(select(ExperimentRow)).one()
    assert row.config["model"]["settings"]["model"] == "fake"


def test_random_moves_instead_of_answers_are_pointed_out(database: Database) -> None:
    class Babbling(FirstLegalProvider):
        def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
            return LLMResponse("I would rather talk about the weather.")

    settings = config(agent_id="learning_reflective", games_per_round=2, model=MODEL)
    _, result = learn(settings, ExperimentStore(database), Babbling())
    assert result.fallback_before == 1
    assert any("100% of the moves" in warning for warning in result.warnings)


class DyingProvider(FirstLegalProvider):
    """Stop working after some questions."""

    left = 30

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Answer until the limit."""
        self.left -= 1
        if self.left < 0:
            raise LLMUnavailableError("The model stopped.")
        return super().generate(question, cancel)


def test_failure_and_cancellation_keep_finished_games(database: Database) -> None:
    store = ExperimentStore(database)
    identifier = store.create(config(agent_id="learning_reflective", model=MODEL))
    execute(identifier, store, ModelHub([DyingProvider()]), RunControl(), lambda _k, _d: None)

    control = RunControl()
    identifier = store.create(config(live={"numbers": [120], "delay_ms": 0}))

    def stop(kind: str, _data: object) -> None:
        if kind == "game_finished":
            control.stop()

    execute(identifier, store, ModelHub([]), control, stop)
    with Session(database.engine) as session:
        failed, cancelled = session.scalars(
            select(ExperimentRow).order_by(ExperimentRow.created_at)
        )
        saved = session.scalars(
            select(func.count())
            .select_from(EpisodeRow)
            .where(EpisodeRow.experiment_id == cancelled.id, EpisodeRow.phase == "train")
        ).one()
    assert (failed.status, failed.error, failed.result) == ("failed", "The model stopped.", None)
    assert (cancelled.status, saved) == (
        "cancelled",
        60,
    )  # 40 baseline and 20 validation games came first


def test_unexpected_error_is_recorded_without_details(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kw: object) -> None:
        raise RuntimeError("secret path")

    monkeypatch.setattr(learning, "compare", broken)
    store = ExperimentStore(database)
    identifier = store.create(config(games_per_round=1))
    execute(identifier, store, ModelHub([]), RunControl(), lambda _k, _d: None)
    experiment = store.experiment(identifier)
    assert (experiment.status, "Internal error" in experiment.error) == ("failed", True)
    assert "secret" not in experiment.error
