"""Behaviour when the disk, the database or a model fails."""

import stat
from collections.abc import Callable
from pathlib import Path
from threading import Timer
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from aigameforge import main as main_module
from aigameforge.agents.llm_agent import MAX_SILENT
from aigameforge.cli import run_command
from aigameforge.composition import Services, build_services
from aigameforge.config import Settings
from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.core.errors import AppError
from aigameforge.experiments.config import ModelChoice, SeriesConfig
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.execution import NOT_SAVED, execute
from aigameforge.experiments.storage import delete_old, old_results
from aigameforge.experiments.store import ExperimentStore
from aigameforge.llm import patience
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMSettings,
    LLMTimeoutError,
    LLMUnavailableError,
)
from aigameforge.llm.hub import ModelHub
from aigameforge.llm.ollama import OllamaProvider
from aigameforge.persistence import database as database_module
from aigameforge.persistence.database import Database
from aigameforge.persistence.models import ExperimentRow
from tests.fakes import Answer, FakeServer, FirstLegalProvider, Handler, ScriptedProvider
from tests.integration.test_experiments_api import wait_for

QUESTION = LLMRequest("m", "", "", 0, 10, timeout_seconds=30, seed=0)


def series(**changes: Any) -> SeriesConfig:
    """Return settings of a short series."""
    return SeriesConfig(game_id="tic_tac_toe", **({"agent_id": "random", "games": 5} | changes))


def with_model(**changes: Any) -> SeriesConfig:
    """Return settings of a series played by the fake model."""
    model = ModelChoice(provider="fake", settings=LLMSettings(model="fake"))
    return series(agent_id="llm", model=model, **changes)


def play(database: Database, config: SeriesConfig, *providers: LLMProvider) -> tuple[str, str]:
    """Run an experiment and return its status and error."""
    store = ExperimentStore(database)
    identifier = store.create(config)
    execute(identifier, store, ModelHub(providers), RunControl(), lambda *_: None)
    experiment = store.experiment(identifier)
    return experiment.status, experiment.error


# Disk and database


