"""Treasure Hunt scenarios."""

import json
from collections.abc import Iterator

import pytest

from aigameforge.games.base import Difficulty, GameConfig
from aigameforge.games.grid import DIRECTIONS, Cell, distances, move
from aigameforge.games.treasure_hunt import VISION, TreasureHunt

LEVELS: tuple[Difficulty, ...] = ("easy", "medium", "hard")


def games(count: int) -> Iterator[TreasureHunt]:
    """Return started games on all levels."""
    for level in LEVELS:
        for seed in range(count):
            game = TreasureHunt()
            game.reset(seed, GameConfig(difficulty=level))
            yield game


def walk_to(game: TreasureHunt, target: Cell) -> float:
    """Take the shortest path, knowing the map, and return the sum of rewards."""
    remaining = distances(target, game._size, game._obstacles)
    total = 0.0
    while game._path[-1] != target:
        here = game._path[-1]
        step = next(d for d in DIRECTIONS if remaining.get(move(here, d)) == remaining[here] - 1)
        total += game.step(step).rewards[0]
    return total


def test_maps_are_solvable_and_treasure_starts_hidden() -> None:
    for game in games(300):
        reach = distances(game._start, game._size, game._obstacles)
        assert game._treasure in reach
        assert game._coins <= reach.keys() - {game._start, game._treasure}
        assert game._shortest == reach[game._treasure] >= game._size
        assert game.observe(0).data["treasure"] is None


def test_shortest_path_gives_full_outcome() -> None:
    for game in games(20):
        walk_to(game, game._treasure)
        result = game.result()
        assert result is not None
        assert (result.reason, result.outcomes) == ("treasure", (1.0,))
        assert result.scores == (100 + 10 * game._collected - result.moves,)


def test_longer_path_lowers_outcome() -> None:
    game = next(games(1))
    there = game.legal_actions()[0]
    back = {"up": "down", "down": "up", "left": "right", "right": "left"}[there]
    game.step(there)
    game.step(back)
    walk_to(game, game._treasure)
    result = game.result()
    assert result is not None
    assert result.outcomes == (0.5 + 0.5 * game._shortest / (game._shortest + 2),)


def test_coin_is_collected_once() -> None:
    game = next(games(1))
    game._coins = {move(game._start, game.legal_actions()[0])}
    first = game.legal_actions()[0]
    assert game.step(first).rewards[0] == pytest.approx(0.09)
    assert game._collected == 1
    assert not game._coins


def test_move_limit_gives_zero_outcome() -> None:
    game = next(games(1))
    game._treasure = (-1, -1)
    turn = 0
    first = game.legal_actions()[0]
    back = {"up": "down", "down": "up", "left": "right", "right": "left"}[first]
    while game.result() is None:
        game.step((first, back)[turn % 2])
        turn += 1
    result = game.result()
    assert result is not None
    assert (result.reason, result.outcomes, turn) == ("move_limit", (0.0,), 72)


def test_hidden_cells_do_not_affect_observation() -> None:
    """Changing the unexplored part of the map must not change what the agent knows."""
    for game in games(30):
        before = game.observe(0)
        hidden = {(r, c) for r in range(game._size) for c in range(game._size)} - game._known
        game._obstacles = (game._obstacles - hidden) | {min(hidden)}
        game._coins = (game._coins - hidden) | {max(hidden)}
        game._treasure = max(hidden)
        after = game.observe(0)
        assert json.dumps(before.data) == json.dumps(after.data)
        assert (before.text, before.state_key) == (after.text, after.state_key)


def test_vision_and_memory() -> None:
    game = next(games(1))
    row, col = game._start
    assert all(max(abs(r - row), abs(c - col)) <= VISION for r, c in game._known)
    known = set(game._known)
    game.step(game.legal_actions()[0])
    assert known <= game._known
    assert "?" in game.observe(0).text


def test_state_key_prefers_treasure_then_coin_then_exploration() -> None:
    game = next(games(1))
    row, col = game._start
    nearby = move(game._start, game.legal_actions()[0])
    direction = "".join("0+-"[(d > 0) - (d < 0)] for d in (nearby[0] - row, nearby[1] - col))

    game._coins = set()
    assert game.observe(0).state_key.startswith("unknown:")
    game._coins = {nearby}
    assert game.observe(0).state_key.startswith(f"coin:{direction}|")
    game._treasure = nearby
    key = game.observe(0).state_key
    assert key.startswith(f"treasure:{direction}|exits:")
    assert game.observe(0).data["treasure"] == list(nearby)


def test_state_key_marks_least_visited_neighbours() -> None:
    game = next(games(1))
    there = game.legal_actions()[0]
    back = {"up": "down", "down": "up", "left": "right", "right": "left"}[there]
    game.step(there)
    game.step(back)
    marks = dict(zip(DIRECTIONS, game.observe(0).state_key.split("exits:")[1], strict=True))
    assert marks[there] == "-"
    assert {d for d, mark in marks.items() if mark == "#"} == set(DIRECTIONS) - set(
        game.legal_actions()
    )
    assert "+" in marks.values()
