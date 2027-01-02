"""The promise of fast mode: many games, all stored, in reasonable time and memory."""

import time
import tracemalloc

from aigameforge.agents.random_agent import RandomAgent
from aigameforge.experiments.arena import Arena, phase_seeds
from aigameforge.experiments.config import SeriesConfig
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.execution import execute
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import GameRecord
from aigameforge.games.replay import replay
from aigameforge.llm.hub import ModelHub
from aigameforge.persistence.database import Database

GAMES = 1000


def test_thousand_games_are_fast_and_complete(database: Database) -> None:
    store = ExperimentStore(database)
    config = SeriesConfig(
        game_id="tic_tac_toe", agent_id="random", opponent_id="fixed_rules", games=GAMES
    )
    identifier = store.create(config)
    started = time.perf_counter()
    status = execute(identifier, store, ModelHub([]), RunControl(), lambda _kind, _data: None)
    assert time.perf_counter() - started < 30
    assert status == "completed"
    rows = list(store.episode_rows(identifier))
    assert [row.sequence for row in rows] == list(range(1, GAMES + 1))
    for row in rows:
        record = GameRecord.model_validate(row.record)
        assert len(list(replay(record))) == len(record.actions) + 1


def test_memory_does_not_grow_with_the_number_of_games(database: Database) -> None:
    store = ExperimentStore(database)
    config = SeriesConfig(game_id="snake", agent_id="random", games=GAMES, detail="summary")
    arena = Arena(store.create(config), config, store, RunControl(), lambda _kind, _data: None)

    def used_after(start: int, games: int) -> int:
        arena.play(RandomAgent(), phase_seeds(0, "test", games, start), "play", start=start)
        return tracemalloc.get_traced_memory()[0]

    tracemalloc.start()
    try:
        before = used_after(0, 200)
        after = used_after(200, 800)
    finally:
        tracemalloc.stop()
    assert after - before < 1_000_000
