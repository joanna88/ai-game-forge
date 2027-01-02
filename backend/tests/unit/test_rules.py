"""Fixed Rules scenarios."""

import pytest

from aigameforge.agents.fixed_rules import FixedRulesAgent
from aigameforge.core.errors import AppError
from aigameforge.games.base import Action, GameConfig, Observation
from aigameforge.games.registry import create_game


def choice(game_id: str, moves: str) -> tuple[Action, str]:
    """Return the rules' move and reason after the given opening."""
    game = create_game(game_id)
    game.reset(0, GameConfig(random_opening=False))
    for move in moves:
        game.step(move)
    observation = game.observe(game.current_player())
    decision = FixedRulesAgent(game_id).decide(observation, game.legal_actions())
    return decision.action, decision.reason


@pytest.mark.parametrize(
    ("game_id", "moves", "expected"),
    [
        ("tic_tac_toe", "", "4"),
        ("tic_tac_toe", "4", "0"),
        ("tic_tac_toe", "0314", "2"),  # winning beats blocking
        ("tic_tac_toe", "041", "2"),  # block
        ("connect_four", "", "3"),
        ("connect_four", "001122", "3"),  # win
        ("connect_four", "00112", "3"),  # block
    ],
)
def test_line_game_moves(game_id: str, moves: str, expected: Action) -> None:
    assert choice(game_id, moves)[0] == expected


def test_connect_four_avoids_setting_up_a_win() -> None:
    # The opponent (0) owns row 1 in columns 0-2, so a disc in column 3 at the bottom loses.
    board = [[-1] * 7 for _ in range(6)]
    board[4][0] = board[4][1] = board[4][2] = 0
    board[5][0] = board[5][2] = 1
    board[5][1] = 0
    legal = tuple("0123456")
    decision = FixedRulesAgent("connect_four").decide(
        Observation(1, {"board": board, "me": 1}, "", ""), legal
    )
    assert decision.action != "3"


def snake_choice(snake: list[list[int]], food: list[int], legal: tuple[Action, ...]) -> Action:
    """Return the rules' move on an 8x8 board without obstacles."""
    data = {"size": 8, "snake": snake, "food": food, "obstacles": []}
    return FixedRulesAgent("snake").decide(Observation(0, data, "", ""), legal).action


def test_snake_path_space_and_dead_end() -> None:
    assert snake_choice([[4, 4], [4, 3]], [4, 7], ("up", "down", "right")) == "right"
    # The food is walled off by the body: choose the larger region.
    wall = [[1, 1], [0, 1], [0, 2], [1, 2], [2, 2], [2, 1], [2, 0], [3, 0], [3, 1]]
    assert snake_choice(wall, [7, 7], ("up", "down", "left")) == "left"
    trapped = [[0, 0], [0, 1], [1, 1], [1, 0], [2, 0]]
    assert snake_choice(trapped, [7, 7], ("up", "down", "left")) == "up"


def test_treasure_hunt_priorities() -> None:
    known = [[r, c] for r in range(5) for c in range(5)]
    data: dict[str, object] = {
        "size": 8,
        "position": [2, 2],
        "known": known,
        "obstacles": [],
        "coins": [[2, 0]],
        "treasure": [0, 2],
    }
    agent = FixedRulesAgent("treasure_hunt")
    legal = ("up", "down", "left", "right")

    def pick(**changes: object) -> str:
        return agent.decide(Observation(0, data | changes, "", ""), legal).reason

    assert pick() == "Path to the treasure."
    assert pick(treasure=None) == "Nearby coin."
    assert pick(treasure=None, coins=[]) == "Exploring the map."


def test_unknown_game_is_refused() -> None:
    with pytest.raises(AppError, match="does not know this game"):
        FixedRulesAgent("chess")
