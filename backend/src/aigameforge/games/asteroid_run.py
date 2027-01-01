"""Asteroid Run: a spaceship that dodges or shoots what is in its way."""

from dataclasses import dataclass

from aigameforge.games.base import (
    Action,
    Difficulty,
    GameEnvironment,
    GameSpec,
    Observation,
    RenderState,
)
from aigameforge.games.grid import Cell, draw

SIZE = 8
MAX_SHOTS = 3
STEER = {"left": -1, "straight": 0, "right": 1, "shoot": 0}
_FREE_ROWS = 4


@dataclass(frozen=True, slots=True)
class _Level:
    """Rows to fly, density of obstacles, share of wrecks, barriers and recharging.

    Attributes:
        target: Number of rows to fly.
        density: Chance of an obstacle in a cell, from 0 to 1.
        wrecks: Share of obstacles that cannot be destroyed.
        barriers: Chance that a row is blocked completely, once the gun has recharged.
        recharge: Number of rows after which one shot is added.
    """

    target: int
    density: float
    wrecks: float
    barriers: float
    recharge: int


_LEVELS: dict[Difficulty, _Level] = {
    "easy": _Level(target=30, density=0.20, wrecks=0.3, barriers=0.10, recharge=6),
    "medium": _Level(target=45, density=0.30, wrecks=0.4, barriers=0.15, recharge=8),
    "hard": _Level(target=60, density=0.40, wrecks=0.5, barriers=0.25, recharge=10),
}


