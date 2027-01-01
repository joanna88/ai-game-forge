"""Settings tests."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from aigameforge.composition import build_model_services
from aigameforge.config import PROJECT_ROOT, Settings


def test_defaults_are_local_and_inside_project() -> None:
    settings = Settings()
    assert settings.host == "127.0.0.1"
    assert settings.database_path == PROJECT_ROOT / "data" / "aigameforge.db"
    assert settings.allowed_origins == {"http://127.0.0.1:8000"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("HOST", "0.0.0.0"),  # noqa: S104 - has to be rejected
        ("PORT", "80"),
        ("PORT", "abc"),
        ("LOG_LEVEL", "LOUD"),
        ("MAX_REQUEST_BYTES", "0"),
        ("FRONTEND_DEV_URL", "https://example.com"),
        ("OLLAMA_URL", "http://192.168.0.5:11434"),
        ("OLLAMA_URL", "http://127.0.0.1@evil.example"),
        ("OLLAMA_URL", "file:///etc/passwd"),
        ("LLAMA_SERVER_URL", "http://localhost.evil.example"),
        ("HF_CLOUD_ENABLED", "true"),  # without a token
        ("HF_CLOUD_BUDGET_USD", "0"),
    ],
)
def test_invalid_values_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(f"AIGAMEFORGE_{name}", value)
    with pytest.raises(ValidationError):
        Settings()


def test_env_file_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AIGAMEFORGE_PORT=9000\n")
    monkeypatch.setitem(Settings.model_config, "env_file", env_file)
    assert Settings().backend_url == "http://127.0.0.1:9000"


def test_example_file_matches_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = Settings()
    monkeypatch.setitem(Settings.model_config, "env_file", PROJECT_ROOT / ".env.example")
    assert Settings() == defaults


def test_ipv6_and_dev_urls() -> None:
    settings = Settings(host="::1", frontend_dev_url="http://127.0.0.1:5173")
    assert settings.allowed_origins == {"http://[::1]:8000", "http://127.0.0.1:5173"}
    assert settings.browser_url == "http://127.0.0.1:5173"


def test_cloud_token_is_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIGAMEFORGE_HF_TOKEN", "hf_private")
    monkeypatch.setenv("AIGAMEFORGE_HF_CLOUD_ENABLED", "true")
    settings = Settings()
    assert settings.hf_token_value == "hf_private"
    assert "hf_private" not in repr(settings)


def test_container_reaches_servers_on_this_computer() -> None:
    settings = Settings()
    assert settings.listen_host == "127.0.0.1"
    assert settings.server_url(settings.ollama_url) == "http://127.0.0.1:11434"
    inside = Settings(in_container=True)
    assert inside.listen_host == "0.0.0.0"  # noqa: S104
    assert inside.server_url(inside.ollama_url) == "http://host.docker.internal:11434"
    assert inside.browser_url == "http://127.0.0.1:8000"
    names = {provider.id for provider in build_model_services(inside).hub.providers()}
    assert names == {"ollama", "llama_server", "hf_cloud"}


def test_models_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert Settings().models_path == PROJECT_ROOT / "data" / "models"
    monkeypatch.setenv("AIGAMEFORGE_MODELS_DIR", str(tmp_path))
    assert Settings().models_path == tmp_path.resolve()
