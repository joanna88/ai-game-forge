"""Shared test fixtures."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigameforge.api.app import create_app
from aigameforge.api.security import SessionManager
from aigameforge.config import Settings
from aigameforge.persistence.database import Database
from tests.fakes import FakeServer, Handler

ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate tests from the user's `.env` file and variables."""
    import os

    for name in [n for n in os.environ if n.startswith("AIGAMEFORGE_")]:
        monkeypatch.delenv(name)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setattr("sys.argv", ["aigameforge"])


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with data and the web page in a temporary directory."""
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("<title>page</title>")
    (site / "assets" / "app.js").write_text("1")
    return Settings(
        data_dir=tmp_path / "data",
        frontend_dir=site,
        max_request_bytes=1024,
        ollama_url="http://127.0.0.1:9",  # nothing listens here
    )


@pytest.fixture
def sessions() -> SessionManager:
    """Session manager whose token the tests know."""
    return SessionManager()


@pytest.fixture
def client(settings: Settings, sessions: SessionManager) -> Iterator[TestClient]:
    """Client without a session that sends a valid Origin header."""
    app = create_app(settings, sessions)
    with TestClient(
        app, base_url=ORIGIN, headers={"Origin": ORIGIN}, raise_server_exceptions=False
    ) as test_client:
        yield test_client


@pytest.fixture
def logged_in(client: TestClient, sessions: SessionManager) -> TestClient:
    """Client with a valid session."""
    assert client.post("/api/session", json={"token": sessions.token}).status_code == 204
    return client


@pytest.fixture
def serve() -> Iterator[Callable[[Handler], FakeServer]]:
    """Factory of fake HTTP servers, all closed after the test."""
    servers: list[FakeServer] = []

    def start(handler: Handler) -> FakeServer:
        servers.append(FakeServer(handler))
        return servers[-1]

    yield start
    for server in servers:
        server.close()


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    """An empty migrated database."""
    database = Database(tmp_path / "lab.db")
    database.migrate()
    yield database
    database.close()
