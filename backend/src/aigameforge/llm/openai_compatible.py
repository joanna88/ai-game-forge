"""Servers with an OpenAI-style API: llama-server and the Hugging Face cloud."""

import time
from collections.abc import Mapping
from threading import Lock
from typing import Any

from aigameforge.core.cancel import CancelToken
from aigameforge.core.errors import AppError
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    LLMUnavailableError,
    ModelInfo,
    ProviderStatus,
)
from aigameforge.llm.http import Reply, fields, objects, request, whole

_STATUS_TIMEOUT = 10
_ERRORS = {
    401: "refused the token",
    402: "requires credits on the account",
    403: "refused access",
    404: "does not have this model",
}


def _payload(question: LLMRequest, *, structured: bool) -> dict[str, object]:
    """Build a chat request.

    Args:
        question: The question with its limits.
        structured: Whether the model supports JSON schemas.

    Returns:
        The body of the request.
    """
    payload: dict[str, object] = {
        "model": question.model,
        "messages": [
            {"role": "system", "content": question.system},
            {"role": "user", "content": question.prompt},
        ],
        "temperature": question.temperature,
        "max_tokens": question.max_tokens,
        "seed": question.seed % 2**31,
        "stream": False,
    }
    if structured and question.json_schema:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "move", "schema": question.json_schema},
        }
    return payload


def _checked(reply: Reply, server: str) -> dict[str, Any]:
    """Return the body of a successful reply, or explain the failure.

    Args:
        reply: Response of the server.
        server: Name of the server shown in errors.

    Returns:
        The decoded response.

    Raises:
        LLMUnavailableError: When the server reported an error.
    """
    if reply.status != 200:
        reason = _ERRORS.get(reply.status, "reported an error")
        raise LLMUnavailableError(f"{server} {reason} (HTTP {reply.status}).")
    return reply.json()


def _response(body: Mapping[str, Any]) -> LLMResponse:
    """Read the text and token counts, any of which may be missing.

    Args:
        body: The decoded response.

    Returns:
        The answer; its text is empty when the server sent none.
    """
    choices = objects(body.get("choices"))
    text = fields(choices[0].get("message")).get("content") if choices else None
    usage = fields(body.get("usage"))
    return LLMResponse(
        text if isinstance(text, str) else "",
        whole(usage.get("prompt_tokens")),
        whole(usage.get("completion_tokens")),
    )


