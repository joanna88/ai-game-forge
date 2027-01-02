"""Database tables."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base of all tables."""


class ActiveModelRow(Base):
    """The model chosen by the user. The table has at most one row.

    Attributes:
        id: Always 1.
        provider: Identifier of the provider, e.g. `ollama`.
        model: Identifier of the model at the provider.
        temperature: Randomness of responses.
        max_tokens: Maximum length of a response.
        timeout_seconds: Time allowed for a response.
    """

    __tablename__ = "active_model"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    provider: Mapped[str]
    model: Mapped[str]
    temperature: Mapped[float]
    max_tokens: Mapped[int]
    timeout_seconds: Mapped[float]


class ExperimentRow(Base):
    """One experiment. The model and all settings are copied into `config`.

    Attributes:
        id: Identifier.
        created_at: When the experiment was created.
        finished_at: When the experiment ended, or `None` when it has not.
        status: State of the experiment, e.g. `running` or `completed`.
        error: Explanation of a failure; empty when there was none.
        kind: Kind of run: `series`, `learning` or `match`.
        name: Name given by the user.
        pid: Number of the process that runs the experiment.
        config: Settings of the experiment.
        result: Result of learning, or `None` for other experiments.
    """

    __tablename__ = "experiments"

    id: Mapped[str] = mapped_column(primary_key=True)
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(index=True)
    error: Mapped[str] = mapped_column(default="")
    kind: Mapped[str] = mapped_column(index=True)
    name: Mapped[str]
    pid: Mapped[int | None]
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))


class StrategyRow(Base):
    """A version of a strategy. Versions are never changed, only added.

    Attributes:
        id: Identifier.
        experiment_id: Identifier of the experiment.
        parent_id: The version it was made from, if there is one.
        version: Consecutive number within the experiment, from 0.
        kind: Kind of strategy: `value` or `reflective`.
        status: `initial`, `accepted` or `rejected`.
        summary: What changed in this version, for people.
        validation_outcome: Average outcome in the check, or `None` before it.
        prompt_tokens: Tokens used to prepare this version.
        completion_tokens: Tokens the model wrote for this version.
        payload: Contents of the strategy.
    """

    __tablename__ = "strategy_versions"
    __table_args__ = (UniqueConstraint("experiment_id", "version"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"))
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("strategy_versions.id", ondelete="SET NULL"), index=True
    )
    version: Mapped[int]
    kind: Mapped[str]
    status: Mapped[str]
    summary: Mapped[str]
    validation_outcome: Mapped[float | None]
    prompt_tokens: Mapped[int]
    completion_tokens: Mapped[int]
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class EpisodeRow(Base):
    """A finished game with everything needed to replay it.

    Attributes:
        id: Consecutive number given by the database.
        experiment_id: Identifier of the experiment.
        strategy_id: The strategy used by the agent, if it is stored.
        sequence: Number of the game within the experiment, from 1.
        phase: Part of the experiment: `play`, `baseline`, `train`, `validation` or `test`.
        number: Number of the game within its phase, from 0.
        player: Seat of the tested agent.
        record: Everything needed to replay the game.
        outcome: Outcome of the tested agent from 0 to 1.
        score: Natural game points of the tested agent.
        ending: Why the game ended.
        moves: Number of moves of the tested agent.
        invalid_attempts: Number of rejected answers.
        fallback_moves: Number of moves drawn at random after failed answers.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
        duration_ms: Time of the game in milliseconds, without waiting for a viewer.
        reward: Sum of the rewards of the tested agent.
        decision_ms: Total time of the decisions in the game, in milliseconds.
        decisions: Stored details of decisions.
    """

    __tablename__ = "episodes"
    __table_args__ = (UniqueConstraint("experiment_id", "strategy_id", "phase", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"))
    strategy_id: Mapped[str | None] = mapped_column(
        ForeignKey("strategy_versions.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int]
    phase: Mapped[str]
    number: Mapped[int]
    player: Mapped[int]
    record: Mapped[dict[str, Any]] = mapped_column(JSON)
    outcome: Mapped[float]
    score: Mapped[float]
    ending: Mapped[str]
    moves: Mapped[int]
    invalid_attempts: Mapped[int]
    fallback_moves: Mapped[int]
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]
    duration_ms: Mapped[float]
    reward: Mapped[float]
    decision_ms: Mapped[float]
    decisions: Mapped[list["DecisionRow"]] = relationship(
        order_by="DecisionRow.move", passive_deletes=True
    )


class DecisionRow(Base):
    """What is known about a decision besides the move, which is in the game record.

    Attributes:
        episode_id: The game to which the decision belongs.
        move: Number of the move in the game.
        reason: Justification given by the agent, not a record of its reasoning.
        errors: Codes of consecutive failed attempts to get a move.
        fallback: Whether the move was drawn at random because no valid one was given.
        response_excerpt: Shortened and cleaned response of the model.
        latency_ms: Time of the decision in milliseconds.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
    """

    __tablename__ = "decisions"

    episode_id: Mapped[int] = mapped_column(
        ForeignKey("episodes.id", ondelete="CASCADE"), primary_key=True
    )
    move: Mapped[int] = mapped_column(primary_key=True)
    reason: Mapped[str]
    errors: Mapped[list[str]] = mapped_column(JSON)
    fallback: Mapped[bool]
    response_excerpt: Mapped[str]
    latency_ms: Mapped[float]
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]
