"""List of available agents. To add a new agent, add it to `_AGENTS`."""

from collections.abc import Callable
from dataclasses import dataclass

from aigameforge.agents.base import Agent
from aigameforge.agents.fixed_rules import RULES, FixedRulesAgent
from aigameforge.agents.learning_agent import LearningAgent, ReflectiveAgent, TrainableAgent
from aigameforge.agents.llm_agent import Effects, LLMAgent
from aigameforge.agents.random_agent import RandomAgent
from aigameforge.agents.rules import asteroid_run
from aigameforge.core.errors import AppError
from aigameforge.games.base import GameSpec
from aigameforge.learning.reflective import ReflectiveStrategy
from aigameforge.learning.strategies import Strategy
from aigameforge.learning.value import ValueLearner, ValueStrategy
from aigameforge.llm.base import LLMProvider, LLMSettings


@dataclass(frozen=True, slots=True)
class AgentSpec:
    """Description of an agent for the user.

    Attributes:
        id: Identifier used in the API and the database.
        name: Display name.
        description: How it chooses moves, in one or two sentences.
        needs_llm: Whether the agent needs a language model.
        learns: Whether the agent changes its strategy during training.
        games: Supported games, or `None` when it plays all of them.
    """

    id: str
    name: str
    description: str
    needs_llm: bool = False
    learns: bool = False
    games: frozenset[str] | None = None


@dataclass(frozen=True, slots=True)
class LLMAccess:
    """The model chosen for an agent.

    Attributes:
        provider: Access to the model.
        settings: The model and its parameters.
    """

    provider: LLMProvider
    settings: LLMSettings


# Rules that describe what every move leads to, for the games that have them.
EFFECTS: dict[str, Effects] = {"asteroid_run": asteroid_run.describe_moves}

type _Factory = Callable[[GameSpec, LLMAccess | None, Strategy | None], Agent]


def _model(llm: LLMAccess | None) -> LLMAccess:
    """Check that a model was chosen.

    Args:
        llm: The chosen model, if there is one.

    Returns:
        The same model with its settings.

    Raises:
        AppError: When no model was chosen.
    """
    if llm is None:
        raise AppError("model_required", "This agent needs a model to be selected.", 422)
    return llm


def _llm_agent(_game: GameSpec, llm: LLMAccess | None, _strategy: Strategy | None) -> Agent:
    """Create an agent that asks a language model for every move.

    Args:
        _game: Not used by this agent.
        llm: The chosen model, for agents that need one.
        _strategy: Not used by this agent.

    Returns:
        An agent that does not learn.
    """
    access = _model(llm)
    return LLMAgent(access.provider, access.settings)


def _rules_llm_agent(game: GameSpec, llm: LLMAccess | None, _strategy: Strategy | None) -> Agent:
    """Create an agent whose model is told by rules what every move leads to.

    Args:
        game: Description of the game.
        llm: The chosen model, for agents that need one.
        _strategy: Not used by this agent.

    Returns:
        An agent that does not learn.

    Raises:
        AppError: When there are no such rules for the game or no model was chosen.
    """
    if game.id not in EFFECTS:
        raise AppError("agent_not_supported", "LLM + Rules does not know this game.", 422)
    access = _model(llm)
    return LLMAgent(access.provider, access.settings, effects=EFFECTS[game.id])


def _value_agent(game: GameSpec, _llm: LLMAccess | None, strategy: Strategy | None) -> Agent:
    """Create an agent that rates moves in a table.

    Args:
        game: Description of the game.
        _llm: Not used by this agent.
        strategy: Ratings to start from, if there are any.

    Returns:
        An agent that starts from the given ratings or from none.

    Raises:
        AppError: When the strategy belongs to another kind of agent.
    """  # noqa: DOC501 - the error is created by `_wrong_strategy`
    if strategy is not None and not isinstance(strategy, ValueStrategy):
        raise _wrong_strategy()
    return LearningAgent(ValueLearner(game, strategy))