class LlamaServerProvider(LLMProvider):
    """Talk to a `llama-server` started by the user with a GGUF file."""

    id = "llama_server"
    name = "llama-server"

    def __init__(self, url: str | None) -> None:
        """Take the server address, or `None` when it is not configured.

        Args:
            url: Address of the server, or `None` when it is not configured.
        """
        self._url = url

    def status(self) -> ProviderStatus:
        """Check whether the server responds.

        Returns:
            The state, or advice on what to do.
        """
        if self._url is None:
            return ProviderStatus(
                False, "Not configured. Set AIGAMEFORGE_LLAMA_SERVER_URL in .env."
            )
        try:
            self.list_models()
        except (LLMUnavailableError, LLMTimeoutError) as error:
            return ProviderStatus(False, error.message)
        return ProviderStatus(True, "Running")

    def list_models(self) -> list[ModelInfo]:
        """Return the model loaded by the server.

        Returns:
            A list with one model.
        """
        reply = request("GET", self._address("/v1/models"), server=self.name, timeout=3)
        found = []
        for item in objects(_checked(reply, self.name).get("data")):
            meta = fields(item.get("meta"))
            found.append(
                ModelInfo(
                    id=str(item.get("id")),
                    size_bytes=whole(meta.get("size")),
                    context_length=whole(meta.get("n_ctx_train")),
                    loaded=True,
                )
            )
        return found

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Ask the model loaded by the server.

        Args:
            question: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The answer; its text is empty when the server sent none.

        Raises:
            LLMTimeoutError: When time ran out.
            LLMUnavailableError: When the server is off or reported an error.
            RunCancelledError: When cancellation was requested.
        """
        payload = _payload(question, structured=True)
        payload["chat_template_kwargs"] = {"enable_thinking": False}
        reply = request(
            "POST",
            self._address("/v1/chat/completions"),
            server=self.name,
            timeout=question.timeout_seconds,
            payload=payload,
            cancel=cancel,
        )
        return _response(_checked(reply, self.name))

    def _address(self, path: str) -> str:
        """Build a full address on the server.

        Args:
            path: Path on the server.

        Returns:
            The address.

        Raises:
            LLMUnavailableError: When no server is configured.
        """
        if self._url is None:
            raise LLMUnavailableError("llama-server is not configured.")
        return self._url + path


class BudgetExceededError(AppError):
    """The next question could exceed the spending limit."""

    def __init__(self, limit: float) -> None:
        """Create an error that names the limit.

        Args:
            limit: The spending limit in US dollars.
        """
        super().__init__(
            "budget_exceeded", f"The cloud spending limit of ${limit:g} has been reached.", 402
        )


class CloudBudget:
    """Spending limit. Each question reserves its highest possible cost first.

    After the answer the reservation is replaced with the actual cost. The limit cannot be
    exceeded even by the last question.

    Attributes:
        limit: The spending limit in US dollars.
    """

    def __init__(self, limit: float) -> None:
        """Take the limit in US dollars.

        Args:
            limit: The spending limit in US dollars.
        """
        self.limit = limit
        self._spent = 0.0
        self._lock = Lock()

    @property
    def spent(self) -> float:
        """US dollars spent so far. Includes reservations, so it never understates."""
        with self._lock:
            return self._spent

    def reserve(self, cost: float) -> None:
        """Set aside the highest possible cost of a question.

        Args:
            cost: Highest possible cost in US dollars.

        Raises:
            BudgetExceededError: When it does not fit in the limit.
        """
        with self._lock:
            if self._spent + cost > self.limit:
                raise BudgetExceededError(self.limit)
            self._spent += cost

    def settle(self, reserved: float, actual: float) -> None:
        """Replace a reservation with the actual cost.

        Args:
            reserved: Amount set aside earlier for this question.
            actual: Real cost of the answer in US dollars.
        """
        with self._lock:
            self._spent += actual - reserved


class HuggingFaceCloudProvider(LLMProvider):
    """Talk to paid models hosted through Hugging Face Inference Providers.

    A model identifier always names the company that runs it, for example
    `google/gemma-3-12b-it:deepinfra`. Automatic routing could change it between
    games and distort comparisons.

    Attributes:
        budget: Spending since the start of the application.
    """

    id = "hf_cloud"
    name = "Hugging Face cloud"
    is_cloud = True

    CATALOGUE_SECONDS = 600
    RETRY_STATUSES = frozenset({429, 502, 503})
    RETRY_DELAY = 1.0

    def __init__(
        self,
        token: str | None,
        budget: CloudBudget,
        *,
        enabled: bool,
        url: str = "https://router.huggingface.co",
    ) -> None:
        """Configure access. Nothing is sent while the cloud is disabled.

        Args:
            token: Hugging Face token, if there is one.
            budget: The spending limit.
            enabled: Whether the user has turned the cloud on.
            url: Address of the service.
        """
        self._token = token
        self._url = url
        self._enabled = enabled and bool(token)
        self._catalogue: dict[str, tuple[ModelInfo, bool]] = {}
        self._fetched_at = 0.0
        self.budget = budget

    def status(self) -> ProviderStatus:
        """Report whether the cloud is on and how much has been spent.

        Returns:
            The state with the money spent, or advice on how to turn it on.
        """
        if not self._enabled:
            return ProviderStatus(
                False, "Off. Turn it on with AIGAMEFORGE_HF_CLOUD_ENABLED in .env."
            )
        spent, limit = self.budget.spent, self.budget.limit
        return ProviderStatus(
            True, f"Paid service. Spent ${spent:.4f} of ${limit:g} since the application started."
        )

    def list_models(self) -> list[ModelInfo]:
        """Return hosted text models with known prices.

        Returns:
            Models with prices, sorted by name.
        """
        return [info for info, _structured in self._load_catalogue().values()]

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Ask a hosted model within the spending limit.

        Args:
            question: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The answer; its text is empty when the server sent none.

        Raises:
            BudgetExceededError: When the question could exceed the limit.
            LLMTimeoutError: When time ran out.
            LLMUnavailableError: When the cloud is off, refused or does not know the model.
            RunCancelledError: When cancellation was requested.
        """
        deadline = time.monotonic() + question.timeout_seconds
        if question.model not in self._load_catalogue():
            raise LLMUnavailableError(
                "This cloud model is unknown. Choose one from the list, with its host company."
            )
        info, structured = self._load_catalogue()[question.model]
        # A token is at least one byte, so the number of bytes is a safe upper bound.
        most_prompt = len((question.system + question.prompt).encode()) + 200
        reserved = _cost(info, most_prompt, question.max_tokens)
        self.budget.reserve(reserved)
        payload = _payload(question, structured=structured)
        delay = self.RETRY_DELAY
        while True:
            # After a timeout or cancellation the reservation stays: it may have been billed.
            reply = self._call(
                "POST", "/v1/chat/completions", deadline - time.monotonic(), payload, cancel
            )
            remaining = deadline - time.monotonic()
            if reply.status not in self.RETRY_STATUSES or remaining <= delay:
                break
            time.sleep(delay)
            delay *= 2
        if reply.status != 200:
            self.budget.settle(reserved, 0)
        response = _response(_checked(reply, self.name))
        if response.prompt_tokens is not None and response.completion_tokens is not None:
            self.budget.settle(
                reserved, _cost(info, response.prompt_tokens, response.completion_tokens)
            )
        return response

    def _load_catalogue(self) -> dict[str, tuple[ModelInfo, bool]]:
        """Return models by identifier, with their support for JSON schemas.

        Returns:
            For each identifier, the model and whether it supports JSON schemas.

        Raises:
            LLMUnavailableError: When the cloud is off or does not respond.
        """
        if not self._enabled:
            raise LLMUnavailableError("The Hugging Face cloud is turned off.")
        if self._catalogue and time.monotonic() - self._fetched_at < self.CATALOGUE_SECONDS:
            return self._catalogue
        reply = self._call("GET", "/v1/models", _STATUS_TIMEOUT)
        catalogue = {}
        for model in objects(_checked(reply, self.name).get("data")):
            for host in objects(model.get("providers")):
                pricing = fields(host.get("pricing"))
                prices = pricing.get("input"), pricing.get("output")
                if host.get("status") != "live" or not all(
                    isinstance(p, int | float) and p >= 0 for p in prices
                ):
                    continue
                info = ModelInfo(
                    id=f"{model.get('id')}:{host.get('provider')}",
                    quantization=str(host.get("quantization") or ""),
                    context_length=whole(host.get("context_length")),
                    input_price=prices[0],
                    output_price=prices[1],
                )
                catalogue[info.id] = (info, bool(host.get("supports_structured_output")))
        self._catalogue = catalogue
        self._fetched_at = time.monotonic()
        return catalogue

    def _call(
        self,
        method: str,
        path: str,
        timeout: float,
        payload: Mapping[str, object] | None = None,
        cancel: CancelToken | None = None,
    ) -> Reply:
        """Send a request with the access token.

        Args:
            method: HTTP method.
            path: Path on the server.
            timeout: Seconds allowed for the whole request.
            payload: Data sent as JSON, if any.
            cancel: Cancellation signal, if the request can be cancelled.

        Returns:
            The status and the body.
        """
        return request(
            method,
            self._url + path,
            server=self.name,
            timeout=timeout,
            payload=payload,
            headers={"Authorization": f"Bearer {self._token}"},
            cancel=cancel,
        )


def _cost(model: ModelInfo, prompt_tokens: int, completion_tokens: int) -> float:
    """Return the price of a question in US dollars.

    Args:
        model: The model with its prices.
        prompt_tokens: Number of tokens in the question.
        completion_tokens: Number of tokens in the answer.

    Returns:
        The price in US dollars.
    """
    return (
        prompt_tokens * (model.input_price or 0) + completion_tokens * (model.output_price or 0)
    ) / 1_000_000
