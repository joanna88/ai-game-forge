"""Models running in Ollama on the local computer."""

from typing import Any

from aigameforge.core.cancel import CancelToken
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMUnavailableError,
    ModelInfo,
    ProviderStatus,
)
from aigameforge.llm.http import Reply, fields, objects, request, whole

_STATUS_TIMEOUT = 3
_CONTEXT = 4096


class OllamaProvider(LLMProvider):
    """Talk to Ollama, which the user installs and starts."""

    id = "ollama"
    name = "Ollama"

    def __init__(self, url: str) -> None:
        """Take the address of Ollama.

        Args:
            url: Address of the server.
        """
        self._url = url

    def status(self) -> ProviderStatus:
        """Check whether Ollama responds.

        Returns:
            The version, or advice on what to do.
        """
        try:
            version = self._get("/api/version").get("version", "unknown")
        except LLMUnavailableError as error:
            return ProviderStatus(False, f"{error.message} Start the Ollama application.")
        return ProviderStatus(True, f"Version {version}")

    def list_models(self) -> list[ModelInfo]:
        """Return the models downloaded to Ollama.

        Returns:
            Models with their size, parameters and quantization.
        """
        loaded = {model.get("name") for model in objects(self._get("/api/ps").get("models"))}
        found = []
        for model in objects(self._get("/api/tags").get("models")):
            details = fields(model.get("details"))
            found.append(
                ModelInfo(
                    id=str(model.get("name")),
                    size_bytes=whole(model.get("size")),
                    parameters=str(details.get("parameter_size", "")),
                    quantization=str(details.get("quantization_level", "")),
                    context_length=whole(details.get("context_length")),
                    loaded=model.get("name") in loaded,
                )
            )
        return found

    def generate(self, request_: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Ask a model, with "thinking" turned off to save time and tokens.

        Args:
            request_: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The answer; its text is empty when the server sent none.

        Raises:
            LLMTimeoutError: When time ran out.
            LLMUnavailableError: When Ollama is off or does not have the model.
            RunCancelledError: When cancellation was requested.
        """
        payload: dict[str, object] = {
            "model": request_.model,
            "messages": [
                {"role": "system", "content": request_.system},
                {"role": "user", "content": request_.prompt},
            ],
            "stream": False,
            "think": False,
            "options": {
                "temperature": request_.temperature,
                "num_predict": request_.max_tokens,
                "seed": request_.seed % 2**31,
                "num_ctx": _CONTEXT + request_.max_tokens,
            },
        }
        if request_.json_schema:
            payload["format"] = request_.json_schema
        reply = request(
            "POST",
            f"{self._url}/api/chat",
            server=self.name,
            timeout=request_.timeout_seconds,
            payload=payload,
            cancel=cancel,
        )
        body = _checked(reply, request_.model)
        text = fields(body.get("message")).get("content")
        return LLMResponse(
            text if isinstance(text, str) else "",
            whole(body.get("prompt_eval_count")),
            whole(body.get("eval_count")),
        )

    def unload(self, model: str) -> None:
        """Ask Ollama to remove the model from memory.

        Args:
            model: Identifier of the model at the provider.
        """
        request(
            "POST",
            f"{self._url}/api/generate",
            server=self.name,
            timeout=10,
            payload={"model": model, "keep_alive": 0},
        )

    def _get(self, path: str) -> dict[str, Any]:
        """Read data from Ollama.

        Args:
            path: Path on the server.

        Returns:
            The decoded response.
        """
        return _checked(
            request("GET", self._url + path, server=self.name, timeout=_STATUS_TIMEOUT), ""
        )


def _checked(reply: Reply, model: str) -> dict[str, Any]:
    """Return the body of a successful reply, or explain the failure.

    Args:
        reply: Response of the server.
        model: Identifier of the model, used in the explanation.

    Returns:
        The decoded response.

    Raises:
        LLMUnavailableError: When the server reported an error.
    """
    if reply.status == 404 and model:
        raise LLMUnavailableError(f"Ollama does not have this model. Run: ollama pull {model}")
    if reply.status != 200:
        raise LLMUnavailableError(
            f"Ollama reported an error (HTTP {reply.status}).", passing=reply.status >= 500
        )
    return reply.json()
