"""Rules for Asteroid Run."""

from functools import cache
from typing import Any

from aigameforge.games.asteroid_run import STEER
from aigameforge.games.base import Action, Observation

# How good a plan is: rows survived, shots left, closeness to the middle.
type _Value = tuple[int, int, int]
_NOUNS = {"asteroid": "an asteroid", "wreck": "a wreck"}


def describe_moves(observation: Observation, legal: tuple[Action, ...]) -> tuple[str, ...]:
    """Say what every move leads to, without judging which one is the best.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.

    Returns:
        One line for every move.
    """
    data: Any = observation.data
    bottom, start = data["ship"]
    kinds = {(bottom - row, column): "asteroid" for row, column in data["asteroids"]}
    kinds |= {(bottom - row, column): "wreck" for row, column in data["wrecks"]}
    lines = []
    for action in legal:
        column = start + STEER[action]
        ahead = next((row for row in range(1, data["size"]) if (row, column) in kinds), None)
        kind = kinds.get((ahead or 0, column), "")
        if action == "shoot" and kind == "asteroid":
            effect = f"destroys the asteroid {ahead} rows ahead"
        elif ahead == 1:
            effect = f"column {column}, CRASH into the {kind} at once"
        elif action == "shoot":
            effect = "hits nothing useful"
        elif ahead is None:
            effect = f"column {column} is free as far as you can see"
        else:
            effect = f"column {column}, {ahead - 1} free rows, then {_NOUNS[kind]}"
        lines.append(f"{action}: {effect}")
    return tuple(lines)


def asteroid_run(observation: Observation, legal: tuple[Action, ...]) -> tuple[Action, str]:
    """Plan through all visible rows; among plans that survive, save shots.

    Args:
        observation: What the player knows about the position.
        legal: Moves allowed now.

    Returns:
        The chosen move and a short reason.
    """
    data: Any = observation.data
    size = data["size"]
    bottom, start = data["ship"]
    # Rows are counted from the ship: 1 is the next one.
    asteroids = frozenset((bottom - row, column) for row, column in data["asteroids"])
    wrecks = frozenset((bottom - row, column) for row, column in data["wrecks"])

    def target(row: int, column: int, gone: frozenset[tuple[int, int]]) -> tuple[int, int] | None:
        """Return the asteroid that a shot would destroy.

        Args:
            row: Number of rows from the current position of the ship.
            column: Column of the ship.
            gone: Asteroids destroyed earlier in the plan.

        Returns:
            Position of the asteroid, or `None` when a shot would hit nothing.
        """
        for ahead in range(row + 1, size):
            if (ahead, column) in wrecks:
                return None
            if (ahead, column) in asteroids - gone:
                return ahead, column
        return None

    def after(
        action: Action, row: int, column: int, shots: int, gone: frozenset[tuple[int, int]]
    ) -> _Value:
        """Return the value of the best plan that starts with the given action.

        Args:
            action: Identifier of the move.
            row: Number of rows from the current position of the ship.
            column: Column of the ship.
            shots: Number of shots left.
            gone: Asteroids destroyed earlier in the plan.

        Returns:
            Rows flown safely, shots left and closeness to the centre, compared in this order.
        """
        if action == "shoot":
            hit = target(row, column, gone)
            if shots == 0 or hit is None:
                return (row, -1, 0)
            shots, gone = shots - 1, gone | {hit}
        row, column = row + 1, column + STEER[action]
        if not 0 <= column < size or (row, column) in wrecks | (asteroids - gone):
            return (row - 1, -1, 0)
        return best(row, column, shots, gone)

    @cache
    def best(row: int, column: int, shots: int, gone: frozenset[tuple[int, int]]) -> _Value:
        """Return the value of the best plan from a position.

        Args:
            row: Number of rows from the current position of the ship.
            column: Column of the ship.
            shots: Number of shots left.
            gone: Asteroids destroyed earlier in the plan.

        Returns:
            Rows flown safely, shots left and closeness to the centre, compared in this order.
        """
        if row == size - 1:
            return (row, shots, -abs(2 * column - size + 1))
        return max(after(action, row, column, shots, gone) for action in STEER)

    values = {a: after(a, 0, start, data["shots"], frozenset()) for a in legal}
    order = ("straight", "left", "right", "shoot")
    action = max(sorted(legal, key=order.index), key=values.__getitem__)
    if values[action][0] == 0:
        return action, "No safe move."
    return action, "Clearing the way." if action == "shoot" else "Safest way through."