class AsteroidRun(GameEnvironment):
    """The ship stays in the bottom row and the whole field moves towards it.

    The course is drawn at the start and hides a way through. The way only needs shots at
    barriers, and between two barriers the gun always recharges, so every course can be
    finished.

    Asteroids can be destroyed with a shot, wrecks can only be avoided. The outcome is the share
    of the course that was flown.
    """

    spec = GameSpec(
        id="asteroid_run",
        name="Asteroid Run",
        players=1,
        rules_version="1",
        rules=(
            "You fly a spaceship in the bottom row of a square field. After each action everything "
            "else moves down one row. Actions: left and right move the ship one column, straight "
            "keeps the column, shoot keeps the column and destroys the nearest asteroid in it. "
            "A wreck cannot be destroyed and stops the shot. The number of shots is limited and "
            "recharges slowly. Entering a cell with an asteroid or a wreck ends the game. "
            "Fly as many rows as possible, up to the target."
        ),
    )

    def _setup(self) -> None:
        """Prepare the ship and draw the course."""
        self._level = _LEVELS[self._config.difficulty]
        self._column = SIZE // 2
        self._row = 0
        self._shots = MAX_SHOTS
        self._hit: Cell | None = None
        # Cells of the course: (row counted from the start, column).
        self._asteroids: set[Cell] = set()
        self._wrecks: set[Cell] = set()
        self._draw_course()

    def _draw_course(self) -> None:
        """Draw obstacles around a hidden way that changes by at most one column per row."""
        level, rng = self._level, self._rng
        way, last_barrier = self._column, 0
        for row in range(_FREE_ROWS, level.target + 1):
            barrier = row - last_barrier >= level.recharge and rng.random() < level.barriers
            if barrier:
                last_barrier = row
                self._asteroids.add((row, way))
            else:
                way = min(max(way + rng.choice((-1, 0, 1)), 0), SIZE - 1)
            for column in range(SIZE):
                if column != way and (barrier or rng.random() < level.density):
                    kind = self._wrecks if rng.random() < level.wrecks else self._asteroids
                    kind.add((row, column))

    def _legal(self) -> tuple[Action, ...]:
        """Return directions that stay on the board, and a shot when one is left.

        Returns:
            Identifiers of moves.
        """
        return tuple(
            action
            for action, step in STEER.items()
            if 0 <= self._column + step < SIZE and (action != "shoot" or self._shots > 0)
        )

    def _apply(self, action: Action) -> tuple[float, ...]:
        """Shoot or steer, then move one row forward.

        Args:
            action: Identifier of the move.

        Returns:
            Reward: 1 for reaching the target, -1 for a collision, otherwise 0.
        """
        self._hit = None
        if action == "shoot":
            self._shots -= 1
            self._shoot()
        self._column += STEER[action]
        self._row += 1
        place = (self._row, self._column)
        if place in self._asteroids or place in self._wrecks:
            self._end(self._row - 1, "collision")
            return (-1.0,)
        if self._row == self._level.target:
            self._end(self._row, "target")
            return (1.0,)
        if self._row % self._level.recharge == 0:
            self._shots = min(self._shots + 1, MAX_SHOTS)
        return (0.0,)

    def _shoot(self) -> None:
        """Destroy the nearest visible asteroid ahead, unless a wreck is in the way."""
        for ahead in range(1, SIZE):
            cell = (self._row + ahead, self._column)
            if cell in self._wrecks:
                return
            if cell in self._asteroids:
                self._asteroids.remove(cell)
                self._hit = (SIZE - 1 - ahead, self._column)
                return

    def _end(self, passed: int, reason: str) -> None:
        """End the game with an outcome equal to the completed part of the course.

        Args:
            passed: Number of rows passed safely.
            reason: Why the game ended.
        """
        self._finish((passed / self._level.target,), (float(passed),), reason)

    def _visible(self, cells: set[Cell]) -> list[Cell]:
        """Return cells of the course as (row, column) on the board.

        Args:
            cells: Cells of the course, with rows counted from the start.

        Returns:
            Visible cells, with row 0 at the top.
        """
        return sorted(
            (SIZE - 1 - (row - self._row), column)
            for row, column in cells
            if 0 <= row - self._row < SIZE
        )

    def _recharge_in(self) -> int:
        """Return the number of rows to the next shot.

        Returns:
            Number of rows, at least 1.
        """
        return self._level.recharge - self._row % self._level.recharge

    def _lane(self, step: int) -> str:
        """Describe a neighbouring column: `|` outside, else what comes first and how soon.

        Args:
            step: -1 for the column on the left, 0 for the current one, 1 for the one on the right.

        Returns:
            The mark and, when something is there, the number of rows to it.
        """
        column = self._column + step
        if not 0 <= column < SIZE:
            return "|"
        for ahead in (1, 2, 3):
            cell = (self._row + ahead, column)
            if cell in self._wrecks:
                return f"{ahead}w"
            if cell in self._asteroids:
                return f"{ahead}a"
        return "-"

    def _observe(self, player: int) -> Observation:
        """Describe the visible part of the course.

        Args:
            player: Number of the player, from 0.

        Returns:
            The board as data, text and a state key.
        """
        asteroids, wrecks = self._visible(self._asteroids), self._visible(self._wrecks)
        symbols = dict.fromkeys(asteroids, "o") | dict.fromkeys(wrecks, "#")
        ship = (SIZE - 1, self._column)
        lanes = ",".join(self._lane(step) for step in (-1, 0, 1))
        return Observation(
            player=player,
            data=self._render(),
            text=(
                f"Row {self._row} of {self._level.target}. Shots {self._shots} of {MAX_SHOTS}, "
                f"next one in {self._recharge_in()} rows.\n"
                f"Ship (row, column): {ship}. Row 0 is at the top. "
                "Obstacles come down one row after each action.\n"
                f"A ship, o asteroid, # wreck, . free\n{draw(SIZE, symbols | {ship: 'A'})}"
            ),
            state_key=f"lanes:{lanes}|shots:{min(self._shots, 2)}",
        )

    def _render(self) -> RenderState:
        """Return the visible part of the course with counters.

        Returns:
            Board elements that can be stored as JSON.
        """
        return {
            "size": SIZE,
            "ship": [SIZE - 1, self._column],
            "asteroids": [list(cell) for cell in self._visible(self._asteroids)],
            "wrecks": [list(cell) for cell in self._visible(self._wrecks)],
            "hit": list(self._hit) if self._hit else None,
            "row": self._row,
            "target": self._level.target,
            "shots": self._shots,
            "max_shots": MAX_SHOTS,
            "recharge_in": self._recharge_in(),
        }
