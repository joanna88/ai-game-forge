"""Application settings read from environment variables and the `.env` file."""

from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Validated application settings.

    Every field can be changed with an `AIGAMEFORGE_` variable, e.g. `AIGAMEFORGE_PORT`.

    Values are checked once, when the application starts.

    Attributes:
        host: Address on which the server listens.
        port: Port on which the server listens.
        data_dir: Directory for the database and logs.
        log_level: Lowest level of entries recorded in the logs.
        max_request_bytes: Largest accepted size of a request.
        models_dir: Directory with downloaded models. By default `models` in `data_dir`.
        transformers_4bit: Whether the Transformers provider compresses models to 4 bits.
        ollama_url: Address of Ollama.
        llama_server_url: Address of `llama-server`, if the user runs it.
        hf_token: Hugging Face access token.
        hf_cloud_enabled: Whether the paid Hugging Face cloud may be used.
        hf_cloud_budget_usd: Spending limit in the Hugging Face cloud, in US dollars.
        in_container: Whether the application runs in Docker. Set by the image only.
        frontend_dir: Directory with the built web page.
        frontend_dev_url: Address of the Vite server during development.
    """

    model_config = SettingsConfigDict(
        env_prefix="AIGAMEFORGE_", env_file=PROJECT_ROOT / ".env", extra="ignore", frozen=True
    )

    host: Literal["127.0.0.1", "localhost", "::1"] = "127.0.0.1"
    port: int = Field(default=8000, ge=1024, le=65535)
    data_dir: Path = Path("data")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    max_request_bytes: int = Field(default=1_048_576, ge=1024, le=104_857_600)
    models_dir: Path | None = None
    transformers_4bit: bool = False
    ollama_url: str = "http://127.0.0.1:11434"
    llama_server_url: str | None = None
    hf_token: SecretStr | None = None
    hf_cloud_enabled: bool = False
    hf_cloud_budget_usd: float = Field(default=0.5, gt=0, le=1000)
    in_container: bool = False  # set by the Docker image only
    frontend_dir: Path = Path("frontend/dist")
    frontend_dev_url: Literal["http://127.0.0.1:5173"] | None = None

    @field_validator("data_dir", "frontend_dir")
    @classmethod
    def _resolve_from_project_root(cls, value: Path) -> Path:
        """Resolve a relative path against the project directory.

        Args:
            value: Path from the settings.

        Returns:
            An absolute path.
        """
        return (PROJECT_ROOT / value.expanduser()).resolve()

    @field_validator("models_dir")
    @classmethod
    def _resolve_models_dir(cls, value: Path | None) -> Path | None:
        """Resolve a relative path against the project directory.

        Args:
            value: Path from the settings, if there is one.

        Returns:
            An absolute path, or `None` when the setting is empty.
        """
        return (PROJECT_ROOT / value.expanduser()).resolve() if value else None

    @field_validator("ollama_url", "llama_server_url")
    @classmethod
    def _require_local_address(cls, value: str | None) -> str | None:
        """Accept only plain addresses of the local computer.

        Args:
            value: Address from the settings, if there is one.

        Returns:
            The address without a slash at the end, or `None` when it is not set.

        Raises:
            ValueError: When the address points elsewhere or has extra parts.
        """
        if value is None:
            return None
        parts = urlsplit(value)
        local = parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost", "::1"}
        if not local or parts.username or parts.path not in {"", "/"} or parts.query:
            raise ValueError("must be a local address such as http://127.0.0.1:11434")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _cloud_needs_token(self) -> Self:
        """Refuse a cloud that is turned on without a token.

        Returns:
            The unchanged settings.

        Raises:
            ValueError: When the token is missing.
        """
        if self.hf_cloud_enabled and not self.hf_token_value:
            raise ValueError("AIGAMEFORGE_HF_CLOUD_ENABLED needs AIGAMEFORGE_HF_TOKEN")
        return self

    @property
    def hf_token_value(self) -> str | None:
        """The Hugging Face token as plain text, or `None` when not set."""
        return self.hf_token.get_secret_value() if self.hf_token else None

    @property
    def models_path(self) -> Path:
        """Directory with downloaded models."""
        return self.models_dir or self.data_dir / "models"

    @property
    def database_path(self) -> Path:
        """Path of the database file."""
        return self.data_dir / "aigameforge.db"

    @property
    def log_path(self) -> Path:
        """Path of the log file."""
        return self.data_dir / "logs" / "aigameforge.log"

    @property
    def listen_host(self) -> str:
        """Address the server binds to.

        A container must accept connections from outside itself. Docker publishes the
        port only on the local computer, see `compose.yaml`.
        """
        return "0.0.0.0" if self.in_container else self.host  # noqa: S104

    def server_url(self, url: str) -> str:
        """Return the address of a local model server as seen by the application.

        Inside a container the local computer has a different name than outside.

        Args:
            url: Address from the settings.

        Returns:
            The same address, or the one of the host computer when run in a container.
        """
        if not self.in_container:
            return url
        port = urlsplit(url).port or 80
        return f"http://host.docker.internal:{port}"

    @property
    def backend_url(self) -> str:
        """Address of the backend on the local computer."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"

    @property
    def browser_url(self) -> str:
        """Address the user opens in the browser."""
        return self.frontend_dev_url or self.backend_url

    @property
    def allowed_origins(self) -> frozenset[str]:
        """Origins that are allowed to change data."""
        return frozenset({self.backend_url, self.browser_url})
