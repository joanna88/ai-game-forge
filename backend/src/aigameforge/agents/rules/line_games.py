"""Rules for Tic Tac Toe and Connect Four."""

from collections.abc import Callable
from typing import Any

from aigameforge.games.base import Action, Observation
from aigameforge.games.connect_four import ConnectFour
from aigameforge.games.line_game import EMPTY, LineGame
from aigameforge.games.tic_tac_toe import TicTacToe

type Board = list[list[int]]
type Place = Callable[[Board, Action], tuple[int, int]]


def _completes_line(board: Board, cell: tuple[int, int], player: int, needed: int) -> bool:
    """Check whether the player's mark on `cell` would win.

    Args:
        board: Marks of both players, by row and column.
        cell: Cell where the mark would be placed.
        player: Number of the player, from 0.
        needed: Number of marks in a winning line.

    Returns:
        `True` when the mark would complete a line of the needed length.
    """
    rows, cols = len(board), len(board[0])
    for row_step, col_step in ((0, 1), (1, 0), (1, 1), (1, -1)):
        count = 1
        for sign in (1, -1):
            row, col = cell[0] + sign * row_step, cell[1] + sign * col_step
            while 0 <= row < rows and 0 <= col < cols and board[row][col] == player:
                count += 1
                row, col = row + sign * row_step, col + sign * col_step
        if count >= needed:
            return True
    return False


def _win_or_block(
    observation: Observation, legal: tuple[Action, ...], place: Place, game: type[LineGame]
) -> tuple[Action, str] | None:
    """Look for an immediate win, then for a threat to block.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.
        place: Function that tells where a mark lands after a move.
        game: Class of the game, which knows the length of a winning line.

    Returns:
        The move and a short reason, or `None` when nothing is urgent.
    """
    data: Any = observation.data
    board, me = data["board"], data["me"]
    for player, reason in ((me, "Winning move."), (1 - me, "Blocks the opponent.")):
        for action in legal:
            if _completes_line(board, place(board, action), player, game.needed):
                return action, reason
    return None


def tic_tac_toe(observation: Observation, legal: tuple[Action, ...]) -> tuple[Action, str]:
    """Win, block, take the centre, a corner, any cell.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.

    Returns:
        The chosen move and a short reason.
    """

    def place(_board: Board, action: Action) -> tuple[int, int]:
        """Convert the number of a cell to its position.

        Args:
            _board: Not used; the position depends only on the move.
            action: Identifier of the move.

        Returns:
            Position as (row, column).
        """
        return divmod(int(action), 3)

    urgent = _win_or_block(observation, legal, place, TicTacToe)
    if urgent:
        return urgent
    for cells, reason in (("4", "Centre of the board."), ("0268", "Free corner.")):
        for action in cells:
            if action in legal:
                return action, reason
    return legal[0], "First free cell."


def connect_four(observation: Observation, legal: tuple[Action, ...]) -> tuple[Action, str]:
    """Win, block, do not set up a win for the opponent, prefer central columns.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.

    Returns:
        The chosen move and a short reason.
    """

    def place(board: Board, action: Action) -> tuple[int, int]:
        """Return the lowest free cell of a column.

        Args:
            board: Marks of both players, by row and column.
            action: Identifier of the move.

        Returns:
            Position as (row, column).
        """
        col = int(action)
        return max(row for row in range(len(board)) if board[row][col] == EMPTY), col

    urgent = _win_or_block(observation, legal, place, ConnectFour)
    if urgent:
        return urgent
    data: Any = observation.data
    board, me = data["board"], data["me"]

    def gives_win(action: Action) -> bool:
        """Check whether a move lets the opponent win with a disc placed on top of it.

        Args:
            action: Identifier of the move.

        Returns:
            `True` when the move should be avoided.
        """
        row, col = place(board, action)
        return row > 0 and _completes_line(board, (row - 1, col), 1 - me, ConnectFour.needed)

    by_center = sorted(legal, key=lambda action: abs(int(action) - 3))
    for action in by_center:
        if not gives_win(action):
            return action, "Safe column closest to the centre."
    return by_center[0], "Every move is risky."
