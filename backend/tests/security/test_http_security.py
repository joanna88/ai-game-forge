"""HTTP protection tests."""

import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from aigameforge.api.security import SESSION_COOKIE, SessionManager


@pytest.mark.parametrize("path", ["/api/system", "/api/session"])
def test_session_is_required(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401
    client.cookies.set(SESSION_COOKIE, "forged")
    assert client.get(path).status_code == 401


def test_login_sets_protected_cookie(client: TestClient, sessions: SessionManager) -> None:
    response = client.post("/api/session", json={"token": sessions.token})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert sessions.token not in response.headers["set-cookie"]
    assert client.get("/api/session").status_code == 204


@pytest.mark.parametrize("token", ["naïve", "x" * 43])
def test_wrong_token_is_rejected(client: TestClient, token: str) -> None:
    response = client.post("/api/session", json={"token": token})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_validation_error_does_not_echo_input(client: TestClient) -> None:
    response = client.post("/api/session", json={"token": "secret" * 50})
    assert response.status_code == 422
    assert response.json()["error"]["details"] == [
        {"field": "body.token", "problem": "string_too_long"}
    ]
    assert "secret" not in response.text


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "http://127.0.0.1:9999"])
def test_foreign_origin_cannot_change_data(
    client: TestClient, sessions: SessionManager, origin: str | None
) -> None:
    del client.headers["Origin"]
    headers = {"Origin": origin} if origin else {}
    response = client.post("/api/session", json={"token": sessions.token}, headers=headers)
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    ("host", "status"),
    [("evil.example", 400), ("127.0.0.1:8000", 200), ("localhost:1", 200), ("[::1]:8000", 200)],
)
def test_host_header_is_checked(client: TestClient, host: str, status: int) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == status


def test_declared_size_limit(client: TestClient) -> None:
    response = client.post("/api/session", content=b"x" * 2000)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


@pytest.mark.parametrize("length", ["9" * 5000, "-1", "1.5", "x"])
def test_strange_declared_size(client: TestClient, length: str) -> None:
    response = client.post("/api/session", content=b"{}", headers={"Content-Length": length})
    assert response.status_code == 413


def test_streamed_size_limit(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(4):
            yield b"x" * 500

    response = client.post(
        "/api/session", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


def test_security_headers(client: TestClient) -> None:
    page = client.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/health").headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/../data/aigameforge.db", "/%2e%2e/%2e%2e/etc/passwd"])
def test_page_route_never_serves_other_files(client: TestClient, path: str) -> None:
    assert client.get(path).text == "<title>page</title>"


def test_assets_block_path_traversal(client: TestClient) -> None:
    assert client.get("/assets/%2e%2e/index.html").status_code == 404


def test_number_of_sessions_is_limited() -> None:
    sessions = SessionManager()
    first = sessions.login(sessions.token)
    latest = [sessions.login(sessions.token) for _ in range(100)]
    assert not sessions.is_valid(first)
    assert all(sessions.is_valid(s) for s in latest)


def _routes(client: TestClient) -> list[tuple[str, str]]:
    """Return every method and path of the API, with sample values in the path."""
    found = []
    pending = list(client.app.routes)  # type: ignore[attr-defined]
    while pending:
        route = pending.pop()
        pending.extend(getattr(getattr(route, "original_router", None), "routes", []))
        path = getattr(route, "path", "")
        if path.startswith("/api/") and getattr(route, "methods", None):
            path = re.sub(r"\{episode_id\}", "1", path)
            path = re.sub(r"\{\w+\}", "11111111-1111-4111-8111-111111111111", path)
            found += [(method, path) for method in route.methods]
    return found


def test_every_address_is_protected(client: TestClient, sessions: SessionManager) -> None:
    routes = _routes(client)
    assert len(routes) > 30
    public = {("GET", "/api/health"), ("POST", "/api/session")}
    for method, path in routes:
        if (method, path) not in public:
            assert client.request(method, path).status_code == 401, (method, path)
    client.cookies.set(SESSION_COOKIE, sessions.login(sessions.token))
    for method, path in routes:
        if method != "GET":
            foreign = client.request(method, path, headers={"Origin": "http://127.0.0.1:3000"})
            assert foreign.status_code == 403, (method, path)


@pytest.mark.parametrize(
    "body",
    ["[" * 900, '{"token":' * 100, '{"token": NaN}', '"\\ud800"', "\x00", '{"token": 1e999}'],
)
def test_strange_bodies_are_refused(client: TestClient, body: str) -> None:
    response = client.post(
        "/api/session", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
