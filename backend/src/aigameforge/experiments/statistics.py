"""Numbers for charts and the Dashboard, computed by the database.

This is faster than reading every game into memory.
"""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from aigameforge.experiments.records import ACTIVE
from aigameforge.persistence.database import Database
from aigameforge.persistence.models import EpisodeRow, ExperimentRow

TREND_POINTS = 100
MIN_BEST_GAMES = 20
_HISTORY = 50
# Training games are left out: the agent tries random moves there on purpose.
_JUDGED = ("play", "baseline", "test")


class _Result(BaseModel):
    """Base of results that cannot be changed after creation."""

    model_config = ConfigDict(frozen=True)


class TrendPoint(_Result):
    """Averages of consecutive games of one phase.

    Attributes:
        phase: Phase of the games.
        first: Number of the first game in the experiment, from 1.
        last: Number of the last one.
        games: How many games the point covers.
        outcome: Average outcome from 0 to 1.
        win_rate: Share of games with outcome 1.
        score: Average game points.
        moves: Average number of the agent's moves.
        decision_ms: Average time of one decision.
        tokens: Average number of tokens per game, or `None` when unknown.
    """

    phase: str
    first: int
    last: int
    games: int
    outcome: float
    win_rate: float
    score: float
    moves: float
    decision_ms: float
    tokens: float | None


class AgentResult(_Result):
    """Average outcome of one agent in one experiment.

    Attributes:
        experiment_id: Identifier of the experiment.
        name: Name of the experiment given by the user.
        created_at: When the experiment was created.
        game_id: Identifier of the game.
        difficulty: Difficulty level.
        opponent_id: The opponent in two-player games.
        agent_id: Identifier of the agent.
        model: Identifier of the model, if the agent used one.
        phase: Part of the experiment: `play`, `baseline`, `train`, `validation` or `test`.
        games: Number of games.
        outcome: Average outcome from 0 to 1.
    """

    experiment_id: str
    name: str
    created_at: datetime
    game_id: str
    difficulty: str
    opponent_id: str | None
    agent_id: str
    model: str | None
    phase: str
    games: int
    outcome: float


class GameSummary(_Result):
    """Results in one game.

    Attributes:
        game_id: The game.
        games: Number of judged games, i.e. without training and validation.
        outcome: Their average outcome.
        best: The best result of at least `MIN_BEST_GAMES` games, if there is one.
        history: Final results of the latest experiments, from the oldest.
    """

    game_id: str
    games: int
    outcome: float
    best: AgentResult | None
    history: list[AgentResult]


class ActiveAgent(_Result):
    """An agent that plays right now.

    Attributes:
        experiment_id: Identifier of the experiment.
        kind: Kind of run: `series`, `learning` or `match`.
        status: State of the experiment, e.g. `running` or `completed`.
        game_id: Identifier of the game.
        agents: Identifiers of the agents that take part.
    """

    experiment_id: str
    kind: str
    status: str
    game_id: str
    agents: list[str]


class DashboardData(_Result):
    """Overall state of the application.

    Attributes:
        experiments: Number of experiments, without Playground games.
        games: Number of all stored games.
        queued: Experiments waiting in the queue.
        active: Agents that play right now.
        outcome: Average outcome of judged games, or `None` when there are none.
        by_game: Results of each game that has any.
    """

    experiments: int
    games: int
    queued: int
    active: list[ActiveAgent]
    outcome: float | None
    by_game: list[GameSummary]


