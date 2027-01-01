"""How much disk space the results use, and deleting old experiments."""

import shutil
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from aigameforge.experiments.records import ACTIVE
from aigameforge.persistence.database import Database
from aigameforge.persistence.models import EpisodeRow, ExperimentRow

type OldKind = Literal["experiments", "matches"]


class StorageView(BaseModel):
    """Space on the disk.

    Attributes:
        database_bytes: Size of the database with all results.
        free_bytes: Free space on the same disk.
    """

    database_bytes: int
    free_bytes: int


class OldResults(BaseModel):
    """What a cleanup would delete, or has deleted.

    Attributes:
        experiments: Number of experiments or Playground games.
        games: Number of stored games in them.
    """

    experiments: int
    games: int


def storage(database: Database) -> StorageView:
    """Return the space used by results. Models are listed in the Model Manager.

    Args:
        database: The application database.

    Returns:
        Both sizes in bytes.
    """
    return StorageView(
        database_bytes=database.size(), free_bytes=shutil.disk_usage(database.path.parent).free
    )


def old_results(database: Database, kind: OldKind, older_than_days: int) -> OldResults:
    """Count finished experiments or Playground games older than the given number of days.

    Args:
        database: The application database.
        kind: Whether to use experiments or Playground games.
        older_than_days: Smallest age in days.

    Returns:
        The number of experiments and their games.
    """
    old = _old(kind, older_than_days)
    with Session(database.engine) as session:
        return OldResults(
            experiments=session.scalar(select(func.count()).select_from(ExperimentRow).where(*old))
            or 0,
            games=session.scalar(
                select(func.count())
                .select_from(EpisodeRow)
                .join(ExperimentRow, ExperimentRow.id == EpisodeRow.experiment_id)
                .where(*old)
            )
            or 0,
        )


def delete_old(database: Database, kind: OldKind, older_than_days: int) -> OldResults:
    """Delete finished experiments with their games and strategies, then shrink the database.

    The file is not shrunk while something is running or when the disk has no room for the
    copy that shrinking needs. The freed space is then used by the next experiments.

    Args:
        database: The application database.
        kind: Whether to use experiments or Playground games.
        older_than_days: Smallest age in days.

    Returns:
        The number of deleted experiments and games.
    """
    found = old_results(database, kind, older_than_days)
    if found.experiments:
        with Session(database.engine) as session, session.begin():
            session.execute(delete(ExperimentRow).where(*_old(kind, older_than_days)))
    with Session(database.engine) as session:
        busy = session.scalar(select(func.count()).where(ExperimentRow.status.in_(ACTIVE)))
    if not busy:
        database.compact()
    return found


def _old(kind: OldKind, older_than_days: int) -> tuple[ColumnElement[Any], ...]:
    """Return conditions met by finished experiments of a kind and age.

    Args:
        kind: Whether to use experiments or Playground games.
        older_than_days: Smallest age in days.

    Returns:
        Conditions for a query.
    """
    limit = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=older_than_days)
    matches = ExperimentRow.kind == "match"
    return (
        matches if kind == "matches" else ~matches,
        ExperimentRow.finished_at.is_not(None),
        ExperimentRow.finished_at <= limit,
        ExperimentRow.status.not_in((*ACTIVE, "queued", "created")),
    )
