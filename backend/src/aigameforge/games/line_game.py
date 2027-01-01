"""Shared part of games won by a line of identical marks."""

from abc import abstractmethod
from typing import ClassVar

from aigameforge.games.base import Action, GameEnvironment, Observation, RenderState
from aigameforge.games.grid import Cell

EMPTY = -1


class LineGame(GameEnvironment):
    """Two-player line game. Player 0 starts unless the opening changed the turn.

    Base of Tic Tac Toe and Connect Four. They differ in the size of the board and in where a
    mark lands.

    Attributes:
        rows: Number of rows.
        cols: Number of columns.
        needed: Number of marks in a winning line.
        opening_moves: Possible numbers of random moves at the start.
    """

    rows: ClassVar[int]
    cols: ClassVar[int]
    needed: ClassVar[int]
    opening_moves: ClassVar[tuple[int, ...]]

    def current_player(self) -> int:
        """Return the number of the player to move.

        Returns:
            0 or 1.
        """
        self._require_started()
        return self._turn

    def _setup(self) -> None:
        """Clear the board and, if the settings ask for it, play a few random moves."""
        self._board = [[EMPTY] * self.cols for _ in range(self.rows)]
        self._turn = 0
        self._line: list[Cell] = []
        opening = self._rng.choice(self.opening_moves) if self._config.random_opening else 0
        for _ in range(opening):
            self._place(self._cell(self._rng.choice(self._legal())))

    def _apply(self, action: Action) -> tuple[float, ...]:
        """Place a mark and check whether it ends the game.

        Args:
            action: Identifier of the move.

        Returns:
            Rewards: 1 for the winner and -1 for the loser, otherwise 0.
        """
        player = self._turn
        cell = self._cell(action)
        self._place(cell)
        self._line = self._line_through(cell, player)
        if self._line:
            won = (1.0, 0.0) if player == 0 else (0.0, 1.0)
            self._finish(won, won, "win")
            return (1.0, -1.0) if player == 0 else (-1.0, 1.0)
        if not self._legal():
            self._finish((0.5, 0.5), (0.5, 0.5), "draw")
        return (0.0, 0.0)

    def _place(self, cell: Cell) -> None:
        """Put the mark of the current player on the board and pass the turn.

        Args:
            cell: Position as (row, column).
        """
        self._board[cell[0]][cell[1]] = self._turn
        self._turn = 1 - self._turn

    def _line_through(self, cell: Cell, player: int) -> list[Cell]:
        """Return the winning line through a cell, if there is one.

        Args:
            cell: Position as (row, column).
            player: Number of the player, from 0.

        Returns:
            Cells of the line; empty when there is none.
        """
        for row_step, col_step in ((0, 1), (1, 0), (1, 1), (1, -1)):
            line = [cell]
            for sign in (1, -1):
                row, col = cell[0] + sign * row_step, cell[1] + sign * col_step
                while (
                    0 <= row < self.rows
                    and 0 <= col < self.cols
                    and self._board[row][col] == player
                ):
                    line.append((row, col))
                    row, col = row + sign * row_step, col + sign * col_step
            if len(line) >= self.needed:
                return sorted(line)
        return []

    def _observe(self, player: int) -> Observation:
        """Describe the whole board from the player's point of view.

        Args:
            player: Number of the player, from 0.

        Returns:
            The board as data, text and a state key.
        """
        return Observation(
            player=player,
            data={"board": [row[:] for row in self._board], "me": player},
            text=f"You play {'XO'[player]}. Your opponent plays {'OX'[player]}.\n{self._draw()}",
            state_key=self._key(player),
        )

    def _render(self) -> RenderState:
        """Return the board and the winning line.

        Returns:
            Board elements that can be stored as JSON.
        """
        return {
            "board": [row[:] for row in self._board],
            "winning_line": [list(cell) for cell in self._line],
        }

    @abstractmethod
    def _cell(self, action: Action) -> Cell:
        """Return the cell where the mark lands after a legal move.

        Args:
            action: Identifier of the move.

        Returns:
            Position as (row, column).
        """

    @abstractmethod
    def _draw(self) -> str:
        """Draw the board for a language model.

        Returns:
            The board as text.
        """

    @abstractmethod
    def _key(self, player: int) -> str:
        """Return the state key from the player's point of view.

        Learning agents use the key to recognise a situation they have met before.

        Args:
            player: Number of the player, from 0.

        Returns:
            Text that is the same for similar positions.
        """
