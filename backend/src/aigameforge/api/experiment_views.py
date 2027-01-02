"""Data exchanged with the web page about experiments, games, strategies and the Playground.

The same types are written in TypeScript in `frontend/src/api/types.ts`. A test checks that both
agree.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from aigameforge.experiments.config import AnyConfig
from aigameforge.experiments.manager import Action
from aigameforge.experiments.matches import MatchAction
from aigameforge.experiments.records import Experiment
from aigameforge.learning.description import StrategyDescription
from aigameforge.metrics.summary import SeriesMetrics


class _View(BaseModel):
    """Base of views that can be created from objects with the same field names."""

    model_config = ConfigDict(from_attributes=True)


class GameView(_View):
    """A game for the user to choose.

    Attributes:
        id: Identifier.
        name: Display name.
        players: Number of players.
        rules: Rules of the game as text.
    """

    id: str
    name: str
    players: int
    rules: str


class AgentView(_View):
    """An agent for the user to choose; `games` is `None` when it plays all of them.

    Attributes:
        id: Identifier.
        name: Display name.
        description: How the agent chooses moves.
        needs_llm: Whether the agent needs a language model.
        learns: Whether the agent changes its strategy during training.
        games: Identifiers of supported games, or `None` when it plays all of them.
        playground_only: Whether it can be chosen only in the Playground.
    """

    id: str
    name: str
    description: str
    needs_llm: bool
    learns: bool
    games: list[str] | None
    playground_only: bool = False


class Created(BaseModel):
    """Identifier of something new.

    Attributes:
        id: Identifier.
    """

    id: str


class ExperimentView(_View):
    """An experiment on the list.

    Attributes:
        id: Identifier.
        created_at: When the experiment was created.
        finished_at: When the experiment ended, or `None` when it has not.
        status: State of the experiment, e.g. `running` or `completed`.
        error: Explanation of a failure; empty when there was none.
        config: Settings of the experiment.
        games: Number of games stored so far.
        verdict: Conclusion of a learning experiment, if there is one.
    """

    id: str
    created_at: datetime
    finished_at: datetime | None
    status: str
    error: str
    config: AnyConfig
    games: int
    verdict: str | None = None


class LiveView(_View):
    """The latest board of a watched game.

    Attributes:
        state: The board.
        last: The latest event without the board: the start, a move or the result.
    """

    state: dict[str, Any]
    last: dict[str, Any]


class ExperimentDetails(ExperimentView):
    """An experiment with its results.

    Attributes:
        progress: How many games are done, or `None` when it is not running.
        live: The watched game, if there is one.
        result: Result of learning, or `None` for other experiments.
        metrics: Results by phase.
    """

    progress: dict[str, Any] | None
    live: LiveView | None
    result: dict[str, Any] | None
    metrics: dict[str, SeriesMetrics]


class EpisodeView(_View):
    """A stored game.

    Attributes:
        id: Identifier.
        sequence: Number of the game within the experiment, from 1.
        phase: Part of the experiment: `play`, `baseline`, `train`, `validation` or `test`.
        strategy_id: The strategy used by the agent, if it is stored.
        player: Seat of the tested agent.
        outcome: Outcome of the tested agent from 0 to 1.
        score: Natural game points of the tested agent.
        ending: Why the game ended.
        moves: Number of moves of the tested agent.
        reward: Sum of the rewards of the tested agent.
        invalid_attempts: Number of rejected answers.
        fallback_moves: Number of moves drawn at random after failed answers.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
        decision_ms: Total time of the decisions in the game, in milliseconds.
        duration_ms: Time of the game in milliseconds, without waiting for a viewer.
        detailed: Whether details of every move were stored.
    """

    id: int
    sequence: int
    phase: str
    strategy_id: str | None
    player: int
    outcome: float
    score: float
    ending: str
    moves: int
    reward: float
    invalid_attempts: int
    fallback_moves: int
    prompt_tokens: int | None
    completion_tokens: int | None
    decision_ms: float
    duration_ms: float
    detailed: bool


class DecisionView(_View):
    """A decision; fields that were not stored in detail are `None`.

    Attributes:
        move: Number of the move in the game.
        player: Number of the player who made the move.
        observation: What the player saw, as text.
        state_key: Simplified description of the situation for learning agents.
        legal: Moves that were allowed.
        action: The move.
        rewards: Rewards of all players for the move.
        reason: Justification given by the agent, not a record of its reasoning.
        errors: Codes of consecutive failed attempts to get a move.
        fallback: Whether the move was drawn at random because no valid one was given.
        response_excerpt: Shortened and cleaned response of the model.
        latency_ms: Time of the decision in milliseconds.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
    """

    move: int
    player: int
    observation: str
    state_key: str
    legal: list[str]
    action: str
    rewards: list[float]
    reason: str | None
    errors: list[str] | None
    fallback: bool | None
    response_excerpt: str | None
    latency_ms: float | None
    prompt_tokens: int | None
    completion_tokens: int | None


class StrategyView(_View):
    """A stored strategy without its contents.

    Attributes:
        id: Identifier.
        experiment_id: Identifier of the experiment.
        parent_id: The version it was made from, if there is one.
        game_id: Identifier of the game.
        kind: Kind of strategy: `value` or `reflective`.
        version: Consecutive number within the experiment, from 0.
        status: `initial`, `accepted` or `rejected`.
        summary: What changed in this version, for people.
        validation_outcome: Average outcome in the check, or `None` before it.
    """

    id: str
    experiment_id: str
    parent_id: str | None
    game_id: str
    kind: str
    version: int
    status: str
    summary: str
    validation_outcome: float | None


class StrategyDetails(StrategyView):
    """A stored strategy with a description of its contents and changes.

    Attributes:
        description: Contents of the strategy and its changes, in a form for people.
    """

    description: StrategyDescription


class Command(BaseModel):
    """A command for a running experiment.

    Attributes:
        action: What to do with the experiment.
        delay_ms: New pause after each move, used only when the speed changes.
    """

    model_config = ConfigDict(extra="forbid")

    action: Action
    delay_ms: int = Field(default=0, ge=0, le=10_000)


class MatchCommand(BaseModel):
    """A command for a Playground game.

    Attributes:
        action: What to do with the game.
        delay_ms: New pause after each move, used only when the speed changes.
    """

    model_config = ConfigDict(extra="forbid")

    action: MatchAction
    delay_ms: int = Field(default=0, ge=0, le=10_000)


class HumanMove(BaseModel):
    """A move made by a person.

    Attributes:
        seat: Number of the seat of the person.
        action: The move.
    """

    model_config = ConfigDict(extra="forbid")

    seat: int = Field(ge=0, le=1)
    action: str = Field(max_length=20)


class MatchView(_View):
    """The current Playground game.

    Attributes:
        id: Identifier.
        status: `running`, `paused` or how the game ended.
        error: Explanation of a failure; empty when there was none.
        seat: Seat of the person whose turn it is, or `None`.
        legal: Moves the person can make now.
        state: The board, or `None` before the first one is ready.
        last: The latest event without the board: the start, a move or the result.
    """

    id: str
    status: str
    error: str
    seat: int | None
    legal: list[str]
    state: dict[str, Any] | None
    last: dict[str, Any] | None


def experiment_basics(item: Experiment) -> dict[str, Any]:
    """Return the fields shared by the list and the details of an experiment.

    Args:
        item: The stored experiment.

    Returns:
        Names of fields with their values.
    """
    comparison = (item.result or {}).get("comparison") or {}
    return {
        "id": item.id,
        "created_at": item.created_at,
        "finished_at": item.finished_at,
        "status": item.status,
        "error": item.error,
        "config": item.config,
        "games": item.games,
        "verdict": comparison.get("verdict"),
    }
