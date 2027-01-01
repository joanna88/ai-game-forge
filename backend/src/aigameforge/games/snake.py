"""Turn-based Snake."""

from aigameforge.games.base import (
    Action,
    Difficulty,
    GameEnvironment,
    GameSpec,
    Observation,
    RenderState,
)
from aigameforge.games.grid import DIRECTIONS, Cell, distances, draw, heading, inside, move

_OPPOSITE = {"up": "down", "down": "up", "left": "right", "right": "left"}
# Level: (board size, number of obstacles, target)
_LEVELS: dict[Difficulty, tuple[int, int, int]] = {
    "easy": (8, 0, 10),
    "medium": (10, 0, 15),
    "hard": (12, 8, 20),
}


class Snake(GameEnvironment):
    """The snake eats food and grows. A collision is a legal but losing move.

    The game also ends when the snake moves too long without eating. The outcome is the share of
    the target that was eaten.
    """

    spec = GameSpec(
        id="snake",
        name="Snake",
        players=1,
        rules_version="1",
        rules=(
            "Snake on a square grid. Each action moves the head one cell: up, down, left or right. "
            "Eating food scores a point and makes the snake longer. Hitting a wall, an obstacle "
            "or your own body ends the game. Reversing direction is not allowed. "
            "Reach the target score; do not wander too long without eating."
        ),
    )

    def _setup(self) -> None:
        """Prepare the snake, the obstacles and the first food."""
        self._size, obstacles, self._target = _LEVELS[self._config.difficulty]
        middle = self._size // 2
        self._body: list[Cell] = [(middle, middle - i) for i in range(3)]
        self._direction = "right"
        self._obstacles = self._place_obstacles(obstacles)
        self._score = 0
        self._hungry_moves = 0
        self._food = self._place_food()

    def _place_obstacles(self, count: int) -> frozenset[Cell]:
        """Draw obstacles that neither split the board nor create dead ends.

        Args:
            count: Number of obstacles.

        Returns:
            The blocked cells.
        """
        cells = [(r, c) for r in range(self._size) for c in range(self._size)]
        row = self._size // 2
        candidates = [cell for cell in cells if cell[0] != row]
        while True:
            blocked = frozenset(self._rng.sample(candidates, count))
            free = [cell for cell in cells if cell not in blocked]
            reachable = distances(self._body[0], self._size, blocked)
            exits = (sum(move(cell, d) in reachable for d in DIRECTIONS) for cell in free)
            if len(reachable) == len(free) and min(exits) >= 2:
                return blocked

    def _place_food(self) -> Cell:
        """Draw a free cell for the food.

        Returns:
            Position as (row, column).
        """
        taken = self._obstacles.union(self._body)
        size = self._size
        return self._rng.choice(
            [(r, c) for r in range(size) for c in range(size) if (r, c) not in taken]
        )

    def _legal(self) -> tuple[Action, ...]:
        """Return all directions except turning straight back.

        Returns:
            Identifiers of moves.
        """
        return tuple(d for d in DIRECTIONS if d != _OPPOSITE[self._direction])

    def _deadly(self, cell: Cell) -> bool:
        """Check for a collision. The tail is safe because it moves in the same turn.

        Args:
            cell: Position as (row, column).

        Returns:
            `True` when moving the head there ends the game.
        """
        return not inside(cell, self._size) or cell in self._obstacles or cell in self._body[:-1]

    def _apply(self, action: Action) -> tuple[float, ...]:
        """Move the snake by one cell.

        Args:
            action: Identifier of the move.

        Returns:
            Reward: 1 for food, -1 for a collision, otherwise 0.
        """
        self._direction = action
        head = move(self._body[0], action)
        if self._deadly(head):
            self._end("collision")
            return (-1.0,)
        self._body.insert(0, head)
        if head != self._food:
            self._body.pop()
            self._hungry_moves += 1
            if self._hungry_moves >= 2 * self._size**2:
                self._end("stalled")
            return (0.0,)
        self._score += 1
        self._hungry_moves = 0
        if self._score == self._target:
            self._end("target")
        else:
            self._food = self._place_food()
        return (1.0,)

    def _end(self, reason: str) -> None:
        """End the game with an outcome equal to the reached part of the target.

        Args:
            reason: Why the game ended.
        """
        self._finish((self._score / self._target,), (float(self._score),), reason)

    def _observe(self, player: int) -> Observation:
        """Describe the whole board.

        Args:
            player: Number of the player, from 0.

        Returns:
            The board as data, text and a state key.
        """
        head = self._body[0]
        symbols = dict.fromkeys(self._obstacles, "#")
        symbols |= dict.fromkeys(self._body, "o")
        symbols |= {self._food: "F", head: "H"}
        danger = "".join(str(int(self._deadly(move(head, d)))) for d in DIRECTIONS)
        return Observation(
            player=player,
            data=self._render(),
            text=(
                f"Score {self._score} of {self._target}. Moving {self._direction}.\n"
                f"Head (row, column): {head}. Food: {self._food}. Row 0 is at the top.\n"
                f"H head, o body, F food, # obstacle, . free\n{draw(self._size, symbols)}"
            ),
            state_key=f"food:{heading(head, self._food)}|danger:{danger}",
        )

    def _render(self) -> RenderState:
        """Return the board with counters.

        Returns:
            Board elements that can be stored as JSON.
        """
        return {
            "size": self._size,
            "snake": [list(cell) for cell in self._body],
            "food": list(self._food),
            "obstacles": [list(cell) for cell in sorted(self._obstacles)],
            "direction": self._direction,
            "score": self._score,
            "target": self._target,
            "moves_without_food": self._hungry_moves,
        }
