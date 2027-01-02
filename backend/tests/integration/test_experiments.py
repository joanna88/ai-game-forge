"""Experiments: running, storing, comparing and moving them."""

import csv
import io
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from aigameforge.core.errors import AppError
from aigameforge.experiments.compare import compare_experiments
from aigameforge.experiments.config import AnyConfig, MatchConfig, ModelChoice, load_config
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.estimate import estimate
from aigameforge.experiments.execution import check_config, execute
from aigameforge.experiments.store import ExperimentStore
from aigameforge.experiments.transfer import export_csv, export_json, import_file
from aigameforge.games.replay import replay
from aigameforge.llm.base import LLMResponse, LLMSettings, ModelInfo
from aigameforge.llm.hub import ModelHub
from aigameforge.persistence.database import Database
from tests.fakes import FirstLegalProvider

MODEL = ModelChoice(provider="fake", settings=LLMSettings(model="fake"))


def series(**changes: Any) -> Any:
    """Return settings of a small series."""
    return load_config(
        {"kind": "series", "game_id": "tic_tac_toe", "agent_id": "random", "games": 30} | changes
    )


def run(
    config: AnyConfig, store: ExperimentStore, hub: ModelHub | None = None
) -> tuple[str, list[tuple[str, Mapping[str, object]]]]:
    """Run an experiment and return its identifier and events."""
    events: list[tuple[str, Mapping[str, object]]] = []
    identifier = store.create(config)
    status = execute(
        identifier,
        store,
        hub or ModelHub([]),
        RunControl(),
        lambda kind, data: events.append((kind, data)),
    )
    assert status == "completed"
    return identifier, events


def test_metrics_match_a_hand_computed_example(database: Database) -> None:
    store = ExperimentStore(database)
    identifier, _ = run(series(games=4, seed=3), store)
    rows = [
        (1.0, 1.0, "win", 3, 1.0, 0, 0, 300, 30, 6.0, 10.0),
        (0.5, 0.5, "draw", 5, 0.0, 2, 1, 500, 50, 10.0, 20.0),
        (0.0, 0.0, "win", 4, -1.0, 1, 0, None, None, 4.0, 30.0),
        (1.0, 1.0, "win", 4, 1.0, 0, 1, 200, 20, 12.0, 40.0),
    ]
    with database.engine.begin() as connection:
        for number, row in enumerate(rows, 1):
            connection.exec_driver_sql(
                "UPDATE episodes SET outcome=?, score=?, ending=?, moves=?, reward=?, "
                "invalid_attempts=?, fallback_moves=?, prompt_tokens=?, completion_tokens=?, "
                "decision_ms=?, duration_ms=? WHERE sequence=?",
                (*row, number),
            )
    metrics = store.metrics(identifier)["play"]
    assert (metrics.games, metrics.outcome, metrics.wins, metrics.draws) == (4, 0.625, 2, 1)
    assert (metrics.moves, metrics.total_moves, metrics.invalid_attempts) == (4, 16, 3)
    assert (metrics.fallback_share, metrics.decision_ms, metrics.game_ms) == (0.125, 2.0, 25.0)
    assert (metrics.prompt_tokens, metrics.completion_tokens) == (1000, 100)
    assert (metrics.reward, metrics.endings) == (0.25, {"draw": 1, "win": 3})
    assert metrics.low < 0.625 < metrics.high


@pytest.mark.parametrize("game_id", ["connect_four", "treasure_hunt", "asteroid_run"])
def test_live_and_fast_modes_give_identical_games(database: Database, game_id: str) -> None:
    store = ExperimentStore(database)
    stored = []
    for live in ({}, {"every": 1, "delay_ms": 0}):
        identifier, events = run(
            series(game_id=game_id, agent_id="fixed_rules", games=6, live=live), store
        )
        stored.append(
            [
                (store.record(e.id), e.outcome, e.score, e.reward, e.moves)
                for e in store.episodes(identifier)
            ]
        )
        assert any(kind == "move" for kind, _ in events) == bool(live)
    assert stored[0] == stored[1]


