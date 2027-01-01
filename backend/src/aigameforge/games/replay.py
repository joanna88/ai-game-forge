"""Replaying recorded games."""

from collections.abc import Iterator

from aigameforge.core.errors import AppError
from aigameforge.games.base import GameRecord, RenderState
from aigameforge.games.registry import create_game


def replay(record: GameRecord) -> Iterator[RenderState]:
    """Return consecutive board states: the initial one and one after every move.

    The states are computed from the seed and the moves, not read from storage.

    Args:
        record: Record of a game, possibly unfinished.

    Yields:
        The same states as in the original game.

    Raises:
        AppError: When the rules have changed since the game was recorded.
        IllegalActionError: When the record contains a move that breaks the rules.
        GameStateError: When the record contains moves after the end of the game.
    """
    game = create_game(record.game_id)
    if game.spec.rules_version != record.rules_version:
        raise AppError(
            "replay_version_mismatch",
            "The rules have changed since this game was played, so it cannot be replayed.",
            409,
        )
    game.reset(record.seed, record.config)
    yield game.render_state()
    for action in record.actions:
        game.step(action)
        yield game.render_state()
