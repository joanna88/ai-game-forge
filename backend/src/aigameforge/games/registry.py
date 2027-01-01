"""List of available games. To add a new game, add it to `_GAMES`."""

from aigameforge.core.errors import AppError
from aigameforge.games.asteroid_run import AsteroidRun
from aigameforge.games.base import GameEnvironment, GameSpec
from aigameforge.games.connect_four import ConnectFour
from aigameforge.games.snake import Snake
from aigameforge.games.tic_tac_toe import TicTacToe
from aigameforge.games.treasure_hunt import TreasureHunt

_GAMES: dict[str, type[GameEnvironment]] = {
    game.spec.id: game for game in (TicTacToe, ConnectFour, Snake, TreasureHunt, AsteroidRun)
}


def list_games() -> tuple[GameSpec, ...]:
    """Return the descriptions of all games.

    Returns:
        Descriptions in the order in which they are shown.
    """
    return tuple(game.spec for game in _GAMES.values())


def create_game(game_id: str) -> GameEnvironment:
    """Create a new game that has not been started yet.

    Args:
        game_id: Identifier of the game.

    Returns:
        A game that has to be started with `reset`.

    Raises:
        AppError: When there is no game with this identifier.
    """
    if game_id not in _GAMES:
        raise AppError("unknown_game", "There is no such game.", 404)
    return _GAMES[game_id]()