def test_chosen_games_are_shown_move_by_move(database: Database) -> None:
    store = ExperimentStore(database)
    live = {"numbers": [2], "every": 5, "delay_ms": 0}
    identifier, events = run(series(games=10, live=live), store)
    json.dumps(events)  # everything can be sent to a browser
    shown = [data["game"] for kind, data in events if kind == "game_started"]
    assert shown == [2, 5, 10]
    episode = store.episodes(identifier)[1]
    boards = [
        data["state"]
        for kind, data in events
        if data.get("game") == 2 and kind in ("game_started", "move")
    ]
    assert boards == list(replay(store.record(episode.id)))
    finished = next(data for kind, data in events if kind == "game_finished")
    assert finished["outcomes"][episode.player] == episode.outcome  # type: ignore[index]


def test_progress_is_not_sent_for_every_game(database: Database) -> None:
    _, events = run(series(games=1000), ExperimentStore(database))
    assert sum(kind == "progress" for kind, _ in events) < 50


@pytest.mark.parametrize(
    ("detail", "games", "detailed"),
    [("full", 20, 20), (None, 20, 20), (None, 110, 11), ("sampled", 20, 2), ("summary", 20, 0)],
)
def test_detail_levels(database: Database, detail: str | None, games: int, detailed: int) -> None:
    store = ExperimentStore(database)
    identifier, _ = run(series(games=games, detail=detail), store)
    episodes = store.episodes(identifier, limit=200)
    assert [e.sequence for e in episodes] == list(range(1, games + 1))
    assert sum(e.detailed for e in episodes) == detailed
    for episode in (episodes[0], episodes[9]):
        decisions = store.decisions(episode.id)
        assert tuple(d.action for d in decisions) == store.record(episode.id).actions
        assert all(d.action in d.legal and d.observation for d in decisions)
        assert all((d.reason is not None) == episode.detailed for d in decisions)


def test_faulty_decisions_are_always_kept_in_a_sample(database: Database) -> None:
    store = ExperimentStore(database)

    class Clumsy(FirstLegalProvider):
        asked = 0

        def generate(self, question: Any, cancel: Any) -> LLMResponse:
            self.asked += 1
            return LLMResponse("?") if self.asked == 2 else super().generate(question, cancel)

    config = series(agent_id="llm", model=MODEL, games=3, detail="sampled")
    identifier, _ = run(config, store, ModelHub([Clumsy()]))
    kept = [d for e in store.episodes(identifier) for d in store.decisions(e.id) if d.errors]
    assert [d.errors for d in kept] == [["invalid_format"]]
    metrics = store.metrics(identifier)["play"]
    assert metrics.invalid_attempts == 1
    assert metrics.prompt_tokens == 10 * metrics.total_moves


def test_comparison_needs_the_same_boards(database: Database) -> None:
    store = ExperimentStore(database)
    base, _ = run(series(games=100), store)
    better, _ = run(series(games=60, agent_id="fixed_rules"), store)
    first, second = compare_experiments(store, [base, better])
    assert (first.against_first, first.problem) == (None, "")
    assert second.against_first is not None
    assert (second.against_first.verdict, second.against_first.games) == ("improved", 60)

    for change, problem in (
        ({"game_id": "connect_four"}, "Different games."),
        ({"difficulty": "hard"}, "Different difficulty levels."),
        ({"seed": 1}, "Different seeds, so the boards were not the same."),
        ({"opponent_id": "fixed_rules"}, "Different opponents."),
    ):
        other, _ = run(series(games=5, **change), store)
        item = compare_experiments(store, [base, other])[1]
        assert (item.against_first, item.problem) == (None, problem)
    for wrong in ([base], [base, base], [base] * 11):
        with pytest.raises(AppError, match="different experiments"):
            compare_experiments(store, wrong)


