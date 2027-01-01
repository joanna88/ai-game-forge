"""Tic Tac Toe on a 3x3 board."""

from aigameforge.games.base import Action, GameSpec
from aigameforge.games.grid import Cell
from aigameforge.games.line_game import EMPTY, LineGame


class TicTacToe(LineGame):
    """The first player with three marks in a line wins. A move is a cell number, 0-8."""

    spec = GameSpec(
        id="tic_tac_toe",
        name="Tic Tac Toe",
        players=2,
        rules_version="1",
        rules=(
            "Tic-tac-toe on a 3x3 board. Players alternate placing their mark on a free cell. "
            "Three of your marks in a row, column or diagonal win. A full board is a draw. "
            "An action is the number of a free cell, 0 to 8."
        ),
    )
    rows = cols = needed = 3
    opening_moves = (0, 1, 2)

    def _legal(self) -> tuple[Action, ...]:
        """Return free cells.

        Returns:
            Cell numbers as text, from 0 to 8.
        """
        cells = [mark for row in self._board for mark in row]
        return tuple(str(i) for i, mark in enumerate(cells) if mark == EMPTY)

    def _cell(self, action: Action) -> Cell:
        """Convert the number of a cell to its position.

        Args:
            action: Identifier of the move.

        Returns:
            Position as (row, column).
        """
        return divmod(int(action), 3)

    def _draw(self) -> str:
        """Draw the board for a language model.

        Returns:
            The board with numbers in free cells.
        """
        rows = [
            " | ".join(
                str(3 * r + c) if mark == EMPTY else "XO"[mark] for c, mark in enumerate(row)
            )
            for r, row in enumerate(self._board)
        ]
        return "Board (a number marks a free cell):\n" + "\n".join(rows)

    def _key(self, player: int) -> str:
        """Describe the whole board; it is small enough for an agent to meet it again.

        Args:
            player: Number of the player, from 0.

        Returns:
            Nine characters: `m` for the player's mark, `o` for the opponent's, `.` for a free cell.
        """
        symbols = {EMPTY: ".", player: "m", 1 - player: "o"}
        return "".join(symbols[mark] for row in self._board for mark in row)