def trend(database: Database, experiment_id: str) -> list[TrendPoint]:
    """Return the course of an experiment in about `TREND_POINTS` points.

    Args:
        database: The application database.
        experiment_id: Identifier of the experiment.

    Returns:
        Points in the order of games; empty when no game was played.
    """
    row = EpisodeRow
    with Session(database.engine) as session:
        last = session.scalar(
            select(func.max(row.sequence)).where(row.experiment_id == experiment_id)
        )
        if not last:
            return []
        size = -(-last // TREND_POINTS)
        group = (row.sequence - 1) // size
        points = session.execute(
            select(
                row.phase,
                func.min(row.sequence).label("first"),
                func.max(row.sequence).label("last"),
                func.count().label("games"),
                func.avg(row.outcome).label("outcome"),
                func.avg(case((row.outcome == 1, 1.0), else_=0.0)).label("win_rate"),
                func.avg(row.score).label("score"),
                func.avg(row.moves).label("moves"),
                (func.sum(row.decision_ms) / func.max(func.sum(row.moves), 1)).label("decision_ms"),
                func.avg(row.prompt_tokens + row.completion_tokens).label("tokens"),
            )
            .where(row.experiment_id == experiment_id)
            .group_by(group, row.phase)
            .order_by(func.min(row.sequence))
        )
        return [TrendPoint.model_validate(point._asdict()) for point in points]


def dashboard(database: Database) -> DashboardData:
    """Return the overall state of the application.

    Args:
        database: The application database.

    Returns:
        Totals, active agents and results by game.
    """
    with Session(database.engine) as session:
        session.connection().exec_driver_sql("BEGIN")
        kinds = {
            is_match: count
            for is_match, count in session.execute(
                select(ExperimentRow.kind == "match", func.count()).group_by(
                    ExperimentRow.kind == "match"
                )
            )
        }
        queued = session.scalar(select(func.count()).where(ExperimentRow.status == "queued")) or 0
        active = [
            _active(row)
            for row in session.scalars(
                select(ExperimentRow)
                .where(ExperimentRow.status.in_(ACTIVE))
                .order_by(ExperimentRow.created_at)
            )
        ]
        games = session.scalar(select(func.count()).select_from(EpisodeRow)) or 0
        results = [
            _result(row, phase, count, outcome)
            for row, phase, count, outcome in session.execute(
                select(
                    ExperimentRow,
                    EpisodeRow.phase,
                    func.count(),
                    func.avg(EpisodeRow.outcome),
                )
                .join(EpisodeRow, EpisodeRow.experiment_id == ExperimentRow.id)
                .where(ExperimentRow.kind != "match", EpisodeRow.phase.in_(_JUDGED))
                .group_by(ExperimentRow.id, EpisodeRow.phase)
                .order_by(ExperimentRow.created_at)
            )
        ]
    by_game: dict[str, list[AgentResult]] = {}
    for result in results:
        by_game.setdefault(result.game_id, []).append(result)
    judged = sum(result.games for result in results)
    return DashboardData(
        experiments=kinds.get(False, 0),
        games=games,
        queued=queued,
        active=active,
        outcome=_average(results) if judged else None,
        by_game=[_summary(game_id, items) for game_id, items in sorted(by_game.items())],
    )


def _average(results: list[AgentResult]) -> float:
    """Return the average outcome, weighted by the number of games.

    Args:
        results: Results of finished experiments.

    Returns:
        Average from 0 to 1.
    """
    return sum(r.outcome * r.games for r in results) / sum(r.games for r in results)


def _summary(game_id: str, results: list[AgentResult]) -> GameSummary:
    """Summarize the results of one game.

    Args:
        game_id: Identifier of the game.
        results: Results of finished experiments.

    Returns:
        Totals, the best reliable result and the history.
    """
    reliable = [result for result in results if result.games >= MIN_BEST_GAMES]
    # One result per experiment: after learning if it got that far.
    final = {result.experiment_id: result for result in results if result.phase == "baseline"}
    final |= {result.experiment_id: result for result in results if result.phase != "baseline"}
    history = sorted(final.values(), key=lambda result: result.created_at)
    return GameSummary(
        game_id=game_id,
        games=sum(result.games for result in results),
        outcome=_average(results),
        best=max(reliable, key=lambda result: result.outcome, default=None),
        history=history[-_HISTORY:],
    )


def _result(row: ExperimentRow, phase: str, games: int, outcome: float) -> AgentResult:
    """Describe one phase of an experiment with its settings.

    Args:
        row: The stored experiment.
        phase: Part of the experiment.
        games: Number of games in the phase.
        outcome: Average outcome in the phase.

    Returns:
        The average result of the phase.
    """
    config = row.config
    model = config.get("model")
    return AgentResult(
        experiment_id=row.id,
        name=row.name,
        created_at=row.created_at.replace(tzinfo=UTC),
        game_id=config["game_id"],
        difficulty=config["difficulty"],
        opponent_id=config.get("opponent_id"),
        agent_id=config["agent_id"],
        model=model["settings"]["model"] if model else None,
        phase=phase,
        games=games,
        outcome=outcome,
    )


def _active(row: ExperimentRow) -> ActiveAgent:
    """Describe an experiment that is running or paused.

    Args:
        row: The stored experiment.

    Returns:
        The experiment with its agents.
    """
    config = row.config
    players = config.get("players")
    return ActiveAgent(
        experiment_id=row.id,
        kind=row.kind,
        status=row.status,
        game_id=config["game_id"],
        agents=[p["agent_id"] for p in players] if players else [config["agent_id"]],
    )