def test_learned_strategy_can_be_tested_and_compared(database: Database) -> None:
    store = ExperimentStore(database)
    learning = load_config(
        {
            "kind": "learning",
            "game_id": "snake",
            "agent_id": "score_table",
            "rounds": 1,
            "games_per_round": 150,
            "validation_games": 5,
            "test_games": 30,
        }
    )
    learned, _ = run(learning, store)
    final = store.strategies(learned)[-1]
    replayed, _ = run(series(game_id="snake", agent_id="score_table", strategy_id=final.id), store)
    item = compare_experiments(store, [learned, replayed])[1]
    assert item.against_first is not None
    assert item.against_first.difference == 0  # the same strategy on the same boards
    infos = store.list_strategies(game_id="snake", experiment_id=None, limit=10, offset=0)
    assert [(i.version, i.status) for i in infos] == [(0, "initial"), (1, "accepted")]
    assert store.list_strategies(game_id="x", experiment_id=None, limit=10, offset=0) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"game_id": "chess"}, "no such game"),
        ({"agent_id": "oracle"}, "no such agent"),
        ({"agent_id": "human"}, "only in Playground"),
        ({"agent_id": "llm"}, "needs a model"),
        ({"agent_id": "llm", "model": MODEL.model_dump()}, "no such model provider"),
        ({"strategy_id": "x"}, "no such strategy"),
        ({"kind": "learning"}, "does not learn"),
        ({"kind": "match", "players": [{"agent_id": "random"}]}, "needs 2 player"),
    ],
)
def test_impossible_settings_are_refused(
    database: Database, changes: dict[str, Any], problem: str
) -> None:
    data = {"kind": "series", "game_id": "tic_tac_toe", "agent_id": "random"} | changes
    if data["kind"] == "match":
        del data["agent_id"]
    with pytest.raises(AppError, match=problem):
        check_config(load_config(data), ExperimentStore(database), ModelHub([]))


def test_estimates(database: Database) -> None:
    store = ExperimentStore(database)
    free = estimate(series(games=1000), store, ModelHub([]))
    assert free.seconds is not None
    assert 0 < free.seconds < 60

    class Cloud(FirstLegalProvider):
        is_cloud = True

        def list_models(self) -> list[ModelInfo]:
            return [ModelInfo("fake", input_price=1.0, output_price=2.0)]

    hub = ModelHub([Cloud()])
    config = series(agent_id="llm", model=MODEL, games=10)
    unknown = estimate(config, store, hub)
    assert (unknown.seconds, unknown.cost_usd) == (None, None)
    assert "test question" in unknown.basis
    run(config, store, hub)
    known = estimate(series(agent_id="llm", model=MODEL, games=1000), store, hub)
    assert known.seconds is not None
    assert "earlier experiment" in known.basis
    assert known.cost_usd == pytest.approx(
        1000 * store.typical_game("tic_tac_toe", "easy", "llm", "fake").moves * 20 / 1e6  # type: ignore[union-attr]
    )
    assert any("Paid" in warning for warning in known.warnings)
    other_game = estimate(
        series(game_id="connect_four", agent_id="llm", model=MODEL, games=10), store, hub
    )
    assert "Recent answers" in other_game.basis


def test_export_and_import(database: Database, tmp_path: Path) -> None:
    store = ExperimentStore(database)
    identifier, _ = run(series(games=12, name="Mine", detail="full"), store)
    file = tmp_path / "x.json"
    file.write_text("".join(export_json(database, identifier)))

    other = Database(tmp_path / "other.db")
    other.migrate()
    assert import_file(other, file) == identifier
    copy = ExperimentStore(other)
    assert copy.experiment(identifier) == store.experiment(identifier)
    assert copy.metrics(identifier) == store.metrics(identifier)
    first = copy.episodes(identifier)[0]
    assert copy.decisions(first.id) == store.decisions(store.episodes(identifier)[0].id)
    with pytest.raises(AppError, match="already here"):
        import_file(other, file)
    other.close()

    table = list(csv.DictReader(io.StringIO("".join(export_csv(store, identifier)))))
    assert [row["sequence"] for row in table] == [str(n) for n in range(1, 13)]
    assert float(table[0]["outcome"]) == store.episodes(identifier)[0].outcome


