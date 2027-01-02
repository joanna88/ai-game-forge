"""Database and migration tests."""

import json
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text

from aigameforge.persistence.database import _MIGRATIONS, Database
from aigameforge.persistence.models import Base


def test_migration_from_empty_file_can_be_repeated(tmp_path: Path) -> None:
    database = Database(tmp_path / "100% new" / "lab.db")
    assert database.revision() is None
    database.migrate()
    database.migrate()
    assert database.revision() == "0005"
    database.close()


def test_connection_options(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db")
    with database.engine.connect() as connection:
        assert connection.scalar(text("PRAGMA journal_mode")) == "wal"
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
    database.close()


def test_tables_match_their_definitions(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db")
    database.migrate()
    with database.engine.connect() as connection:
        # SQLite reports FLOAT where the definitions say DOUBLE, so types are not compared.
        context = MigrationContext.configure(connection, opts={"compare_type": False})
        differences = compare_metadata(context, Base.metadata)
    database.close()
    assert differences == []


def test_games_from_the_previous_version_are_kept(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db")
    config = Config()
    config.set_main_option("script_location", str(_MIGRATIONS))
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0003")
        for experiment in ("a", "b"):
            connection.exec_driver_sql(
                "INSERT INTO experiments (id, created_at, status, error, config) VALUES "
                "(?, '2026-12-30 08:00:00', 'completed', '', '{}')",
                (experiment,),
            )
            connection.exec_driver_sql(
                "INSERT INTO strategy_versions VALUES (?, ?, NULL, 0, 'value', 'initial', '', "
                "NULL, 0, 0, '{}')",
                (experiment, experiment),
            )
            for number in range(3):
                connection.exec_driver_sql(
                    "INSERT INTO episodes (experiment_id, strategy_id, phase, number, player, "
                    "record, outcome, score, ending, moves, invalid_attempts, fallback_moves, "
                    "duration_ms) VALUES (?, ?, 'test', ?, 0, '{}', 1, 1, 'win', 3, 0, 0, 1)",
                    (experiment, experiment, number),
                )
    database.migrate()
    with database.engine.connect() as connection:
        rows = connection.exec_driver_sql(
            "SELECT experiment_id, number, sequence FROM episodes ORDER BY id"
        ).all()
        kinds = connection.exec_driver_sql("SELECT DISTINCT kind FROM experiments").scalars().all()
    database.close()
    assert [tuple(row) for row in rows] == [
        (name, number, number + 1) for name in ("a", "b") for number in range(3)
    ]
    assert kinds == ["learning"]


def test_old_agent_names_are_replaced(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db")
    config = Config()
    config.set_main_option("script_location", str(_MIGRATIONS))
    old = {
        "series": {"agent_id": "learning_value", "opponent_id": "rule_based", "seed": 1},
        "match": {"players": [{"agent_id": "human"}, {"agent_id": "learning_reflective"}]},
    }
    with database.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0004")
        for name, settings in old.items():
            connection.exec_driver_sql(
                "INSERT INTO experiments (id, created_at, status, error, config) VALUES "
                "(?, '2026-12-30 08:00:00', 'completed', '', ?)",
                (name, json.dumps(settings)),
            )
    database.migrate()
    with database.engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT id, config FROM experiments").all()
    database.close()
    assert {name: json.loads(settings) for name, settings in rows} == {
        "series": {"agent_id": "score_table", "opponent_id": "fixed_rules", "seed": 1},
        "match": {"players": [{"agent_id": "human"}, {"agent_id": "llm_notes"}]},
    }
