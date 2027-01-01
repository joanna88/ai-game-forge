"""Treasure Hunt: looking for treasure on a partly explored map."""

from aigameforge.games.base import (
    Action,
    Difficulty,
    GameEnvironment,
    GameSpec,
    Observation,
    RenderState,
)
from aigameforge.games.grid import DIRECTIONS, Cell, distances, draw, heading, inside, move

VISION = 2
# Level: (map size, share of obstacles, number of coins, move limit)
_LEVELS: dict[Difficulty, tuple[int, float, int, int]] = {
    "easy": (6, 0.10, 2, 72),
    "medium": (8, 0.20, 3, 128),
    "hard": (10, 0.25, 4, 200),
}


class TreasureHunt(GameEnvironment):
    """The agent explores, avoids obstacles and seeks treasure in a limited number of moves.

    Only cells near the agent are uncovered. A shorter way to the treasure gives a better
    outcome.
    """

    spec = GameSpec(
        id="treasure_hunt",
        name="Treasure Hunt",
        players=1,
        rules_version="1",
        rules=(
            "Explore a square map and find the hidden treasure in as few moves as possible. "
            "Each action moves you one cell: up, down, left or right. You cannot enter obstacles "
            "or leave the map. You see cells up to 2 rows and 2 columns away and remember them. "
            "Coins give bonus points. Finding the treasure ends the game."
        ),
    )

    def _setup(self) -> None:
        """Draw a map on which the treasure can be reached but is not visible at once."""
        self._size, density, coins, self._limit = _LEVELS[self._config.difficulty]
        cells = [(r, c) for r in range(self._size) for c in range(self._size)]
        while True:
            shuffled = self._rng.sample(cells, len(cells))
            self._start = shuffled.pop()
            self._obstacles = frozenset(shuffled[: round(density * len(cells))])
            reach = distances(self._start, self._size, self._obstacles)
            # The treasure is far enough away not to be visible at once.
            hiding = [cell for cell in reach if reach[cell] >= self._size and not self._sees(cell)]
            others = [cell for cell in reach if cell != self._start]
            if hiding and len(others) > coins:
                break
        self._treasure = self._rng.choice(hiding)
        self._shortest = reach[self._treasure]
        others.remove(self._treasure)
        self._coins = set(self._rng.sample(others, coins))
        self._collected = 0
        self._path = [self._start]
        self._known: set[Cell] = set()
        self._look_around()

    def _sees(self, cell: Cell) -> bool:
        """Check whether a cell is visible from the starting point.

        Args:
            cell: Position as (row, column).

        Returns:
            `True` when no obstacle hides the cell.
        """
        return max(abs(cell[0] - self._start[0]), abs(cell[1] - self._start[1])) <= VISION

    def _look_around(self) -> None:
        """Add cells near the player to the explored map."""
        row, col = self._path[-1]
        span = range(-VISION, VISION + 1)
        around = ((row + r, col + c) for r in span for c in span)
        self._known.update(cell for cell in around if inside(cell, self._size))

    def _legal(self) -> tuple[Action, ...]:
        """Return directions that are not blocked.

        Returns:
            Identifiers of moves.
        """
        return tuple(d for d in DIRECTIONS if self._free(move(self._path[-1], d)))

    def _free(self, cell: Cell) -> bool:
        """Check whether a cell is on the board and has no obstacle.

        Args:
            cell: Position as (row, column).

        Returns:
            `True` when the player can enter it.
        """
        return inside(cell, self._size) and cell not in self._obstacles

    def _apply(self, action: Action) -> tuple[float, ...]:
        """Move the player, collect a coin and check the end of the game.

        Args:
            action: Identifier of the move.

        Returns:
            Reward: 1 for the treasure and 0.1 for a coin, minus 0.01 for the move.
        """
        position = move(self._path[-1], action)
        self._path.append(position)
        self._look_around()
        reward = -0.01
        if position in self._coins:
            self._coins.remove(position)
            self._collected += 1
            reward += 0.1
        moves = len(self._path) - 1
        if position == self._treasure:
            reward += 1.0
            outcome = 0.5 + 0.5 * self._shortest / moves
            self._finish((outcome,), (self._score(found=True),), "treasure")
        elif moves >= self._limit:
            self._finish((0.0,), (self._score(found=False),), "move_limit")
        return (reward,)

    def _score(self, *, found: bool) -> float:
        """Count points: 100 for the treasure and 10 for each coin, minus the number of moves.

        Args:
            found: Whether the treasure was found.

        Returns:
            Number of points, not below 0.
        """
        return float(max(0, 100 * found + 10 * self._collected - (len(self._path) - 1)))

    def _observe(self, player: int) -> Observation:
        """Describe only the explored part of the map.

        Args:
            player: Number of the player, from 0.

        Returns:
            The known map as data, text and a state key.
        """
        position = self._path[-1]
        obstacles = sorted(self._obstacles & self._known)
        coins = sorted(self._coins & self._known)
        treasure = self._treasure if self._treasure in self._known else None
        moves_left = self._limit - (len(self._path) - 1)

        symbols = dict.fromkeys(self._known, ".")
        symbols |= dict.fromkeys(obstacles, "#") | dict.fromkeys(coins, "C")
        symbols |= ({treasure: "T"} if treasure else {}) | {position: "A"}
        return Observation(
            player=player,
            data={
                "size": self._size,
                "position": list(position),
                "known": [list(cell) for cell in sorted(self._known)],
                "obstacles": [list(cell) for cell in obstacles],
                "coins": [list(cell) for cell in coins],
                "treasure": list(treasure) if treasure else None,
                "collected": self._collected,
                "moves_left": moves_left,
            },
            text=(
                f"You are at (row, column) {position}. Moves left: {moves_left}. "
                f"Coins collected: {self._collected}. Row 0 is at the top.\n"
                f"Treasure: {treasure or 'not seen yet'}.\n"
                "A you, T treasure, C coin, # obstacle, . free, ? unknown\n"
                f"{draw(self._size, symbols, default='?')}"
            ),
            state_key=self._key(position, treasure, coins),
        )

    def _key(self, position: Cell, treasure: Cell | None, coins: list[Cell]) -> str:
        """Describe the direction to the goal and the neighbouring cells.

        Marks: `#` blocked, `+` least visited so far, `-` visited more often. Without
        them an agent would keep walking in circles. Uses only the explored map.

        Args:
            position: Cell of the player.
            treasure: Cell of the treasure, or `None` when it has not been seen.
            coins: Known cells with coins.

        Returns:
            Text that is the same for similar situations.
        """

        def distance(cell: Cell) -> tuple[int, Cell]:
            """Measure the distance from the player, ignoring obstacles.

            Args:
                cell: Position as (row, column).

            Returns:
                Number of steps, then the cell itself, which decides when there is a tie.
            """
            return abs(cell[0] - position[0]) + abs(cell[1] - position[1]), cell

        size = self._size
        unknown = [(r, c) for r in range(size) for c in range(size) if (r, c) not in self._known]
        if treasure:
            goal, kind = treasure, "treasure"
        elif coins:
            goal, kind = min(coins, key=distance), "coin"
        else:  # no visible treasure means that an unexplored cell exists
            goal, kind = min(unknown, key=distance), "unknown"
        neighbours = [move(position, d) for d in DIRECTIONS]
        visits = [self._path.count(cell) for cell in neighbours]
        fewest = min(v for v, cell in zip(visits, neighbours, strict=True) if self._free(cell))
        exits = "".join(
            "#" if not self._free(cell) else "+" if count == fewest else "-"
            for cell, count in zip(neighbours, visits, strict=True)
        )
        return f"{kind}:{heading(position, goal)}|exits:{exits}"

    def _render(self) -> RenderState:
        """Return the whole map, also the part hidden from the player.

        Returns:
            Board elements that can be stored as JSON.
        """
        return {
            "size": self._size,
            "position": list(self._path[-1]),
            "path": [list(cell) for cell in self._path],
            "obstacles": [list(cell) for cell in sorted(self._obstacles)],
            "coins": [list(cell) for cell in sorted(self._coins)],
            "treasure": list(self._treasure),
            "known": [list(cell) for cell in sorted(self._known)],
            "collected": self._collected,
            "moves_left": self._limit - (len(self._path) - 1),
            "shortest_path": self._shortest,
        }

    def player_view(self, player: int) -> RenderState:
        """Return the state without the parts of the map the player has not seen.

        Args:
            player: Number of the player, from 0.

        Returns:
            Board elements that can be stored as JSON.
        """
        view = self.render_state()
        view["obstacles"] = [list(cell) for cell in sorted(self._obstacles & self._known)]
        view["coins"] = [list(cell) for cell in sorted(self._coins & self._known)]
        view["treasure"] = list(self._treasure) if self._treasure in self._known else None
        del view["shortest_path"]
        return view
