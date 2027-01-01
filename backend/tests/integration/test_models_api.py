"""Tests of the model management API."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigameforge.api.app import create_app
from aigameforge.api.model_routes import estimated_memory
from aigameforge.api.security import SessionManager
from aigameforge.config import Settings
from tests.conftest import ORIGIN
from tests.fakes import Answer, FakeServer, Handler, RecordedRequest

type Serve = Callable[[Handler], FakeServer]


def answers(received: RecordedRequest) -> Answer:
    """Behave like Ollama with a small and a huge model."""
    if received.path == "/api/chat":
        good = '{"action": "4", "reason": "Centre."}'
        text = good if received.json()["model"] == "small" else "I cannot decide"
        return Answer({"message": {"content": text}, "prompt_eval_count": 9, "eval_count": 2})
    models = [{"name": "small", "size": 1000}, {"name": "huge", "size": 10**15}]
    return Answer({"version": "1", "models": models if received.path == "/api/tags" else []})


@pytest.fixture
def with_models(settings: Settings, serve: Serve) -> Iterator[TestClient]:
    """Signed-in client of an application connected to a fake Ollama."""
    sessions = SessionManager()
    connected = settings.model_copy(update={"ollama_url": serve(answers).url})
    with TestClient(
        create_app(connected, sessions), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        client.post("/api/session", json={"token": sessions.token})
        yield client


def choice(model: str = "small", provider: str = "ollama") -> dict[str, object]:
    """Return a request body choosing a model."""
    return {"provider": provider, "settings": {"model": model, "temperature": 0.5}}


def test_session_is_required(client: TestClient) -> None:
    for method, path in (
        ("GET", "/api/models"),
        ("PUT", "/api/models/active"),
        ("POST", "/api/models/test"),
        ("POST", "/api/models/downloads/plan"),
        ("POST", "/api/models/downloads"),
        ("GET", "/api/models/downloads"),
        ("DELETE", "/api/models/downloads"),
    ):
        assert client.request(method, path).status_code == 401


def test_application_works_without_any_model(logged_in: TestClient) -> None:
    body = logged_in.get("/api/models").json()
    providers = {provider["id"]: provider for provider in body["providers"]}
    assert set(providers) == {"ollama", "transformers", "llama_server", "hf_cloud"}
    assert not providers["ollama"]["available"]
    assert "Start the Ollama application" in providers["ollama"]["message"]
    assert not providers["hf_cloud"]["available"]
    assert (body["active"], body["stored"]) == (None, [])
    assert body["total_memory_bytes"] > 10**9
    response = logged_in.post("/api/models/test", json=choice())
    assert (response.status_code, response.json()["error"]["code"]) == (503, "llm_unavailable")


def test_list_with_memory_warning(with_models: TestClient) -> None:
    small, huge = with_models.get("/api/models").json()["providers"][0]["models"]
    assert (small["memory_warning"], huge["memory_warning"]) == (False, True)
    assert small["estimated_memory_bytes"] == estimated_memory(1000)


def test_memory_is_unknown_in_a_container(settings: Settings) -> None:
    sessions = SessionManager()
    inside = settings.model_copy(update={"in_container": True})
    with TestClient(
        create_app(inside, sessions), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        client.post("/api/session", json={"token": sessions.token})
        assert client.get("/api/models").json()["total_memory_bytes"] is None


def test_active_model_is_remembered(with_models: TestClient) -> None:
    assert with_models.put("/api/models/active", json=choice()).status_code == 204
    changed = choice()
    changed["settings"] = {"model": "huge", "max_tokens": 10}
    assert with_models.put("/api/models/active", json=changed).status_code == 204
    active = with_models.get("/api/models").json()["active"]
    assert (active["provider"], active["settings"]["model"]) == ("ollama", "huge")
    assert active["settings"]["max_tokens"] == 10


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (choice("missing"), 404),
        (choice(provider="nobody"), 404),
        ({"provider": "ollama", "settings": {"model": "small", "temperature": 9}}, 422),
        ({"provider": "ollama", "settings": {"model": "small", "timeout_seconds": 0}}, 422),
        ({"provider": "ollama", "settings": {"model": "small", "max_tokens": 10**6}}, 422),
    ],
)
def test_invalid_choice(with_models: TestClient, body: dict[str, object], status: int) -> None:
    assert with_models.put("/api/models/active", json=body).status_code == status
    assert with_models.get("/api/models").json()["active"] is None


def test_test_query(with_models: TestClient) -> None:
    good = with_models.post("/api/models/test", json=choice()).json()
    assert (good["valid"], good["action"], good["reason"]) == (True, "4", "Centre.")
    assert (good["prompt_tokens"], good["completion_tokens"]) == (9, 2)
    bad = with_models.post("/api/models/test", json=choice("huge")).json()
    assert (bad["valid"], bad["action"], bad["error"]) == (False, None, "invalid_format")
    assert bad["response_excerpt"] == "I cannot decide"


def test_download_endpoints(with_models: TestClient, tmp_path: Path) -> None:
    assert with_models.get("/api/models/downloads").json()["state"] == "idle"
    assert with_models.delete("/api/models/downloads").status_code == 204
    response = with_models.post("/api/models/downloads/plan", json={"repo_id": "../../etc"})
    assert response.json()["error"]["code"] == "invalid_repo"
    consentless = with_models.post("/api/models/downloads", json={"repo_id": "lab/tiny"})
    assert consentless.status_code == 422
