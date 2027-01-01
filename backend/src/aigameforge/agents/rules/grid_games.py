"""Rules for Snake and Treasure Hunt."""

from collections.abc import Container, Iterable
from typing import Any

from aigameforge.games.base import Action, Observation
from aigameforge.games.grid import DIRECTIONS, Cell, distances, inside, move

NEARBY_COIN = 3


def _cells(items: Iterable[Iterable[int]]) -> list[Cell]:
    """Convert positions from JSON lists to tuples.

    Args:
        items: Positions as pairs of numbers.

    Returns:
        Cells as (row, column).
    """
    return [(row, col) for row, col in items]


def _step_towards(
    start: Cell, goal: Cell, size: int, blocked: Container[Cell], legal: tuple[Action, ...]
) -> Action | None:
    """Return the first move of the shortest path, or `None` when there is no path.

    Args:
        start: Cell from which distances are measured.
        goal: Cell to reach.
        size: Number of rows and columns of the board.
        blocked: Cells that cannot be entered.
        legal: Moves allowed now.

    Returns:
        The move, or `None` when the goal cannot be reached.
    """
    remaining = distances(goal, size, blocked)
    options = [a for a in legal if move(start, a) in remaining]
    return min(options, key=lambda a: remaining[move(start, a)], default=None)


def snake(observation: Observation, legal: tuple[Action, ...]) -> tuple[Action, str]:
    """Take the shortest path to the food, or go where there is most space.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.

    Returns:
        The chosen move and a short reason.
    """
    data: Any = observation.data
    size = data["size"]
    body = _cells(data["snake"])
    blocked = set(_cells(data["obstacles"])) | set(body[:-1])
    safe = tuple(
        a for a in legal if inside(move(body[0], a), size) and move(body[0], a) not in blocked
    )
    if not safe:
        return legal[0], "No safe move."
    row, col = data["food"]
    action = _step_towards(body[0], (row, col), size, blocked, safe)
    if action:
        return action, "Shortest path to the food."
    space = {a: len(distances(move(body[0], a), size, blocked)) for a in safe}
    return max(safe, key=space.__getitem__), "No path to the food, most space."


def treasure_hunt(observation: Observation, legal: tuple[Action, ...]) -> tuple[Action, str]:
    """Go to the visible treasure, a nearby coin or the edge of the explored area.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.

    Returns:
        The chosen move and a short reason.
    """
    data: Any = observation.data
    size = data["size"]
    known = set(_cells(data["known"])) - set(_cells(data["obstacles"]))
    seen = set(_cells(data["known"]))
    blocked = {(r, c) for r in range(size) for c in range(size)} - known
    (position,) = _cells([data["position"]])
    reach = distances(position, size, blocked)

    goals: list[tuple[Iterable[Cell], str]] = [
        (_cells([data["treasure"]] if data["treasure"] else []), "Path to the treasure."),
        (
            [c for c in _cells(data["coins"]) if reach.get(c, size**2) <= NEARBY_COIN],
            "Nearby coin.",
        ),
        (
            [
                cell
                for cell in reach
                if any(
                    inside(near, size) and near not in seen
                    for near in (move(cell, d) for d in DIRECTIONS)
                )
            ],
            "Exploring the map.",
        ),
    ]
    for cells, reason in goals:
        reachable = [cell for cell in cells if cell in reach]
        if reachable:
            goal = min(reachable, key=lambda cell: (reach[cell], cell))
            action = _step_towards(position, goal, size, blocked, legal)
            if action:
                return action, reason
    return legal[0], "No better plan."
