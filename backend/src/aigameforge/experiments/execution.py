"""Running one experiment from the queue to its result."""

import logging

from sqlalchemy.exc import SQLAlchemyError

from aigameforge.agents.base import Agent
from aigameforge.agents.human import HumanAgent
from aigameforge.agents.registry import LLMAccess, create_agent, create_trainable_agent
from aigameforge.core.cancel import RunCancelledError
from aigameforge.core.errors import AppError
from aigameforge.core.seeds import derive_seed
from aigameforge.experiments.arena import Arena, phase_seeds
from aigameforge.experiments.awake import keep_awake
from aigameforge.experiments.config import (
    HUMAN,
    AnyConfig,
    LearningConfig,
    MatchConfig,
    ModelChoice,
    PlayerConfig,
    SeriesConfig,
)
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.learning import LearningRun
from aigameforge.experiments.records import FinalStatus
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import GameSpec
from aigameforge.games.registry import create_game
from aigameforge.live.bus import Publish
from aigameforge.llm.hub import ModelHub

NOT_SAVED = "The result could not be saved. See the logs for details."
_logger = logging.getLogger(__name__)


def build_agent(
    player: PlayerConfig, game: GameSpec, store: ExperimentStore, hub: ModelHub
) -> Agent:
    """Create the agent described in the settings.

    Args:
        player: The agent with its model and strategy.
        game: The game to be played.
        store: Where strategies are stored.
        hub: Access to models.

    Returns:
        A new agent, or a seat for a person.

    Raises:
        AppError: When the agent, model or strategy does not exist or they do not fit.
    """
    if player.agent_id == HUMAN:
        return HumanAgent()
    llm = model_access(player.model, hub)
    if player.strategy_id is None:
        return create_agent(player.agent_id, game, llm)
    strategy = store.strategy(player.strategy_id).strategy
    return create_trainable_agent(player.agent_id, game, llm, strategy)


def model_access(choice: ModelChoice | None, hub: ModelHub) -> LLMAccess | None:
    """Return access to the chosen model.

    Args:
        choice: The chosen model, or `None` when the agent needs none.
        hub: Access to models.

    Returns:
        The provider with the settings, or `None` when no model was chosen.

    Raises:
        AppError: When there is no such provider.
    """
    return LLMAccess(hub.get(choice.provider), choice.settings) if choice else None


def check_config(config: AnyConfig, store: ExperimentStore, hub: ModelHub) -> None:
    """Check that the settings can be used together, without playing or asking a model.

    Args:
        config: Settings of the experiment.
        store: Where experiments are stored.
        hub: Access to models.

    Raises:
        AppError: When something is missing or does not fit.
    """
    game = create_game(config.game_id).spec
    if isinstance(config, MatchConfig):
        if len(config.players) != game.players:
            raise AppError("wrong_players", f"This game needs {game.players} player(s).", 422)
        for player in config.players:
            build_agent(player, game, store, hub)
        return
    if config.agent_id == HUMAN:
        raise AppError("human_not_allowed", "People can play only in Playground.", 422)
    if game.players == 2:
        create_agent(config.opponent_id, game)
    agent = PlayerConfig(
        agent_id=config.agent_id, model=config.model, strategy_id=config.strategy_id
    )
    build_agent(agent, game, store, hub)
    if isinstance(config, LearningConfig):
        create_trainable_agent(config.agent_id, game, model_access(config.model, hub))


def execute(
    experiment_id: str,
    store: ExperimentStore,
    hub: ModelHub,
    control: RunControl,
    publish: Publish,
    agents: list[Agent] | None = None,
) -> FinalStatus | None:
    """Run a queued experiment, record how it ended and turn errors into a status.

    Errors do not go any further, so one failed experiment does not stop the queue.

    Args:
        experiment_id: The experiment.
        store: Where it is stored.
        hub: Access to models.
        control: Pause, stop and speed.
        publish: Receiver of events.
        agents: Ready agents for a Playground game, so that a person can be connected.

    Returns:
        The final status, or `None` when the experiment was no longer in the queue.

    Raises:
        SQLAlchemyError: When the database does not work, so nothing can be recorded.
    """
    if not store.start(experiment_id):
        return None
    status: FinalStatus = "completed"
    result, error = None, ""
    publish("status", {"experiment_id": experiment_id, "status": "running"})
    try:
        config = store.experiment(experiment_id).config
        control.set_delay(config.live.delay_ms)
        arena = Arena(experiment_id, config, store, control, publish)
        with keep_awake():
            if isinstance(config, SeriesConfig):
                _run_series(config, arena, store, hub)
            elif isinstance(config, LearningConfig):
                learning = LearningRun(config, arena, store, model_access(config.model, hub))
                result = learning.run().model_dump(mode="json")
            else:
                arena.play_match(agents or [], derive_seed(config.seed, "match"))
    except RunCancelledError:
        status = "interrupted" if control.interrupted else "cancelled"
    except AppError as problem:
        status, error = "failed", problem.message
    except Exception:
        _logger.exception("Experiment %s failed", experiment_id)
        status, error = "failed", "Internal error. See the logs for details."
    try:
        store.finish(experiment_id, status, result=result, error=error)
    except SQLAlchemyError:
        publish("status", {"experiment_id": experiment_id, "status": "failed", "error": NOT_SAVED})
        raise
    publish("status", {"experiment_id": experiment_id, "status": status, "error": error})
    return status


def _run_series(config: SeriesConfig, arena: Arena, store: ExperimentStore, hub: ModelHub) -> None:
    """Play the series on the test seeds, so it is comparable with learning experiments.

    Args:
        config: Settings of the experiment.
        arena: Plays the games and publishes events.
        store: Where experiments are stored.
        hub: Access to models.
    """
    player = PlayerConfig(
        agent_id=config.agent_id, model=config.model, strategy_id=config.strategy_id
    )
    agent = build_agent(player, arena.game.spec, store, hub)
    arena.play(agent, phase_seeds(config.seed, "test", config.games), "play")
