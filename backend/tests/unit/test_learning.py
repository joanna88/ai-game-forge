"""Learning Agent and value strategy tests."""

from random import Random

import pytest

from aigameforge.agents.base import EpisodeContext
from aigameforge.agents.learning_agent import LearningAgent
from aigameforge.core.errors import AppError
from aigameforge.experiments.runner import run_episode
from aigameforge.games.base import GameResult, Observation
from aigameforge.games.registry import create_game
from aigameforge.learning.base import Transition
from aigameforge.learning.value import ValueEntry, ValueLearner, ValueStrategy

SPEC = create_game("snake").spec
LEGAL = ("up", "down")
SEEN = Observation(0, {}, "", "s")
RESULT = GameResult((1.0,), (1.0,), "target", 2)


def test_ratings_follow_rewards_backwards() -> None:
    learner = ValueLearner(SPEC)
    change = learner.learn([Transition("a", "up", 0.0), Transition("b", "up", 1.0)])
    assert (change.episodes, change.new_entries, change.updated_entries) == (1, 2, 0)
    values = learner.export_strategy().values
    assert values["b"]["up"].value == 1.0
    assert values["a"]["up"].value == pytest.approx(0.9)

    change = learner.learn([Transition("b", "up", 0.0)])
    assert (change.new_entries, change.updated_entries) == (0, 1)
    assert learner.export_strategy().values["b"]["up"].value == 0.5


def test_best_known_move_is_chosen_without_exploration() -> None:
    learner = ValueLearner(SPEC)
    learner.learn([Transition("s", "down", 1.0)])
    assert {learner.propose(SEEN, LEGAL, Random(i), explore=False).action for i in range(50)} == {
        "down"
    }
    explored = {learner.propose(SEEN, LEGAL, Random(i), explore=True).action for i in range(50)}
    assert explored == set(LEGAL)
    learner.learn([Transition("s", "down", -9.0)])
    assert learner.propose(SEEN, LEGAL, Random(0), explore=False).action == "up"


def test_agent_learns_only_in_training() -> None:
    learner = ValueLearner(SPEC)
    agent = LearningAgent(learner)
    for training in (False, True):
        agent.start_episode(EpisodeContext(SPEC, 0, 1, training=training))
        agent.feedback(5)  # reward before the first decision is ignored
        agent.decide(SEEN, LEGAL)
        agent.feedback(0.5)
        agent.feedback(0.5)
        agent.end_episode(RESULT)
        assert (agent.last_change is not None) == training
        assert learner.export_strategy().episodes == int(training)
    (entry,) = learner.export_strategy().values["s"].values()
    assert entry.value == 1.0


def test_cancelled_game_leaves_no_trace() -> None:
    learner = ValueLearner(SPEC)
    agent = LearningAgent(learner)
    agent.start_episode(EpisodeContext(SPEC, 0, 1, training=True))
    agent.decide(Observation(0, {}, "", "old"), LEGAL)
    agent.start_episode(EpisodeContext(SPEC, 0, 1, training=True))
    agent.decide(SEEN, LEGAL)
    agent.end_episode(RESULT)
    assert set(learner.export_strategy().values) == {"s"}


def test_strategy_survives_json_and_copies_are_independent() -> None:
    learner = ValueLearner(SPEC)
    learner.learn([Transition("s", "up", 1.0)])
    stored = ValueStrategy.model_validate_json(learner.export_strategy().model_dump_json())
    copy = ValueLearner(SPEC, stored)
    copy.learn([Transition("s", "up", -1.0)])
    assert stored == learner.export_strategy()
    assert copy.export_strategy() != stored


@pytest.mark.parametrize("change", [{"game_id": "tic_tac_toe"}, {"rules_version": "0"}])
def test_strategy_for_another_game_is_refused(change: dict[str, str]) -> None:
    strategy = ValueLearner(SPEC).export_strategy().model_copy(update=change)
    with pytest.raises(AppError, match="another game"):
        ValueLearner(SPEC, strategy)


def test_number_of_states_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ValueLearner, "MAX_STATES", 1)
    learner = ValueLearner(SPEC)
    learner.learn([Transition("a", "up", 1.0), Transition("b", "up", 1.0)])
    assert learner.export_strategy().values == {"b": {"up": ValueEntry(value=1.0, visits=1)}}


def test_training_improves_snake_on_unseen_seeds() -> None:
    game = create_game("snake")
    agent = LearningAgent(ValueLearner(SPEC))

    def average() -> float:
        games = (run_episode(game, [agent], seed) for seed in range(50))
        return sum(episode.result.outcomes[0] for episode in games) / 50

    before = average()
    for seed in range(1000, 1300):
        run_episode(game, [agent], seed, training=True)
    assert average() > before + 0.3
