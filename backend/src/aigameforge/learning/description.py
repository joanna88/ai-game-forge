"""Describing a strategy and its changes to a person."""

from pydantic import BaseModel, ConfigDict

from aigameforge.learning.strategies import Strategy
from aigameforge.learning.value import ValueEntry, ValueStrategy

_SHOWN_RATINGS = 20


class _Part(BaseModel):
    """Base of parts of a description that cannot be changed after creation."""

    model_config = ConfigDict(frozen=True)


class RatedMove(_Part):
    """The best known move in a situation; `previous` is the parent's choice.

    Attributes:
        situation: Simplified description of the situation.
        action: The best known move.
        value: Rating of the move. The higher, the better.
        visits: How many times the move was tried in this situation.
        previous: The move chosen by the parent version, if it knew the situation.
    """

    situation: str
    action: str
    value: float
    visits: int
    previous: str | None


class StrategyDescription(_Part):
    """What a strategy contains and how it differs from its parent.

    Attributes:
        kind: `value` or `reflective`.
        episodes: Training games it has learned from.
        lessons: All lessons (`reflective`).
        added_lessons: Lessons the parent did not have.
        removed_lessons: Lessons of the parent that are gone.
        situations: Number of known situations (`value`).
        new_situations: How many of them the parent did not know.
        changed_choices: Situations known to both where the best move is different.
        common: Situations met most often, with their best moves.
        has_parent: Whether there was a parent to compare with.
    """

    kind: str
    episodes: int
    lessons: list[str] = []
    added_lessons: list[str] = []
    removed_lessons: list[str] = []
    situations: int = 0
    new_situations: int = 0
    changed_choices: int = 0
    common: list[RatedMove] = []
    has_parent: bool


def describe(strategy: Strategy, parent: Strategy | None) -> StrategyDescription:
    """Describe a strategy; `parent` is the version it was made from, if it still exists.

    Args:
        strategy: The strategy to describe.
        parent: The version the strategy was made from, or `None` when it no longer exists.

    Returns:
        The contents of the strategy in a form that can be shown.
    """
    if isinstance(strategy, ValueStrategy):
        old = parent.values if isinstance(parent, ValueStrategy) else {}
        best = {key: _best(moves) for key, moves in strategy.values.items() if moves}
        previous = {key: _best(moves) for key, moves in old.items() if moves}
        visits = {
            key: sum(entry.visits for entry in moves.values())
            for key, moves in strategy.values.items()
        }
        common = sorted(best, key=lambda key: (-visits[key], key))[:_SHOWN_RATINGS]
        return StrategyDescription(
            kind=strategy.kind,
            episodes=strategy.episodes,
            situations=len(best),
            new_situations=len(best.keys() - previous.keys()) if parent else 0,
            changed_choices=sum(best[k] != previous[k] for k in best.keys() & previous.keys()),
            common=[
                RatedMove(
                    situation=key,
                    action=best[key],
                    value=strategy.values[key][best[key]].value,
                    visits=visits[key],
                    previous=previous.get(key),
                )
                for key in common
            ],
            has_parent=parent is not None,
        )
    before = () if parent is None or isinstance(parent, ValueStrategy) else parent.lessons
    return StrategyDescription(
        kind=strategy.kind,
        episodes=strategy.episodes,
        lessons=list(strategy.lessons),
        added_lessons=[x for x in strategy.lessons if x not in before] if parent else [],
        removed_lessons=[x for x in before if x not in strategy.lessons],
        has_parent=parent is not None,
    )


def _best(moves: dict[str, ValueEntry]) -> str:
    """Return the highest-rated move; the first by name when there is a tie.

    Args:
        moves: Ratings by move.

    Returns:
        Identifier of the move.
    """
    return min(moves, key=lambda action: (-moves[action].value, action))
