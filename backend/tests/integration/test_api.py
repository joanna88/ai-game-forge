"""Tests of the basic API and of serving the web page."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from aigameforge import __version__
from aigameforge.api.frontend import mount_frontend
from aigameforge.persistence.database import Database


def test_health_needs_no_session(client: TestClient) -> None:
    response = client.get("/api/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_system_reports_real_database(logged_in: TestClient) -> None:
    body = logged_in.get("/api/system").json()
    assert body["version"] == __version__
    assert body["database"] == {"status": "ok", "revision": "0004"}
    assert body["uptime_seconds"] >= 0


def test_system_reports_database_failure(
    logged_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_self: Database) -> str:
        raise OperationalError("SELECT", {}, Exception("disk"))

    monkeypatch.setattr(Database, "revision", fail)
    response = logged_in.get("/api/system")
    assert response.status_code == 200
    assert response.json()["database"] == {"status": "error", "revision": None}


def test_unexpected_error_hides_details(
    logged_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_self: Database) -> str:
        raise RuntimeError("secret details")

    monkeypatch.setattr(Database, "revision", fail)
    response = logged_in.get("/api/system")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text


def test_errors_share_one_format(client: TestClient) -> None:
    for response, status, code in [
        (client.get("/api/missing"), 404, "not_found"),
        (client.get("/api"), 404, "not_found"),
        (client.delete("/api/health"), 405, "method_not_allowed"),
    ]:
        assert response.status_code == status
        assert response.json()["error"].keys() == {"code", "message", "details"}
        assert response.json()["error"]["code"] == code


def test_page_views_and_assets(client: TestClient) -> None:
    for path in ("/", "/experiments"):
        assert "page" in client.get(path).text
    assert client.get("/assets/app.js").text == "1"
    assert client.get("/assets/missing.js").status_code == 404


def test_missing_build_adds_no_page(tmp_path: Path) -> None:
    app = FastAPI()
    before = len(app.routes)
    mount_frontend(app, tmp_path)
    assert len(app.routes) == before
