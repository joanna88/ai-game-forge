"""What is stored about experiments, as plain objects independent of the database."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from aigameforge.experiments.config import AnyConfig
from aigameforge.experiments.runner import EpisodeResult, MoveEvent
from aigameforge.games.base import Action
from aigameforge.learning.strategies import Strategy

type Phase = Literal["play", "baseline", "train", "validation", "test"]
type StrategyStatus = Literal["initial", "accepted", "rejected"]
type FinalStatus = Literal["completed", "failed", "cancelled", "interrupted"]

ACTIVE = ("running", "paused")


@dataclass(frozen=True, slots=True)
class StrategyVersion:
    """A stored strategy with its origin and the outcome of its check.

    Attributes:
        id: Identifier.
        experiment_id: Identifier of the experiment.
        parent_id: The version it was made from, if there is one.
        version: Consecutive number within the experiment, from 0.
        status: `initial`, `accepted` or `rejected`.
        summary: What changed in this version, for people.
        validation_outcome: Average outcome in the check, or `None` before it.
        strategy: Contents of the strategy.
    """

    id: str
    experiment_id: str
    parent_id: str | None
    version: int
    status: str
    summary: str
    validation_outcome: float | None
    strategy: Strategy


@dataclass(frozen=True, slots=True)
class StrategyInfo:
    """Description of a stored strategy without its contents.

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


@dataclass(frozen=True, slots=True)
class PlayedEpisode:
    """A finished game with its place in the experiment.

    Attributes:
        number: Number of the game within its phase, from 0. Decides about the seed.
        sequence: Number of the game within the experiment, from 1.
        player: Seat of the tested agent.
        episode: The game itself.
        moves: Decisions to be stored in detail.
    """

    number: int
    sequence: int
    player: int
    episode: EpisodeResult
    moves: Sequence[MoveEvent] = ()


@dataclass(frozen=True, slots=True)
class Experiment:
    """A stored experiment.

    Attributes:
        id: Identifier.
        created_at: When the experiment was created.
        finished_at: When the experiment ended, or `None` when it has not.
        status: State of the experiment, e.g. `running` or `completed`.
        error: Explanation of a failure; empty when there was none.
        config: Settings of the experiment.
        result: Result of learning, or `None` for other experiments.
        games: Number of games stored so far.
    """

    id: str
    created_at: datetime
    finished_at: datetime | None
    status: str
    error: str
    config: AnyConfig
    result: dict[str, Any] | None
    games: int


@dataclass(frozen=True, slots=True)
class EpisodeInfo:
    """A stored game without its moves.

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


@dataclass(frozen=True, slots=True)
class DecisionInfo:
    """One decision. Fields that were not stored in detail are `None`.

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
    legal: tuple[Action, ...]
    action: Action
    rewards: tuple[float, ...]
    reason: str | None = None
    errors: list[str] | None = None
    fallback: bool | None = None
    response_excerpt: str | None = None
    latency_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
