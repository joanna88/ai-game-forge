"""Estimating the time and cost of an experiment before it starts."""

import time

from pydantic import BaseModel

from aigameforge.agents.random_agent import RandomAgent
from aigameforge.agents.registry import create_agent, list_agents
from aigameforge.experiments.config import ExperimentConfig, PlayerConfig
from aigameforge.experiments.execution import build_agent, check_config
from aigameforge.experiments.runner import run_episode
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import GameConfig
from aigameforge.games.registry import create_game
from aigameforge.llm.hub import ModelHub

_TRIAL_GAMES = 20
_TRIAL_SECONDS = 0.5
_STORAGE_MS = 1.0  # storing a game with a sample of its decisions, rounded up


class Estimate(BaseModel):
    """What an experiment will probably take.

    Attributes:
        games: Largest number of games.
        seconds: Expected time, or `None` when the model has not been measured yet.
        cost_usd: Expected cost of a cloud model; `None` for local ones or when unknown.
        basis: Where the numbers come from.
        warnings: Reasons to think twice.
    """

    games: int
    seconds: float | None
    cost_usd: float | None
    basis: str
    warnings: list[str]


def estimate(config: ExperimentConfig, store: ExperimentStore, hub: ModelHub) -> Estimate:
    """Estimate an experiment from earlier results or a short trial. Never asks a model.

    Asking a model could take long or cost money, so a model that was never measured has no
    estimate.

    Args:
        config: Settings of the experiment.
        store: Where experiments are stored.
        hub: Access to models.

    Returns:
        Expected time and cost, unknown for a model that has not been measured.

    Raises:
        AppError: When the settings do not fit together.
    """
    check_config(config, store, hub)
    needs_llm = any(spec.id == config.agent_id and spec.needs_llm for spec in list_agents())
    games = config.total_games
    if not needs_llm:
        game_ms, _moves = _trial(config, store, hub, real_agent=True)
        return Estimate(
            games=games,
            seconds=games * (game_ms + _STORAGE_MS) / 1000,
            cost_usd=None,
            basis="A short trial on your computer.",
            warnings=[],
        )
    assert config.model  # noqa: S101 - guaranteed by check_config
    model = config.model.settings.model
    provider = hub.get(config.model.provider)
    earlier = store.typical_game(config.game_id, config.difficulty, config.agent_id, model)
    measured = hub.typical_answer(config.model.provider, model)
    prompt_tokens = completion_tokens = None
    if earlier:
        moves, seconds_per_move = earlier.moves, earlier.decision_ms / 1000
        if earlier.prompt_tokens is not None and earlier.completion_tokens is not None:
            prompt_tokens = earlier.prompt_tokens / earlier.total_moves
            completion_tokens = earlier.completion_tokens / earlier.total_moves
        basis = f"An earlier experiment with this model ({earlier.games} games)."
    elif measured:
        moves = _trial(config, store, hub, real_agent=False)[1]
        seconds_per_move = measured.seconds
        prompt_tokens, completion_tokens = measured.prompt_tokens, measured.completion_tokens
        basis = "Recent answers of this model and the length of random games."
    else:
        return Estimate(
            games=games,
            seconds=None,
            cost_usd=None,
            basis="This model has not been measured. Ask it a test question first.",
            warnings=[],
        )
    seconds = games * moves * seconds_per_move
    warnings = []
    if seconds > 3600:
        warnings.append("This will take more than an hour. The computer has to stay on.")
    cost = None
    if provider.is_cloud:
        warnings.append("Paid cloud model: the state of every game leaves your computer.")
        info = next((m for m in provider.list_models() if m.id == model), None)
        if info and prompt_tokens is not None and completion_tokens is not None:
            price = prompt_tokens * (info.input_price or 0)
            price += completion_tokens * (info.output_price or 0)
            cost = games * moves * price / 1_000_000
    return Estimate(games=games, seconds=seconds, cost_usd=cost, basis=basis, warnings=warnings)


def _trial(
    config: ExperimentConfig, store: ExperimentStore, hub: ModelHub, *, real_agent: bool
) -> tuple[float, float]:
    """Play a few games and return the average time in ms and moves of the tested seat.

    Args:
        config: Settings of the experiment.
        store: Where experiments are stored.
        hub: Access to models.
        real_agent: Whether to use the chosen agent. Otherwise a random one takes its place.

    Returns:
        Milliseconds per game and moves per game.
    """
    game = create_game(config.game_id)
    settings = GameConfig(difficulty=config.difficulty)
    player = PlayerConfig(agent_id=config.agent_id, strategy_id=config.strategy_id)
    agent = build_agent(player, game.spec, store, hub) if real_agent else RandomAgent()
    others = [create_agent(config.opponent_id, game.spec) for _ in range(game.spec.players - 1)]
    started = time.perf_counter()
    played = moves = 0
    while played < _TRIAL_GAMES and (played == 0 or time.perf_counter() - started < _TRIAL_SECONDS):
        episode = run_episode(game, [agent, *others], played, settings)
        moves += episode.players[0].moves
        played += 1
    return (time.perf_counter() - started) * 1000 / played, moves / played
