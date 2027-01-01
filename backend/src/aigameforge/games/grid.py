"""Helpers for grid games. A cell is a (row, column) pair."""

from collections import deque
from collections.abc import Container
from functools import lru_cache

type Cell = tuple[int, int]

DIRECTIONS: dict[str, Cell] = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}


def move(cell: Cell, direction: str) -> Cell:
    """Return the neighbouring cell in the given direction, possibly off the board.

    Args:
        cell: Position as (row, column).
        direction: One of `DIRECTIONS`.

    Returns:
        Position as (row, column).
    """
    row, col = DIRECTIONS[direction]
    return cell[0] + row, cell[1] + col


def inside(cell: Cell, size: int) -> bool:
    """Check whether a cell lies on a square board.

    Args:
        cell: Position as (row, column).
        size: Number of rows and columns of the board.

    Returns:
        `True` for a cell on the board.
    """
    return 0 <= cell[0] < size and 0 <= cell[1] < size


@lru_cache(maxsize=32)
def _neighbours(size: int) -> dict[Cell, tuple[Cell, ...]]:
    """Return the neighbours of every cell, so that path finding need not compute them.

    Args:
        size: Number of rows and columns of the board.

    Returns:
        Adjacent cells of every cell.
    """
    return {
        (row, col): tuple(
            near for near in (move((row, col), d) for d in DIRECTIONS) if inside(near, size)
        )
        for row in range(size)
        for col in range(size)
    }


def distances(start: Cell, size: int, blocked: Container[Cell]) -> dict[Cell, int]:
    """Return the shortest distances from `start` to every reachable cell.

    Args:
        start: Cell from which distances are measured.
        size: Number of rows and columns of the board.
        blocked: Cells that cannot be entered.

    Returns:
        Number of steps by cell. Cells that cannot be reached are missing.
    """
    neighbours = _neighbours(size)
    found = {start: 0}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        steps = found[cell] + 1
        for following in neighbours[cell]:
            if following not in found and following not in blocked:
                found[following] = steps
                queue.append(following)
    return found


def heading(origin: Cell, target: Cell) -> str:
    """Describe the direction to a target with axis signs, e.g. `-+` is up and right.

    Args:
        origin: Cell from which the direction is measured.
        target: Cell to which the direction leads.

    Returns:
        The signs of the row and the column distance.
    """
    return "".join("0+-"[(b > a) - (b < a)] for a, b in zip(origin, target, strict=True))


def draw(size: int, symbols: dict[Cell, str], default: str = ".") -> str:
    """Draw the board as text, with row and column numbers.

    Args:
        size: Number of rows and columns of the board.
        symbols: Marks to draw, by cell.
        default: Mark of a cell without a symbol.

    Returns:
        One line per row, after a line with column numbers.
    """
    lines = ["   " + " ".join(f"{col:>2}" for col in range(size))]
    for row in range(size):
        cells = " ".join(f"{symbols.get((row, col), default):>2}" for col in range(size))
        lines.append(f"{row:>2} {cells}")
    return "\n".join(lines)