def test_learning_experiment_survives_the_journey(database: Database, tmp_path: Path) -> None:
    store = ExperimentStore(database)
    config = {
        "kind": "learning",
        "game_id": "tic_tac_toe",
        "agent_id": "score_table",
        "rounds": 2,
        "games_per_round": 5,
        "validation_games": 2,
        "test_games": 2,
    }
    earlier, _ = run(load_config(config), store)
    start = store.strategies(earlier)[0].id
    identifier, _ = run(load_config(config | {"strategy_id": start}), store)
    file = tmp_path / "x.json"
    file.write_text("".join(export_json(database, identifier)))
    other = Database(tmp_path / "other.db")
    other.migrate()
    import_file(other, file)
    versions = ExperimentStore(other).strategies(identifier)
    assert versions[0].parent_id is None  # its parent stayed on the other computer
    assert [v.strategy for v in versions] == [v.strategy for v in store.strategies(identifier)]
    assert [v.id for v in versions[1:]] == [v.id for v in store.strategies(identifier)[1:]]
    other.close()


def test_file_with_old_agent_names_can_be_imported(database: Database, tmp_path: Path) -> None:
    identifier, _ = run(
        series(agent_id="fixed_rules", opponent_id="fixed_rules", games=2),
        ExperimentStore(database),
    )
    content = "".join(export_json(database, identifier))
    assert "fixed_rules" in content
    file = tmp_path / "old.json"
    file.write_text(content.replace("fixed_rules", "rule_based"))
    other = Database(tmp_path / "other.db")
    other.migrate()
    import_file(other, file)
    store = ExperimentStore(other)
    config = store.experiment(identifier).config
    assert store.typical_game("tic_tac_toe", "easy", "fixed_rules", None) is not None
    other.close()
    assert not isinstance(config, MatchConfig)
    assert (config.agent_id, config.opponent_id) == ("fixed_rules", "fixed_rules")


def _set(path: str, value: object) -> Any:
    """Return a function that changes one value of a package."""

    def change(package: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        target: Any = package
        for key in parents:
            target = target[int(key) if key.isdigit() else key]
        target[last] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        _set("format", "other"),
        _set("version", 2),
        _set("extra", 1),
        _set("experiment.id", "../../etc/passwd"),
        _set("experiment.status", "running"),
        _set("experiment.config", {"kind": "series"}),
        _set("experiment.config.game_id", "snake"),
        _set("episodes.0.outcome", 0.25),
        _set("episodes.0.score", 99),
        _set("episodes.0.ending", "forfeit!"),
        _set("episodes.0.player", 7),
        _set("episodes.0.strategy_id", "00000000-0000-0000-0000-000000000000"),
        _set("episodes.0.record.actions", ["0", "0"]),
        _set("episodes.0.record.actions", []),
        _set("episodes.0.record.rules_version", "0"),
        _set("episodes.0.decisions.0.move", 99),
        _set("episodes.0.decisions.0.reason", "x" * 10_000),
        _set("episodes.0.sequence", "=1+1"),
        _set("episodes.0.sequence", 10**30),
        _set("episodes.0.prompt_tokens", 10**30),
        _set("episodes.0.moves", 1000),
        _set("episodes.0.reward", 1000.0),
        _set("episodes.0.fallback_moves", 1000),
        _set("episodes.0.duration_ms", 1e300),
        _set("experiment.created_at", "0001-01-01T00:00:00+14:00"),
        _set("experiment.created_at", "9999-12-31T23:59:59Z"),
        _set("experiment.finished_at", None),
        _set("experiment.config.agent_id", "\x1b[2J"),
        _set("experiment.result", {"comparison": [1]}),
    ],
)
def test_forged_packages_are_refused(database: Database, tmp_path: Path, change: Any) -> None:
    store = ExperimentStore(database)
    identifier, _ = run(series(games=2), store)
    package = json.loads("".join(export_json(database, identifier)))
    store.delete(identifier)
    change(package)
    file = tmp_path / "x.json"
    file.write_text(json.dumps(package))
    with pytest.raises(AppError):
        import_file(database, file)
    assert store.experiments(matches=False, limit=10) == []