def _reflective_agent(game: GameSpec, llm: LLMAccess | None, strategy: Strategy | None) -> Agent:
    """Create an agent that writes lessons for itself with a language model.

    Args:
        game: Description of the game.
        llm: The chosen model, for agents that need one.
        strategy: Lessons to start from, if there are any.

    Returns:
        An agent that starts from the given lessons or from none.

    Raises:
        AppError: When no model was chosen or the strategy belongs to another kind of agent.
    """  # noqa: DOC501 - the error is created by `_wrong_strategy`
    if strategy is not None and not isinstance(strategy, ReflectiveStrategy):
        raise _wrong_strategy()
    access = _model(llm)
    return ReflectiveAgent(game, access.provider, access.settings, strategy)


def _wrong_strategy() -> AppError:
    """Create the error for a strategy of another kind of agent.

    Returns:
        The error to raise.
    """
    return AppError("strategy_mismatch", "The strategy belongs to another kind of agent.", 409)


_AGENTS: dict[str, tuple[AgentSpec, _Factory]] = {
    spec.id: (spec, factory)
    for spec, factory in (
        (
            AgentSpec("random", "Random", "Picks any legal move at random. A baseline."),
            lambda _game, _llm, _strategy: RandomAgent(),
        ),
        (
            AgentSpec(
                "fixed_rules",
                "Fixed Rules",
                "Follows fixed rules written for each game. A solid opponent.",
                games=frozenset(RULES),
            ),
            lambda game, _llm, _strategy: FixedRulesAgent(game.id),
        ),
        (
            AgentSpec(
                "llm",
                "LLM",
                "Asks a language model for every move. Remembers nothing between games.",
                needs_llm=True,
            ),
            _llm_agent,
        ),
        (
            AgentSpec(
                "llm_rules",
                "LLM + Rules",
                "Asks a language model for every move, and rules written by a programmer tell the "
                "model what each move leads to.",
                needs_llm=True,
                games=frozenset(EFFECTS),
            ),
            _rules_llm_agent,
        ),
        (
            AgentSpec(
                "score_table",
                "Score Table",
                "Fills in a table: how good each move turned out to be in similar situations. "
                "Needs no language model.",
                learns=True,
            ),
            _value_agent,
        ),
        (
            AgentSpec(
                "llm_notes",
                "LLM + Notes",
                "Asks a language model for moves and, after training games, for short notes "
                "(lessons). The model itself does not change.",
                needs_llm=True,
                learns=True,
            ),
            _reflective_agent,
        ),
    )
}


def list_agents() -> tuple[AgentSpec, ...]:
    """Return the descriptions of all agents.

    Returns:
        Descriptions in the order in which they are shown.
    """
    return tuple(spec for spec, _factory in _AGENTS.values())


def create_agent(agent_id: str, game: GameSpec, llm: LLMAccess | None = None) -> Agent:
    """Create an agent with default settings for the given game.

    Args:
        agent_id: Identifier of the agent.
        game: Description of the game.
        llm: The chosen model, for agents that need one.

    Returns:
        A new agent, ready for its first game.

    Raises:
        AppError: When the agent does not exist, does not know the game or lacks a model.
    """
    if agent_id not in _AGENTS:
        raise AppError("unknown_agent", "There is no such agent.", 404)
    _spec, factory = _AGENTS[agent_id]
    return factory(game, llm, None)


def create_trainable_agent(
    agent_id: str, game: GameSpec, llm: LLMAccess | None = None, strategy: Strategy | None = None
) -> TrainableAgent:
    """Create an agent that can learn, optionally starting from the given strategy.

    Args:
        agent_id: Identifier of the agent.
        game: The game to be played.
        llm: The chosen model, for agents that need one.
        strategy: What the agent already knows.

    Returns:
        A new agent that keeps what it learns between games.

    Raises:
        AppError: When the agent does not learn, lacks a model or the strategy does not fit.
    """
    if agent_id not in _AGENTS:
        raise AppError("unknown_agent", "There is no such agent.", 404)
    agent = _AGENTS[agent_id][1](game, llm, strategy)
    if not isinstance(agent, TrainableAgent):
        raise AppError("not_learning", "This agent does not learn.", 422)
    return agent
