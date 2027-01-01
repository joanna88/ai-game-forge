"""SQLite connection, migrations and disk space."""

import shutil
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.util import CommandError
from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.exc import DatabaseError

from aigameforge.core.errors import AppError

_MIGRATIONS = Path(__file__).parent / "migrations"
# Kept free so that a full disk never blocks recording how an experiment ended, or
# deleting old ones, which also needs some space.
DISK_RESERVE = 200_000_000
# An import or compacting holds the database for a while; a running game waits for it.
_BUSY_MS = 60_000


class Database:
    """The application database.

    Attributes:
        path: The database file.
        engine: SQLAlchemy engine, which opens connections.
    """

    def __init__(self, path: Path) -> None:
        """Prepare a connection to the file at `path`. Its directory is created if needed.

        Args:
            path: The database file.
        """
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(URL.create("sqlite", database=str(path)))
        event.listen(self.engine, "connect", _configure_connection)

    def migrate(self) -> None:
        """Bring the database structure up to the latest version.

        Called at every start, so a database from an older version is updated automatically.

        Raises:
            AppError: When the file is damaged or comes from a newer application.
        """
        config = Config()
        config.set_main_option("script_location", str(_MIGRATIONS).replace("%", "%%"))
        try:
            with self.engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
        except CommandError as error:
            raise AppError(
                "database_too_new", f"{self.path} comes from a newer version of the application."
            ) from error
        except DatabaseError as error:
            raise AppError(
                "database_unusable",
                f"The database {self.path} cannot be opened ({error.orig}). "
                "If it is damaged, move it elsewhere or restore a copy.",
            ) from error
        self.path.chmod(0o600)  # results and prompts are nobody else's business

    def require_space(self) -> None:
        """Refuse to store more when the disk is almost full.

        Checked before results are stored, because running out of space while writing is worse.

        Raises:
            AppError: When less than the reserve is left.
        """
        free = shutil.disk_usage(self.path.parent).free
        if free < DISK_RESERVE and free + self._unused() < DISK_RESERVE:
            raise AppError(
                "disk_full",
                f"Less than {DISK_RESERVE // 1_000_000} MB of disk space is left. "
                "Delete old experiments or free some space.",
                507,
            )

    def _unused(self) -> int:
        """Return the space inside the file left by deleted data; new data goes there first.

        Returns:
            Size in bytes.
        """
        with self.engine.connect() as connection:
            pages = connection.exec_driver_sql("PRAGMA freelist_count").scalar_one()
            return int(pages * connection.exec_driver_sql("PRAGMA page_size").scalar_one())

    def size(self) -> int:
        """Return the size of the database on the disk, in bytes.

        Returns:
            The size with the auxiliary files of SQLite.
        """
        files = (self.path, self.path.with_name(self.path.name + "-wal"))
        return sum(file.stat().st_size for file in files if file.exists())

    def compact(self) -> None:
        """Give unused space back to the disk, if there is room for the temporary copy."""
        if shutil.disk_usage(self.path.parent).free < 2 * self.size() + DISK_RESERVE:
            return
        with self.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.exec_driver_sql("VACUUM")
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")

    def revision(self) -> str | None:
        """Return the structure version, which also checks that the database responds.

        Returns:
            The version, or `None` for a database without any structure.
        """
        with self.engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()

    def close(self) -> None:
        """Close all connections."""
        self.engine.dispose()


def _configure_connection(connection: Any, _record: object) -> None:
    """Turn on WAL mode, foreign keys and waiting for a busy database.

    Args:
        connection: The new connection.
        _record: Not used; required by SQLAlchemy.
    """
    cursor = connection.cursor()
    for pragma in (
        f"busy_timeout={_BUSY_MS}",
        "journal_mode=WAL",
        "foreign_keys=ON",
        "journal_size_limit=50000000",
    ):
        cursor.execute(f"PRAGMA {pragma}")
    cursor.close()
