"""Agent with fixed rules."""

from collections.abc import Callable

from aigameforge.agents.base import Agent, Decision
from aigameforge.agents.rules import asteroid_run, grid_games, line_games
from aigameforge.core.errors import AppError
from aigameforge.games.base import Action, Observation

type Rules = Callable[[Observation, tuple[Action, ...]], tuple[Action, str]]

RULES: dict[str, Rules] = {
    "tic_tac_toe": line_games.tic_tac_toe,
    "connect_four": line_games.connect_four,
    "snake": grid_games.snake,
    "treasure_hunt": grid_games.treasure_hunt,
    "asteroid_run": asteroid_run.asteroid_run,
}


class FixedRulesAgent(Agent):
    """Apply fixed rules written for a specific game.

    It does not learn. It serves as an opponent and as a strong point of comparison.
    """

    def __init__(self, game_id: str) -> None:
        """Pick the rules for the game.

        Args:
            game_id: Identifier of the game.

        Raises:
            AppError: When no rules have been written for this game.
        """
        if game_id not in RULES:
            raise AppError(
                "agent_not_supported", "The Fixed Rules agent does not know this game.", 422
            )
        self._rules = RULES[game_id]

    def decide(self, observation: Observation, legal: tuple[Action, ...]) -> Decision:
        """Return the move indicated by the rules.

        Args:
            observation: What the player knows about the position.
            legal: Moves allowed now.

        Returns:
            The move with the rule that was used as its reason.
        """
        return Decision(*self._rules(observation, legal))
