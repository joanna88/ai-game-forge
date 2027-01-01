"""Computing metrics of stored games inside the database."""

from typing import Any

from sqlalchemy import Row, case, func, select
from sqlalchemy.orm import Session

from aigameforge.games.registry import create_game
from aigameforge.metrics.summary import SeriesMetrics, wilson
from aigameforge.persistence.models import EpisodeRow, ExperimentRow


def phase_metrics(session: Session, experiment_id: str) -> dict[str, SeriesMetrics]:
    """Return metrics of every phase of an experiment that has games.

    Args:
        session: Open database session.
        experiment_id: Identifier of the experiment.

    Returns:
        Metrics by name of the phase.
    """
    row = EpisodeRow
    totals = session.execute(
        select(
            row.phase,
            func.count().label("games"),
            func.avg(row.outcome).label("outcome"),
            func.sum(case((row.outcome == 1, 1), else_=0)).label("wins"),
            func.sum(case((row.outcome == 0.5, 1), else_=0)).label("draws"),
            func.avg(row.score).label("score"),
            func.avg(row.reward).label("reward"),
            func.sum(row.moves).label("moves"),
            func.sum(row.invalid_attempts).label("invalid"),
            func.sum(row.fallback_moves).label("fallback"),
            func.sum(row.decision_ms).label("decision_ms"),
            func.avg(row.duration_ms).label("game_ms"),
            func.sum(row.prompt_tokens).label("prompt_tokens"),
            func.sum(row.completion_tokens).label("completion_tokens"),
        )
        .where(row.experiment_id == experiment_id)
        .group_by(row.phase)
    )
    endings = _endings(session, experiment_id)
    can_draw = _players(session, experiment_id) == 2
    return {
        values.phase: _metrics(values, endings[values.phase], can_draw=can_draw)
        for values in totals
    }


def _metrics(
    values: Row[*tuple[Any, ...]], endings: dict[str, int], *, can_draw: bool
) -> SeriesMetrics:
    """Turn sums from the database into metrics of one phase.

    Args:
        values: Sums and averages computed by the database.
        endings: Numbers of games by reason of the end.
        can_draw: Whether the game can end in a draw.

    Returns:
        Averages and shares, ready to be shown.
    """
    low, high = wilson(values.outcome, values.games)
    moves = values.moves or 0
    return SeriesMetrics(
        games=values.games,
        outcome=values.outcome,
        low=low,
        high=high,
        wins=values.wins,
        draws=values.draws if can_draw else 0,
        score=values.score,
        reward=values.reward,
        moves=moves / values.games,
        total_moves=moves,
        invalid_attempts=values.invalid,
        fallback_share=values.fallback / moves if moves else 0,
        decision_ms=values.decision_ms / moves if moves else 0,
        game_ms=values.game_ms,
        prompt_tokens=values.prompt_tokens,
        completion_tokens=values.completion_tokens,
        endings=endings,
    )


def _endings(session: Session, experiment_id: str) -> dict[str, dict[str, int]]:
    """Count the reasons why games ended, separately for every phase.

    Args:
        session: Open database session.
        experiment_id: Identifier of the experiment.

    Returns:
        Numbers of games by phase and reason.
    """
    row = EpisodeRow
    endings: dict[str, dict[str, int]] = {}
    for phase, ending, count in session.execute(
        select(row.phase, row.ending, func.count())
        .where(row.experiment_id == experiment_id)
        .group_by(row.phase, row.ending)
        .order_by(row.ending)
    ):
        endings.setdefault(phase, {})[ending] = count
    return endings


def _players(session: Session, experiment_id: str) -> int:
    """Return the number of players in the game of an experiment.

    Args:
        session: Open database session.
        experiment_id: Identifier of the experiment.

    Returns:
        1 or 2.
    """
    game_id = session.scalar(
        select(ExperimentRow.config["game_id"].as_string()).where(ExperimentRow.id == experiment_id)
    )
    return create_game(game_id).spec.players if game_id else 1
