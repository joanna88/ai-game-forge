"""Rebuilding decisions of stored games by playing them again.

Only moves are stored in full. Boards, legal moves and rewards follow from them, so storing
these would waste space.
"""

from collections.abc import Iterator
from dataclasses import dataclass

from aigameforge.core.errors import AppError
from aigameforge.games.base import Action, GameRecord
from aigameforge.games.registry import create_game
from aigameforge.learning.base import Transition


@dataclass(frozen=True, slots=True)
class ReplayedMove:
    """A move with everything that can be rebuilt by playing the game again.

    Attributes:
        number: Number of the move in the game.
        player: Number of the player who made the move.
        text: What the player saw, as text.
        state_key: Simplified description of the situation for learning agents.
        legal: Moves that were allowed.
        action: The move.
        rewards: Rewards of all players for the move.
    """

    number: int
    player: int
    text: str
    state_key: str
    legal: tuple[Action, ...]
    action: Action
    rewards: tuple[float, ...]


def replayed_moves(record: GameRecord) -> Iterator[ReplayedMove]:
    """Replay a game and return its decisions.

    Args:
        record: Record of the game.

    Yields:
        Every move with what its player saw before it.

    Raises:
        AppError: When the rules have changed since the game was played.
    """
    game = create_game(record.game_id)
    if game.spec.rules_version != record.rules_version:
        raise AppError(
            "replay_version_mismatch", "The rules have changed since this game was played.", 409
        )
    game.reset(record.seed, record.config)
    for number, action in enumerate(record.actions, 1):
        player = game.current_player()
        seen, legal = game.observe(player), game.legal_actions()
        rewards = game.step(action).rewards
        yield ReplayedMove(number, player, seen.text, seen.state_key, legal, action, rewards)


def transitions(record: GameRecord, player: int) -> list[Transition]:
    """Return one player's decisions in a recorded game, with their rewards.

    Args:
        record: Record of the game.
        player: Number of the player, from 0.

    Returns:
        Decisions in the order they were made.

    Raises:
        AppError: When the rules have changed since the game was played.
    """
    steps: list[Transition] = []
    for step in replayed_moves(record):
        if step.player == player:
            steps.append(Transition(step.state_key, step.action))
        if steps:
            steps[-1].reward += step.rewards[player]
    return steps
