"""Snake scenarios."""

import pytest

from aigameforge.games.base import Difficulty, GameConfig
from aigameforge.games.grid import DIRECTIONS, distances, inside, move
from aigameforge.games.snake import Snake


@pytest.fixture
def game() -> Snake:
    """Easy game: head at (4, 4), body to the left, food away from the route."""
    snake = Snake()
    snake.reset(0)
    snake._food = (0, 0)
    return snake


def test_start_and_no_reversing(game: Snake) -> None:
    assert game.render_state()["snake"] == [[4, 4], [4, 3], [4, 2]]
    assert game.legal_actions() == ("up", "down", "right")


def test_wall_ends_game(game: Snake) -> None:
    rewards = [game.step("right").rewards for _ in range(4)]
    result = game.result()
    assert rewards == [(0.0,)] * 3 + [(-1.0,)]
    assert result is not None
    assert (result.reason, result.outcomes, result.scores) == ("collision", (0.0,), (0.0,))


def test_food_grows_snake(game: Snake) -> None:
    game._food = (4, 5)
    assert game.step("right").rewards == (1.0,)
    state = game.render_state()
    assert state["snake"] == [[4, 5], [4, 4], [4, 3], [4, 2]]
    assert state["score"] == 1
    assert state["food"] not in ([4, 5], [4, 4], [4, 3], [4, 2])


def test_body_collision_but_tail_is_safe(game: Snake) -> None:
    square = [(4, 4), (4, 3), (5, 3), (5, 4)]
    game._body = list(square)
    assert game.observe(0).state_key.endswith("danger:0010")
    assert not game.step("down").finished  # entering the cell the tail is leaving

    game.reset(0)
    game._food = (0, 0)
    game._body = [*square, (6, 4)]
    assert game.step("down").finished


def test_target_ends_with_full_outcome(game: Snake) -> None:
    game._score = 9
    game._food = (4, 5)
    assert game.step("right").finished
    result = game.result()
    assert result is not None
    assert (result.reason, result.outcomes, result.scores) == ("target", (1.0,), (10.0,))


def test_wandering_is_limited(game: Snake) -> None:
    circle = ["up", "left", "down", "right"]
    moves = 0
    while game.result() is None:
        game.step(circle[moves % 4])
        moves += 1
    result = game.result()
    assert result is not None
    assert (result.reason, moves) == ("stalled", 128)


@pytest.mark.parametrize(("level", "count"), [("easy", 0), ("medium", 0), ("hard", 8)])
def test_obstacles_leave_no_traps(level: Difficulty, count: int) -> None:
    game = Snake()
    for seed in range(200):
        game.reset(seed, GameConfig(difficulty=level))
        blocked = game._obstacles
        assert len(blocked) == count
        reachable = distances((game._size // 2,) * 2, game._size, blocked)
        assert len(reachable) == game._size**2 - count
        for cell in reachable:
            exits = [move(cell, d) for d in DIRECTIONS]
            assert sum(inside(e, game._size) and e not in blocked for e in exits) >= 2
