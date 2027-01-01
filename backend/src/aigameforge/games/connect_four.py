"""Connect Four on a 7x6 board."""

from aigameforge.games.base import Action, GameSpec
from aigameforge.games.grid import Cell
from aigameforge.games.line_game import EMPTY, LineGame


class ConnectFour(LineGame):
    """The first player with four discs in a line wins. A move is a column number, 0-6."""

    spec = GameSpec(
        id="connect_four",
        name="Connect Four",
        players=2,
        rules_version="1",
        rules=(
            "Connect Four on a board with 7 columns and 6 rows. Players alternate dropping a disc "
            "into a column; it falls to the lowest free cell. Four of your discs in a row, column "
            "or diagonal win. A full board is a draw. "
            "An action is the number of a column that is not full, 0 to 6."
        ),
    )
    rows, cols, needed = 6, 7, 4
    opening_moves = (0, 2, 4)

    def _legal(self) -> tuple[Action, ...]:
        """Return columns that are not full.

        Returns:
            Column numbers as text.
        """
        return tuple(str(col) for col in range(self.cols) if self._board[0][col] == EMPTY)

    def _cell(self, action: Action) -> Cell:
        """Return the lowest free cell of a column.

        Args:
            action: Identifier of the move.

        Returns:
            Position as (row, column).
        """
        col = int(action)
        return max(row for row in range(self.rows) if self._board[row][col] == EMPTY), col

    def _draw(self) -> str:
        """Draw the board for a language model.

        Returns:
            The board with column numbers.
        """
        rows = [" ".join("." if mark == EMPTY else "XO"[mark] for mark in r) for r in self._board]
        return "Board (top row first, column numbers below):\n" + "\n".join(
            [*rows, " ".join(map(str, range(self.cols)))]
        )

    def _key(self, player: int) -> str:
        """Describe winning and threatened columns and who owns the top disc of each column.

        The full board would have too many variants for an agent to meet one again.

        Args:
            player: Number of the player, from 0.

        Returns:
            Text that is the same for similar positions.
        """
        tops = ""
        for col in range(self.cols):
            marks = [row[col] for row in self._board if row[col] != EMPTY]
            tops += "." if not marks else "m" if marks[0] == player else "o"
        wins, threats = (
            "".join(a for a in self._legal() if self._line_through(self._cell(a), owner))
            for owner in (player, 1 - player)
        )
        return f"{tops}|win:{wins}|block:{threats}"