def test_almost_full_disk_stops_an_experiment_but_not_the_lab(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ExperimentStore(database)
    identifier = store.create(series())
    with monkeypatch.context() as full:
        full.setattr(database_module, "DISK_RESERVE", 10**18)
        execute(identifier, store, ModelHub([]), RunControl(), lambda *_: None)
        experiment = store.experiment(identifier)
        assert experiment.status == "failed"
        assert "disk space" in experiment.error
        with pytest.raises(AppError, match="disk space"):
            store.create(series())
        store.delete(identifier)
    assert play(database, series()) == ("completed", "")


def test_space_left_by_deleted_experiments_counts(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    play(database, series(games=1000, detail="full"))
    monkeypatch.setattr("shutil.disk_usage", lambda _: SimpleNamespace(free=0))
    monkeypatch.setattr(database_module, "DISK_RESERVE", 500_000)
    with pytest.raises(AppError):
        database.require_space()
    store = ExperimentStore(database)
    store.delete(store.experiments(matches=False, limit=1)[0].id)
    database.require_space()


def test_unrecorded_end_is_recorded_later(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aigameforge.experiments.manager._RETRY_SECONDS", 0.05)
    services: Services = build_services(database, ModelHub([]))
    finish = ExperimentStore.finish
    refused: list[str] = []

    def fail_once(store: ExperimentStore, identifier: str, *args: Any, **kwargs: Any) -> None:
        if not refused:
            refused.append(identifier)
            raise OperationalError("", {}, Exception("database or disk is full"))
        finish(store, identifier, *args, **kwargs)

    monkeypatch.setattr(ExperimentStore, "finish", fail_once)
    services.manager.start()
    try:
        first, second = services.manager.submit(series()), services.manager.submit(series())
        wait_for(lambda: services.store.experiment(second).status == "completed")
        assert services.store.experiment(first).status == "failed"
        assert services.store.experiment(first).error == NOT_SAVED
    finally:
        services.manager.close()


@pytest.mark.parametrize(
    ("message", "status", "code"),
    [("database or disk is full", 507, "disk_full"), ("database is locked", 503, "database_busy")],
)
def test_api_explains_database_errors(
    logged_in: TestClient, monkeypatch: pytest.MonkeyPatch, message: str, status: int, code: str
) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> None:
        raise OperationalError("SELECT secret", {}, Exception(message))

    monkeypatch.setattr(ExperimentStore, "experiments", fail)
    response = logged_in.get("/api/experiments")
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert "secret" not in response.text


def test_damaged_database_is_explained(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.data_dir.mkdir()
    settings.database_path.write_text("this is not a database " * 50)
    monkeypatch.setattr(main_module, "Settings", lambda: settings)
    with pytest.raises(SystemExit, match="cannot be opened"):
        main_module.main()
    assert run_command(settings, ["list"]) == 1
    assert "cannot be opened" in capsys.readouterr().err
    assert settings.database_path.read_text().startswith("this is not")  # left as it was


def test_newer_database_is_refused(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db")
    database.migrate()
    with database.engine.begin() as connection:
        connection.exec_driver_sql("UPDATE alembic_version SET version_num = '9999'")
    with pytest.raises(AppError, match="newer version"):
        database.migrate()
    database.close()


def test_unusable_data_directory_is_explained(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.data_dir.write_text("a file, not a directory")
    monkeypatch.setattr(main_module, "Settings", lambda: settings)
    with pytest.raises(SystemExit, match="data directory cannot be used"):
        main_module.main()


def test_other_users_cannot_read_results(database: Database) -> None:
    assert stat.S_IMODE(database.path.stat().st_mode) == 0o600


# Cleaning up


def test_cleanup_deletes_only_old_finished_experiments(
    logged_in: TestClient, settings: Settings
) -> None:
    app: Any = logged_in.app
    database: Database = app.state.database
    store = ExperimentStore(database)
    old = store.create(series(games=400, detail="full"), queued=False)
    new = store.create(series(), queued=False)
    for identifier in (old, new):
        execute(identifier, store, ModelHub([]), RunControl(), lambda *_: None)
    active = store.create(series(), queued=False)
    store.start(active)
    with Session(database.engine) as session, session.begin():
        long_ago = store.experiment(old).created_at.replace(year=2020, tzinfo=None)
        session.execute(
            update(ExperimentRow).where(ExperimentRow.id == old).values(finished_at=long_ago)
        )
    path = "/api/storage/old?kind=experiments&older_than_days=30"
    expected = {"experiments": 1, "games": 400}
    assert logged_in.get(path).json() == expected
    assert store.experiment(old)  # counting deletes nothing
    assert logged_in.delete(path).json() == expected
    assert {item.id for item in store.experiments(matches=False, limit=10)} == {new, active}

    before = logged_in.get("/api/storage").json()
    assert before["free_bytes"] > 0
    store.finish(active, "cancelled")
    assert old_results(database, "matches", 0).experiments == 0
    assert delete_old(database, "experiments", 0).experiments == 2
    after = logged_in.get("/api/storage").json()
    assert after["database_bytes"] < before["database_bytes"] / 2


def test_compacting_needs_space(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    play(database, series(games=300))
    store = ExperimentStore(database)
    store.delete(store.experiments(matches=False, limit=1)[0].id)
    size = database.size()
    monkeypatch.setattr(database_module, "DISK_RESERVE", 10**18)
    database.compact()
    assert database.size() == size


def test_cleaning_from_the_terminal(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_command(settings, ["run", "--games", "3"]) == 0
    assert run_command(settings, ["clean", "--older-than", "0"]) == 0
    assert "Would delete 1 experiments with 3 stored games" in capsys.readouterr().out
    assert run_command(settings, ["clean", "--older-than", "0", "--yes"]) == 0
    assert "Deleted 1" in capsys.readouterr().out
    assert run_command(settings, ["clean", "--older-than", "0"]) == 0
    assert "Would delete 0" in capsys.readouterr().out
    assert run_command(settings, ["clean", "--older-than", "-1"]) == 1


# Models


class SilentProvider(FirstLegalProvider):
    """Answer the first question, then never again."""

    asked = 0

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Count the question."""
        self.asked += 1
        if self.asked == 1:
            return super().generate(question, cancel)
        raise LLMTimeoutError


def test_silent_model_ends_the_experiment(database: Database) -> None:
    provider = SilentProvider()
    status, error = play(database, with_model(games=50), provider)
    assert status == "failed"
    assert "did not answer" in error
    assert provider.asked == 1 + MAX_SILENT


def test_short_break_of_a_server_is_survived(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(patience, "WAITS", (0.0, 0.0))

    class Restarting(FirstLegalProvider):
        asked = 0

        def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
            self.asked += 1
            if self.asked in (3, 4):
                raise LLMUnavailableError("gone", passing=True)
            return super().generate(question, cancel)

    assert play(database, with_model(), Restarting()) == ("completed", "")


def test_patience_has_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(patience, "WAITS", (0.0, 0.0))
    gone = LLMUnavailableError("gone", passing=True)
    provider = ScriptedProvider(gone, gone, gone, "late")
    with pytest.raises(LLMUnavailableError):
        patience.ask_patiently(provider, QUESTION, CancelToken())
    assert len(provider.requests) == 3

    missing = ScriptedProvider(LLMUnavailableError("no such model"), "late")
    with pytest.raises(LLMUnavailableError):
        patience.ask_patiently(missing, QUESTION, CancelToken())
    assert len(missing.requests) == 1


def test_waiting_for_a_server_can_be_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(patience, "WAITS", (60.0,))
    cancel = CancelToken()
    provider = ScriptedProvider(LLMUnavailableError("gone", passing=True), "late")
    Timer(0.05, cancel.cancel).start()
    with pytest.raises(RunCancelledError):
        patience.ask_patiently(provider, QUESTION, cancel)


def test_missing_and_broken_servers_may_come_back(serve: Callable[[Handler], FakeServer]) -> None:
    broken = serve(lambda _request: Answer(status=500, body=b"{}"))
    for url in ("http://127.0.0.1:9", broken.url):
        with pytest.raises(LLMUnavailableError) as caught:
            OllamaProvider(url).generate(QUESTION, CancelToken())
        assert caught.value.passing
    without_model = serve(lambda _request: Answer(status=404, body=b"{}"))
    with pytest.raises(LLMUnavailableError) as caught:
        OllamaProvider(without_model.url).generate(QUESTION, CancelToken())
    assert not caught.value.passing
