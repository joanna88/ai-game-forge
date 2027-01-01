"""Tic Tac Toe and Connect Four scenarios."""

from random import Random
from typing import Any

import pytest

from aigameforge.games.base import GameConfig, GameResult
from aigameforge.games.connect_four import ConnectFour
from aigameforge.games.line_game import EMPTY, LineGame
from aigameforge.games.tic_tac_toe import TicTacToe

NO_OPENING = GameConfig(random_opening=False)


def play(game: LineGame, actions: str) -> GameResult | None:
    """Play the given moves from an empty board."""
    game.reset(0, NO_OPENING)
    for action in actions:
        game.step(action)
    return game.result()


def lines_on(board: list[list[int]], needed: int, player: int) -> bool:
    """Look for a line independently of the game, checking every cell and direction."""
    rows, cols = len(board), len(board[0])
    return any(
        all(
            0 <= r + i * dr < rows
            and 0 <= c + i * dc < cols
            and board[r + i * dr][c + i * dc] == player
            for i in range(needed)
        )
        for r in range(rows)
        for c in range(cols)
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1))
    )


@pytest.mark.parametrize(
    "actions",
    [
        "03142",  # rows
        "30415",
        "60718",
        "01326",  # columns
        "10427",
        "20518",
        "01428",  # diagonals
        "20416",
    ],
)
def test_tic_tac_toe_every_winning_line(actions: str) -> None:
    game = TicTacToe()
    result = play(game, actions)
    assert result is not None
    assert (result.reason, result.outcomes, result.moves) == ("win", (1.0, 0.0), 5)
    expected = [list(divmod(int(cell), 3)) for cell in sorted(actions[::2])]
    assert game.render_state()["winning_line"] == expected


def test_tic_tac_toe_loss_and_draw() -> None:
    lost = play(TicTacToe(), "031485")
    assert lost is not None
    assert lost.outcomes == (0.0, 1.0)

    draw = play(TicTacToe(), "012435768")
    assert draw is not None
    assert (draw.reason, draw.outcomes) == ("draw", (0.5, 0.5))


def test_win_on_last_free_cell_is_not_a_draw() -> None:
    result = play(TicTacToe(), "031457682")
    assert result is not None
    assert (result.reason, result.moves) == ("win", 9)


@pytest.mark.parametrize(
    ("actions", "outcomes"),
    [
        ("0011223", (1.0, 0.0)),  # horizontal
        ("0101010", (1.0, 0.0)),  # vertical
        ("01123223633", (1.0, 0.0)),  # rising diagonal
        ("65543443033", (1.0, 0.0)),  # falling diagonal
        ("21316161", (0.0, 1.0)),  # the second player wins
        ("001122", None),  # three in a line are not enough
    ],
)
def test_connect_four_scenarios(actions: str, outcomes: tuple[float, float] | None) -> None:
    result = play(ConnectFour(), actions)
    assert (result.outcomes if result else None) == outcomes


def test_connect_four_gravity_and_full_column() -> None:
    game = ConnectFour()
    play(game, "000000")
    board: Any = game.render_state()["board"]
    assert [row[0] for row in board] == [1, 0, 1, 0, 1, 0]
    assert game.legal_actions() == ("1", "2", "3", "4", "5", "6")


@pytest.mark.parametrize(("game_type", "count"), [(TicTacToe, 1500), (ConnectFour, 300)])
def test_results_match_independent_checker(game_type: type[LineGame], count: int) -> None:
    reasons = set()
    for seed in range(count):
        game = game_type()
        game.reset(seed)
        rng = Random(seed)
        while game.result() is None:
            data: Any = game.observe(0).data["board"]
            assert not any(lines_on(data, game.needed, p) for p in (0, 1))
            game.step(rng.choice(game.legal_actions()))
        result = game.result()
        assert result is not None
        final: Any = game.observe(0).data["board"]
        wins = tuple(float(lines_on(final, game.needed, p)) for p in (0, 1))
        full = all(mark != EMPTY for row in final for mark in row)
        assert result.outcomes == (wins if any(wins) else (0.5, 0.5))
        assert any(wins) or full
        reasons.add(result.reason)
    assert "win" in reasons


def test_connect_four_draw() -> None:
    game = ConnectFour()
    for seed in range(5000):
        game.reset(seed)
        rng = Random(seed)
        while game.result() is None:
            game.step(rng.choice(game.legal_actions()))
        result = game.result()
        if result and result.reason == "draw":
            assert result.outcomes == (0.5, 0.5)
            return
    pytest.fail("no draw found")


@pytest.mark.parametrize(
    ("game_type", "allowed"), [(TicTacToe, {0, 1, 2}), (ConnectFour, {0, 2, 4})]
)
def test_random_opening(game_type: type[LineGame], allowed: set[int]) -> None:
    game = game_type()
    seen = set()
    for seed in range(100):
        game.reset(seed)
        board: Any = game.render_state()["board"]
        placed = sum(mark != EMPTY for row in board for mark in row)
        assert game.current_player() == placed % 2
        assert game.render_state()["moves"] == 0
        seen.add(placed)
    assert seen == allowed


def test_state_key_uses_player_perspective() -> None:
    game = TicTacToe()
    play(game, "04")
    assert game.observe(0).state_key == "m...o...."
    assert game.observe(1).state_key == "o...m...."

    four = ConnectFour()
    play(four, "001122")
    assert four.observe(0).state_key == "ooo....|win:3|block:"
    assert four.observe(1).state_key == "mmm....|win:|block:3"


def test_text_for_model() -> None:
    game = TicTacToe()
    play(game, "04")
    assert "You play X" in game.observe(0).text
    assert "X | 1 | 2\n3 | O | 5\n6 | 7 | 8" in game.observe(0).text
