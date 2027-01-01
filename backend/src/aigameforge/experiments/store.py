"""Storing experiments, strategy versions, games and decisions."""

import os
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from aigameforge.core.errors import AppError
from aigameforge.experiments.config import AnyConfig, load_config
from aigameforge.experiments.rebuilding import ReplayedMove, replayed_moves, transitions
from aigameforge.experiments.records import (
    ACTIVE,
    DecisionInfo,
    EpisodeInfo,
    Experiment,
    FinalStatus,
    Phase,
    PlayedEpisode,
    StrategyInfo,
    StrategyStatus,
    StrategyVersion,
)
from aigameforge.experiments.summaries import phase_metrics
from aigameforge.games.base import GameRecord
from aigameforge.learning.base import Transition
from aigameforge.learning.strategies import Strategy, load_strategy
from aigameforge.metrics.summary import SeriesMetrics
from aigameforge.persistence.database import Database
from aigameforge.persistence.models import DecisionRow, EpisodeRow, ExperimentRow, StrategyRow


class ExperimentStore:
    """Read and write experiments.

    Other modules use it instead of the database tables.
    """

    def __init__(self, database: Database) -> None:
        """Take a migrated database.

        Args:
            database: The application database.
        """
        self._database = database
        self._engine = database.engine

    # Experiments

    def create(self, config: AnyConfig, *, queued: bool = True) -> str:
        """Add an experiment and return its identifier.

        Args:
            config: Settings.
            queued: Whether the queue should run it. Otherwise the caller must do it.

        Returns:
            The identifier of the experiment.

        Raises:
            AppError: When the disk is almost full.
        """
        self._database.require_space()
        identifier = str(uuid4())
        with Session(self._engine) as session, session.begin():
            session.add(
                ExperimentRow(
                    id=identifier,
                    created_at=_now(),
                    status="queued" if queued else "created",
                    kind=config.kind,
                    name=config.name,
                    config=config.model_dump(mode="json"),
                )
            )
        return identifier

    def start(self, experiment_id: str) -> bool:
        """Mark a new experiment as run by this process; `False` if it is not new.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            Whether the status has changed.
        """
        return self._change(experiment_id, ("queued", "created"), status="running", pid=os.getpid())

    def set_paused(self, experiment_id: str, *, paused: bool) -> None:
        """Record a pause or its end.

        Args:
            experiment_id: Identifier of the experiment.
            paused: `True` for a pause, `False` for its end.
        """
        self._change(experiment_id, ACTIVE, status="paused" if paused else "running")

    def cancel_queued(self, experiment_id: str) -> bool:
        """Cancel an experiment that has not started; `False` if it is not queued.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            Whether the status has changed.
        """
        return self._change(experiment_id, ("queued",), status="cancelled", finished_at=_now())

    def finish(
        self,
        experiment_id: str,
        status: FinalStatus,
        *,
        result: dict[str, Any] | None = None,
        error: str = "",
    ) -> None:
        """Record how the experiment ended.

        Args:
            experiment_id: The experiment.
            status: How it ended.
            result: The outcome of learning, if there is one.
            error: Explanation of a failure for the user.
        """
        self._change(
            experiment_id, ACTIVE, status=status, finished_at=_now(), result=result, error=error
        )

    def mark_interrupted(self) -> int:
        """Mark experiments left by a program that no longer runs; return their number.

        Otherwise they would look as if they were still running.

        Returns:
            The number of marked experiments.
        """
        with Session(self._engine) as session, session.begin():
            rows = session.scalars(select(ExperimentRow).where(ExperimentRow.status.in_(ACTIVE)))
            abandoned = [row for row in rows if not _runs_elsewhere(row.pid)]
            for row in abandoned:
                row.status, row.finished_at = "interrupted", _now()
            return len(abandoned)

    def next_queued(self) -> str | None:
        """Return the experiment that has waited the longest.

        Returns:
            Its identifier, or `None` when the queue is empty.
        """
        with Session(self._engine) as session:
            return session.scalar(
                select(ExperimentRow.id)
                .where(ExperimentRow.status == "queued")
                .order_by(ExperimentRow.created_at)
                .limit(1)
            )

    def queued(self) -> int:
        """Return the length of the queue.

        Returns:
            Number of waiting experiments.
        """
        with Session(self._engine) as session:
            return session.scalar(select(func.count()).where(ExperimentRow.status == "queued")) or 0

    def experiment(self, experiment_id: str) -> Experiment:
        """Return an experiment.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            The experiment with its settings, state and result.

        Raises:
            AppError: When it does not exist.
        """
        with Session(self._engine) as session:
            row = session.get(ExperimentRow, experiment_id)
            if row is None:
                raise AppError("unknown_experiment", "There is no such experiment.", 404)
            games = session.scalar(
                select(func.count()).where(EpisodeRow.experiment_id == experiment_id)
            )
            return _experiment(row, games or 0)

    def experiments(self, *, matches: bool, limit: int, offset: int = 0) -> list[Experiment]:
        """Return the newest experiments, or Playground games when `matches` is set.

        Args:
            matches: Whether to return Playground games instead of experiments.
            limit: Largest number of results.
            offset: Number of results to skip.

        Returns:
            Experiments in order from the newest.
        """
        same_kind = ExperimentRow.kind == "match" if matches else ExperimentRow.kind != "match"
        games = (
            select(func.count())
            .where(EpisodeRow.experiment_id == ExperimentRow.id)
            .scalar_subquery()
        )
        with Session(self._engine) as session:
            rows = session.execute(
                select(ExperimentRow, games)
                .where(same_kind)
                .order_by(ExperimentRow.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return [_experiment(row, count) for row, count in rows]

    def delete(self, experiment_id: str) -> None:
        """Delete an experiment with its games and strategies.

        Args:
            experiment_id: Identifier of the experiment.

        Raises:
            AppError: When it does not exist or is still running.
        """
        if self.experiment(experiment_id).status in (*ACTIVE, "queued"):
            raise AppError("experiment_active", "Stop the experiment first.", 409)
        with Session(self._engine) as session, session.begin():
            session.execute(delete(ExperimentRow).where(ExperimentRow.id == experiment_id))

    def _change(self, experiment_id: str, allowed: tuple[str, ...], **values: object) -> bool:
        """Change an experiment only if it is in one of the allowed states.

        The check and the change are one operation, so two threads cannot both succeed.

        Args:
            experiment_id: Identifier of the experiment.
            allowed: States in which the change is possible.
            values: New values by name of the column.

        Returns:
            Whether the experiment was in an allowed state, so it has changed.
        """
        with Session(self._engine) as session, session.begin():
            changed = session.scalars(
                update(ExperimentRow)
                .where(ExperimentRow.id == experiment_id, ExperimentRow.status.in_(allowed))
                .values(**values)
                .returning(ExperimentRow.id)
            ).all()
            return bool(changed)

    # Strategies

    def add_strategy(
        self,
        experiment_id: str,
        version: int,
        strategy: Strategy,
        *,
        status: StrategyStatus,
        summary: str,
        parent_id: str | None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> str:
        """Add a strategy version and return its identifier.

        Args:
            experiment_id: The experiment that made it.
            version: Consecutive number within the experiment, from 0.
            strategy: The contents.
            status: Whether it is accepted.
            summary: What has changed, for people.
            parent_id: The version it was made from.
            prompt_tokens: Tokens used to prepare it.
            completion_tokens: Tokens the model wrote for it.

        Returns:
            The identifier of the version.
        """
        identifier = str(uuid4())
        with Session(self._engine) as session, session.begin():
            session.add(
                StrategyRow(
                    id=identifier,
                    experiment_id=experiment_id,
                    parent_id=parent_id,
                    version=version,
                    kind=strategy.kind,
                    status=status,
                    summary=summary,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    payload=strategy.model_dump(mode="json"),
                )
            )
        return identifier

    def judge_strategy(self, strategy_id: str, status: StrategyStatus, outcome: float) -> None:
        """Record the result of the check on validation seeds.

        Args:
            strategy_id: Identifier of the strategy version.
            status: Whether the strategy was accepted.
            outcome: Average outcome in the check.
        """
        with Session(self._engine) as session, session.begin():
            session.execute(
                update(StrategyRow)
                .where(StrategyRow.id == strategy_id)
                .values(status=status, validation_outcome=outcome)
            )

    def strategy(self, strategy_id: str) -> StrategyVersion:
        """Return any stored version, for example to go back to it.

        Args:
            strategy_id: Identifier of the strategy version.

        Returns:
            The version with its contents.

        Raises:
            AppError: When it does not exist or its data is damaged.
        """
        with Session(self._engine) as session:
            row = session.get(StrategyRow, strategy_id)
            if row is None:
                raise AppError("unknown_strategy", "There is no such strategy.", 404)
            return _version(row)

    def strategies(self, experiment_id: str) -> list[StrategyVersion]:
        """Return all versions made in an experiment, in order.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            Versions with their contents, from version 0.
        """
        with Session(self._engine) as session:
            rows = session.scalars(
                select(StrategyRow)
                .where(StrategyRow.experiment_id == experiment_id)
                .order_by(StrategyRow.version)
            )
            return [_version(row) for row in rows]

    def list_strategies(
        self, *, game_id: str | None, experiment_id: str | None, limit: int, offset: int
    ) -> list[StrategyInfo]:
        """Describe stored strategies, the newest experiments first.

        Args:
            game_id: Only strategies for this game.
            experiment_id: Only strategies made in this experiment.
            limit: Largest number of results.
            offset: Number of results to skip.

        Returns:
            Descriptions without the contents, which can be large.
        """
        game = StrategyRow.payload["game_id"].as_string()
        query = (
            select(
                StrategyRow.id,
                StrategyRow.experiment_id,
                StrategyRow.parent_id,
                game,
                StrategyRow.kind,
                StrategyRow.version,
                StrategyRow.status,
                StrategyRow.summary,
                StrategyRow.validation_outcome,
            )
            .join(ExperimentRow, ExperimentRow.id == StrategyRow.experiment_id)
            .order_by(ExperimentRow.created_at.desc(), StrategyRow.version)
            .limit(limit)
            .offset(offset)
        )
        if game_id is not None:
            query = query.where(game == game_id)
        if experiment_id is not None:
            query = query.where(StrategyRow.experiment_id == experiment_id)
        with Session(self._engine) as session:
            return [StrategyInfo(*row) for row in session.execute(query)]

    # Games

    def add_games(
        self,
        experiment_id: str,
        strategy_id: str | None,
        phase: Phase,
        games: Sequence[PlayedEpisode],
    ) -> None:
        """Add finished games with their decisions in one transaction.

        Args:
            experiment_id: The experiment.
            strategy_id: The strategy used in these games, if any.
            phase: Part of the experiment.
            games: The games.

        Raises:
            AppError: When the disk is almost full.
        """
        self._database.require_space()
        with Session(self._engine) as session, session.begin():
            session.add_all(_episode_row(experiment_id, strategy_id, phase, g) for g in games)

    def episodes(
        self, experiment_id: str, *, phase: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[EpisodeInfo]:
        """Return games in the order they were played.

        Args:
            experiment_id: The experiment.
            phase: Only games of this phase.
            limit: Largest number of results.
            offset: Number of results to skip.

        Returns:
            Descriptions without moves.
        """
        with Session(self._engine) as session:
            return [
                _info(row, detailed)
                for row, detailed in session.execute(
                    _episodes(experiment_id, phase).limit(limit).offset(offset)
                )
            ]

    def every_episode(self, experiment_id: str) -> Iterator[EpisodeInfo]:
        """Go through all games without keeping them in memory.

        Args:
            experiment_id: Identifier of the experiment.

        Yields:
            Games in the order they were played.
        """
        with Session(self._engine) as session:
            query = _episodes(experiment_id, None).execution_options(yield_per=500)
            for row, detailed in session.execute(query):
                yield _info(row, detailed)
                session.expunge(row)

    def strategy_rows(self, experiment_id: str) -> Iterator[StrategyRow]:
        """Go through complete stored strategies; a single one can take many megabytes.

        Args:
            experiment_id: Identifier of the experiment.

        Yields:
            Strategies in the order of versions.
        """
        with Session(self._engine) as session:
            query = (
                select(StrategyRow)
                .where(StrategyRow.experiment_id == experiment_id)
                .order_by(StrategyRow.version)
                .execution_options(yield_per=1)
            )
            yield from session.scalars(query)

    def episode_rows(self, experiment_id: str) -> Iterator[EpisodeRow]:
        """Go through complete stored games with their decisions.

        Args:
            experiment_id: Identifier of the experiment.

        Yields:
            Games in the order they were played.
        """
        with Session(self._engine) as session:
            query = (
                select(EpisodeRow)
                .where(EpisodeRow.experiment_id == experiment_id)
                .order_by(EpisodeRow.sequence, EpisodeRow.id)
                .options(selectinload(EpisodeRow.decisions))
                .execution_options(yield_per=500)
            )
            yield from session.scalars(query)

    def outcomes(self, experiment_id: str, phase: str) -> list[float]:
        """Return outcomes of a phase in the order of seeds.

        Thanks to this order, two experiments can be compared board by board.

        Args:
            experiment_id: Identifier of the experiment.
            phase: Part of the experiment.

        Returns:
            Outcomes of the tested agent from 0 to 1.
        """
        with Session(self._engine) as session:
            return list(
                session.scalars(
                    select(EpisodeRow.outcome)
                    .where(EpisodeRow.experiment_id == experiment_id, EpisodeRow.phase == phase)
                    .order_by(EpisodeRow.number)
                )
            )

    def record(self, episode_id: int) -> GameRecord:
        """Return everything needed to replay a game.

        Args:
            episode_id: Identifier of the stored game.

        Returns:
            The seed, the settings and the moves.

        Raises:
            AppError: When there is no such game.
        """
        with Session(self._engine) as session:
            row = session.get(EpisodeRow, episode_id)
            if row is None:
                raise AppError("unknown_episode", "There is no such game.", 404)
            return GameRecord.model_validate(row.record)

    def decisions(self, episode_id: int) -> list[DecisionInfo]:
        """Return all decisions of a game.

        Observations, legal moves and rewards are rebuilt by replaying the game.

        Args:
            episode_id: Identifier of the stored game.

        Returns:
            Decisions of all players. Details that were not stored are `None`.

        Raises:
            AppError: When there is no such game or its rules have changed.
        """
        record = self.record(episode_id)
        with Session(self._engine) as session:
            stored = {
                row.move: row
                for row in session.scalars(
                    select(DecisionRow).where(DecisionRow.episode_id == episode_id)
                )
            }
        return [_decision(move, stored.get(move.number)) for move in replayed_moves(record)]

    def experience(self, strategy_id: str) -> list[list[Transition]]:
        """Return the decisions and rewards of training games played with a strategy.

        They are rebuilt from the stored moves, so they never differ from the games.

        Args:
            strategy_id: Identifier of the strategy version.

        Returns:
            One list of decisions for each game.

        Raises:
            AppError: When the rules have changed since the games were played.
        """
        with Session(self._engine) as session:
            rows = session.scalars(
                select(EpisodeRow)
                .where(EpisodeRow.strategy_id == strategy_id, EpisodeRow.phase == "train")
                .order_by(EpisodeRow.number)
            )
            return [transitions(GameRecord.model_validate(row.record), row.player) for row in rows]

    # Metrics

    def metrics(self, experiment_id: str) -> dict[str, SeriesMetrics]:
        """Return metrics of every phase that has games.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            Metrics by name of the phase.
        """
        with Session(self._engine) as session:
            # One snapshot for all queries: games may be added between them.
            session.connection().exec_driver_sql("BEGIN")
            return phase_metrics(session, experiment_id)

    def typical_game(
        self, game_id: str, difficulty: str, agent_id: str, model: str | None
    ) -> SeriesMetrics | None:
        """Return metrics of the latest similar experiment that has games, if any.

        Used to estimate how long a new experiment will take.

        Args:
            game_id: The game.
            difficulty: Its difficulty level.
            agent_id: The tested agent.
            model: The model it uses, or `None` for an agent without one.

        Returns:
            The metrics, or `None` when there is no such experiment.
        """
        config = ExperimentRow.config
        query = (
            select(ExperimentRow.id)
            .where(
                ExperimentRow.kind != "match",
                config["game_id"].as_string() == game_id,
                config["difficulty"].as_string() == difficulty,
                config["agent_id"].as_string() == agent_id,
                select(EpisodeRow.id).where(EpisodeRow.experiment_id == ExperimentRow.id).exists(),
            )
            .order_by(ExperimentRow.created_at.desc())
            .limit(1)
        )
        if model is not None:
            query = query.where(config["model", "settings", "model"].as_string() == model)
        with Session(self._engine) as session:
            found = session.scalar(query)
        if found is None:
            return None
        return max(self.metrics(found).values(), key=lambda metrics: metrics.games)


def _now() -> datetime:
    """Return the current time in UTC; SQLite does not store time zones.

    Returns:
        Time without a time zone.
    """
    return datetime.now(UTC).replace(tzinfo=None)


def _runs_elsewhere(pid: int | None) -> bool:
    """Check whether another living process runs the experiment.

    Args:
        pid: Number of the process that started the experiment.

    Returns:
        `True` when the process exists, also when it belongs to another user.
    """
    if pid is None or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)  # sends nothing, only checks
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _experiment(row: ExperimentRow, games: int) -> Experiment:
    """Convert a database row to an experiment.

    Args:
        row: The database row.
        games: Number of stored games.

    Returns:
        The experiment with checked settings.
    """
    return Experiment(
        id=row.id,
        created_at=row.created_at.replace(tzinfo=UTC),
        finished_at=row.finished_at and row.finished_at.replace(tzinfo=UTC),
        status=row.status,
        error=row.error,
        config=load_config(row.config),
        result=row.result,
        games=games,
    )


def _version(row: StrategyRow) -> StrategyVersion:
    """Convert a database row to a strategy version.

    Args:
        row: The database row.

    Returns:
        The version with a checked strategy.
    """
    return StrategyVersion(
        id=row.id,
        experiment_id=row.experiment_id,
        parent_id=row.parent_id,
        version=row.version,
        status=row.status,
        summary=row.summary,
        validation_outcome=row.validation_outcome,
        strategy=load_strategy(row.payload),
    )


def _episodes(experiment_id: str, phase: str | None) -> Select[EpisodeRow, bool]:
    """Select games together with whether every move has stored details.

    Args:
        experiment_id: Identifier of the experiment.
        phase: Only games of this phase, or all when `None`.

    Returns:
        A query that gives a game and that information.
    """
    details = select(func.count()).where(DecisionRow.episode_id == EpisodeRow.id).scalar_subquery()
    complete = details == func.json_array_length(EpisodeRow.record, "$.actions")
    query = (
        select(EpisodeRow, complete)
        .where(EpisodeRow.experiment_id == experiment_id)
        .order_by(EpisodeRow.sequence, EpisodeRow.id)
    )
    return query if phase is None else query.where(EpisodeRow.phase == phase)


def _info(row: EpisodeRow, detailed: bool) -> EpisodeInfo:
    """Convert a database row to a description of a game.

    Args:
        row: The database row.
        detailed: Whether every move has stored details.

    Returns:
        The description without moves.
    """
    return EpisodeInfo(
        id=row.id,
        sequence=row.sequence,
        phase=row.phase,
        strategy_id=row.strategy_id,
        player=row.player,
        outcome=row.outcome,
        score=row.score,
        ending=row.ending,
        moves=row.moves,
        reward=row.reward,
        invalid_attempts=row.invalid_attempts,
        fallback_moves=row.fallback_moves,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        decision_ms=row.decision_ms,
        duration_ms=row.duration_ms,
        detailed=detailed,
    )


def _decision(move: ReplayedMove, row: DecisionRow | None) -> DecisionInfo:
    """Join a rebuilt move with its stored details, if there are any.

    Args:
        move: The move rebuilt from the game record.
        row: The stored details, or `None`.

    Returns:
        The decision; missing details are `None`.
    """
    info = DecisionInfo(
        move=move.number,
        player=move.player,
        observation=move.text,
        state_key=move.state_key,
        legal=move.legal,
        action=move.action,
        rewards=move.rewards,
    )
    if row is None:
        return info
    return replace(
        info,
        reason=row.reason,
        errors=row.errors,
        fallback=row.fallback,
        response_excerpt=row.response_excerpt,
        latency_ms=row.latency_ms,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
    )


def _episode_row(
    experiment_id: str, strategy_id: str | None, phase: Phase, game: PlayedEpisode
) -> EpisodeRow:
    """Convert a finished game to a database row.

    Args:
        experiment_id: Identifier of the experiment.
        strategy_id: Identifier of the strategy version.
        phase: Part of the experiment.
        game: The finished game with its place in the experiment.

    Returns:
        A row that has not been saved yet.
    """
    episode, player = game.episode, game.player
    stats = episode.players[player]
    return EpisodeRow(
        experiment_id=experiment_id,
        strategy_id=strategy_id,
        sequence=game.sequence,
        phase=phase,
        number=game.number,
        player=player,
        record=episode.record.model_dump(mode="json"),
        outcome=episode.result.outcomes[player],
        score=episode.result.scores[player],
        ending=episode.result.reason,
        moves=stats.moves,
        reward=stats.reward,
        invalid_attempts=stats.invalid_attempts,
        fallback_moves=stats.fallback_moves,
        prompt_tokens=stats.prompt_tokens,
        completion_tokens=stats.completion_tokens,
        decision_ms=stats.decision_ms,
        duration_ms=episode.duration_ms,
        decisions=[
            DecisionRow(
                move=event.number,
                reason=event.decision.reason,
                errors=list(event.decision.errors),
                fallback=event.decision.fallback,
                response_excerpt=event.decision.response_excerpt,
                latency_ms=event.latency_ms,
                prompt_tokens=event.decision.prompt_tokens,
                completion_tokens=event.decision.completion_tokens,
            )
            for event in game.moves
        ],
    )