@pytest.mark.parametrize("players", [["human"], ["random", "\x1b[2J"]])
def test_forged_players_are_refused(database: Database, tmp_path: Path, players: list[str]) -> None:
    identifier, _ = run(series(games=1), ExperimentStore(database))
    package = json.loads("".join(export_json(database, identifier)))
    package["experiment"]["config"] = {
        "kind": "match",
        "game_id": "tic_tac_toe",
        "players": [{"agent_id": player} for player in players],
    }
    package["episodes"] = []
    file = tmp_path / "x.json"
    file.write_text(json.dumps(package))
    with pytest.raises(AppError, match="contradicts itself"):
        import_file(database, file)


@pytest.mark.parametrize(
    "change",
    [
        _set("experiment.result.comparison", [1]),
        _set("experiment.result.comparison.difference", float("nan")),
        _set("experiment.result.random_outcome", float("inf")),
    ],
)
def test_forged_verdicts_are_refused(database: Database, tmp_path: Path, change: Any) -> None:
    store = ExperimentStore(database)
    config = {"kind": "learning", "game_id": "snake", "agent_id": "score_table"}
    sizes = {"rounds": 1, "games_per_round": 1, "validation_games": 1, "test_games": 1}
    identifier, _ = run(load_config(config | sizes), store)
    package = json.loads("".join(export_json(database, identifier)))
    store.delete(identifier)
    change(package)
    file = tmp_path / "x.json"
    file.write_text(json.dumps(package))
    with pytest.raises(AppError, match="contradicts itself"):
        import_file(database, file)


def test_imported_text_cannot_control_a_terminal(database: Database, tmp_path: Path) -> None:
    store = ExperimentStore(database)
    identifier, _ = run(series(games=1), store)
    package = json.loads("".join(export_json(database, identifier)))
    store.delete(identifier)
    package["experiment"]["config"]["name"] = "\x1b[2Jname\nsecond"
    package["experiment"]["error"] = "\x1b]0;x\x07"
    file = tmp_path / "x.json"
    file.write_text(json.dumps(package))
    imported = store.experiment(import_file(database, file))
    assert (imported.config.name + imported.error).isprintable()


def test_unreadable_packages(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "x.json"
    with pytest.raises(AppError, match="not a valid"):
        import_file(database, file)
    file.write_text("[" * 100_000)
    with pytest.raises(AppError, match="not a valid"):
        import_file(database, file)
    monkeypatch.setattr("aigameforge.experiments.transfer.MAX_PACKAGE_BYTES", 10)
    with pytest.raises(AppError, match="too large"):
        import_file(database, file)
    with pytest.raises(AppError, match="no such experiment"):
        "".join(export_json(database, "x"))
    with pytest.raises(AppError, match="Wait until"):
        export_json(database, ExperimentStore(database).create(series()))


def test_deleting_removes_everything(database: Database) -> None:
    store = ExperimentStore(database)
    identifier, _ = run(series(), store)
    waiting = store.create(series())
    with pytest.raises(AppError, match="Stop the experiment"):
        store.delete(waiting)
    store.delete(identifier)
    with database.engine.connect() as connection:
        for table in ("episodes", "decisions"):
            assert connection.scalar(text(f"SELECT count(*) FROM {table}")) == 0  # noqa: S608


def test_forfeited_game_can_be_moved(database: Database, tmp_path: Path) -> None:
    """A game that ended by giving up has no result from the rules."""
    store = ExperimentStore(database)
    identifier, _ = run(series(games=1), store)
    package = json.loads("".join(export_json(database, identifier)))
    store.delete(identifier)
    episode = package["episodes"][0]
    episode["record"]["actions"].pop()
    episode["decisions"].pop()
    # Tic Tac Toe gives a reward only for its last move.
    moves = len(range(episode["player"], len(episode["record"]["actions"]), 2))
    episode |= {"ending": "forfeit", "outcome": 0.0, "score": 0.0, "moves": moves, "reward": 0.0}
    file = tmp_path / "x.json"
    file.write_text(json.dumps(package))
    assert import_file(database, file) == identifier


def test_fallback_answers_count_time_without_viewer_delay(database: Database) -> None:
    store = ExperimentStore(database)
    live = {"every": 1, "delay_ms": 20}
    identifier, _ = run(series(games=2, live=live), store)
    for episode in store.episodes(identifier):
        assert episode.duration_ms < 20
