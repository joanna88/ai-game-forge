"""Numbers for charts, the Dashboard and descriptions of strategies."""

import pytest
from sqlalchemy import text

from aigameforge.experiments.config import load_config
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.execution import execute
from aigameforge.experiments.statistics import dashboard, trend
from aigameforge.experiments.store import ExperimentStore
from aigameforge.learning.description import describe
from aigameforge.learning.reflective import ReflectiveStrategy
from aigameforge.learning.value import ValueEntry, ValueStrategy
from aigameforge.llm.hub import ModelHub
from aigameforge.persistence.database import Database


def play(database: Database, **settings: object) -> str:
    """Run a small experiment and return its identifier."""
    store = ExperimentStore(database)
    data = {"kind": "series", "game_id": "tic_tac_toe", "agent_id": "random", "games": 30}
    identifier = store.create(load_config(data | settings))
    status = execute(identifier, store, ModelHub([]), RunControl(), lambda _kind, _data: None)
    assert status == "completed"
    return identifier


def test_empty_lab(database: Database) -> None:
    data = dashboard(database)
    assert (data.experiments, data.games, data.outcome, data.by_game) == (0, 0, None, [])
    assert trend(database, "missing") == []


def test_trend_covers_every_game_once(database: Database) -> None:
    identifier = play(database, games=250)
    points = trend(database, identifier)
    assert len(points) == 84  # groups of three
    assert (points[0].first, points[0].last, points[-1].last) == (1, 3, 250)
    assert sum(point.games for point in points) == 250
    metrics = ExperimentStore(database).metrics(identifier)["play"]
    assert sum(p.outcome * p.games for p in points) / 250 == pytest.approx(metrics.outcome)
    assert sum(p.win_rate * p.games for p in points) == pytest.approx(metrics.wins)
    assert sum(p.moves * p.games for p in points) == pytest.approx(metrics.total_moves)
    assert points[0].tokens is None


def test_dashboard_adds_up(database: Database) -> None:
    weak = play(database, seed=1)
    strong = play(database, agent_id="rule_based", games=50)
    play(database, agent_id="rule_based", games=5)  # too few games to be the best
    learning = _learn(database)
    data = dashboard(database)
    assert (data.experiments, data.queued, data.active) == (4, 0, [])
    snake, tic = data.by_game
    assert (snake.game_id, tic.game_id, tic.games) == ("snake", "tic_tac_toe", 85)
    assert tic.best is not None
    assert (tic.best.experiment_id, tic.best.games) == (strong, 50)
    assert [r.experiment_id for r in tic.history][:2] == [weak, strong]
    assert [(r.experiment_id, r.phase) for r in snake.history] == [(learning, "test")]
    assert snake.games == 2 * 20  # training and validation games are not judged
    with database.engine.connect() as connection:
        every = connection.execute(text("SELECT count(*) FROM episodes")).scalar()
        average = connection.execute(
            text("SELECT avg(outcome) FROM episodes WHERE phase IN ('play', 'baseline', 'test')")
        ).scalar()
    assert data.games == every
    assert data.outcome == pytest.approx(average)


def _learn(database: Database) -> str:
    store = ExperimentStore(database)
    config = {
        "kind": "learning",
        "game_id": "snake",
        "agent_id": "learning_value",
        "rounds": 2,
        "games_per_round": 100,
        "validation_games": 20,
        "test_games": 20,
    }
    identifier = store.create(load_config(config))
    execute(identifier, store, ModelHub([]), RunControl(), lambda _kind, _data: None)
    return identifier


def test_running_agents_are_active(database: Database) -> None:
    store = ExperimentStore(database)
    config = {"kind": "match", "game_id": "tic_tac_toe"}
    players = [{"agent_id": "human"}, {"agent_id": "random"}]
    match = store.create(load_config(config | {"players": players}))
    store.start(match)
    store.create(load_config({"kind": "series", "game_id": "snake", "agent_id": "random"}))
    data = dashboard(database)
    assert (data.experiments, data.queued) == (1, 1)
    assert [(a.experiment_id, a.agents) for a in data.active] == [(match, ["human", "random"])]


def value(**situations: dict[str, float]) -> ValueStrategy:
    """Return ratings of moves."""
    values = {
        key: {action: ValueEntry(value=rating, visits=2) for action, rating in moves.items()}
        for key, moves in situations.items()
    }
    return ValueStrategy(game_id="snake", rules_version="1", episodes=3, values=values)


def test_changes_of_ratings() -> None:
    old = value(a={"up": 1, "down": 0}, b={"up": 1})
    new = value(a={"up": 0, "down": 1}, b={"up": 2}, c={"left": 1})
    change = describe(new, old)
    assert (change.situations, change.new_situations, change.changed_choices) == (3, 1, 1)
    assert [(m.situation, m.action, m.previous) for m in change.common] == [
        ("a", "down", "up"),
        ("b", "up", "up"),
        ("c", "left", None),
    ]
    first = describe(old, None)
    assert (first.has_parent, first.new_situations, first.changed_choices) == (False, 0, 0)


def test_changes_of_lessons() -> None:
    def lessons(*items: str) -> ReflectiveStrategy:
        return ReflectiveStrategy(game_id="snake", rules_version="1", lessons=items)

    change = describe(lessons("b", "c"), lessons("a", "b"))
    assert (change.lessons, change.added_lessons, change.removed_lessons) == (
        ["b", "c"],
        ["c"],
        ["a"],
    )
    assert describe(lessons("a"), None).added_lessons == []
