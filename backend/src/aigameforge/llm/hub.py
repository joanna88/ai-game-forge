"""One place that gives access to all providers and keeps one model in memory."""

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from threading import Lock

from aigameforge.core.cancel import CancelToken
from aigameforge.core.errors import AppError
from aigameforge.llm.base import LLMProvider, LLMRequest, LLMResponse, ModelInfo, ProviderStatus

_logger = logging.getLogger(__name__)
_POLL_SECONDS = 0.05


@dataclass(frozen=True, slots=True)
class TypicalAnswer:
    """Smoothed measurements of a model's recent answers.

    Used to estimate the time and cost of an experiment.

    Attributes:
        seconds: Time of an answer.
        prompt_tokens: Tokens in a question, or `None` when unknown.
        completion_tokens: Tokens in an answer, or `None` when unknown.
        with_loading: Whether the time includes loading the model, so it is too long.
    """

    seconds: float
    prompt_tokens: float | None
    completion_tokens: float | None
    with_loading: bool = False


class ModelHub:
    """Available providers sharing one queue to the models.

    One question is answered at a time and one local model stays in memory, because a small
    computer could not manage more.
    """

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        """Take all providers, also those that cannot be used right now.

        Args:
            providers: All providers known to the application.
        """
        self._providers = {provider.id: _SharedProvider(provider, self) for provider in providers}
        self._busy = Lock()
        self._last: tuple[LLMProvider, str] | None = None
        self._typical: dict[tuple[str, str], TypicalAnswer] = {}

    def providers(self) -> tuple[LLMProvider, ...]:
        """Return all providers.

        Returns:
            Providers that share one queue.
        """
        return tuple(self._providers.values())

    def get(self, provider_id: str) -> LLMProvider:
        """Return a provider that waits for its turn before asking a model.

        Args:
            provider_id: Identifier of the provider, e.g. `ollama`.

        Returns:
            The provider with the same interface as the original one.

        Raises:
            AppError: When there is no such provider.
        """
        if provider_id not in self._providers:
            raise AppError("unknown_provider", "There is no such model provider.", 404)
        return self._providers[provider_id]

    def generate(
        self, provider: LLMProvider, question: LLMRequest, cancel: CancelToken
    ) -> LLMResponse:
        """Ask a model once no other question is being answered.

        Waiting does not use up the question's time limit; it ends because every
        question before it has a limit of its own.

        Args:
            provider: Access to the model.
            question: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The answer of the model.
        """
        while not self._busy.acquire(timeout=_POLL_SECONDS):
            cancel.raise_if_cancelled()
        try:
            loading = self._last != (provider, question.model) and not provider.is_cloud
            self._make_room(provider, question.model)
            started = time.monotonic()
            response = provider.generate(question, cancel)
            seconds = time.monotonic() - started
            self._measure((provider.id, question.model), seconds, response, loading=loading)
            return response
        finally:
            self._busy.release()

    def typical_answer(self, provider_id: str, model: str) -> TypicalAnswer | None:
        """Return measurements of a model since the program started, if there are any.

        Args:
            provider_id: Identifier of the provider, e.g. `ollama`.
            model: Identifier of the model at the provider.

        Returns:
            Average time and tokens, or `None` when the model was not asked yet.
        """
        return self._typical.get((provider_id, model))

    def _measure(
        self, key: tuple[str, str], seconds: float, response: LLMResponse, *, loading: bool
    ) -> None:
        """Mix an answer into the measurements; one with loading counts only when alone.

        Args:
            key: Identifiers of the provider and the model.
            seconds: Time of the answer.
            response: The answer with its token counts.
            loading: Whether the time includes loading the model into memory.
        """
        old = self._typical.get(key)
        if old and loading:
            return
        if old and old.with_loading:
            old = None
        self._typical[key] = TypicalAnswer(
            _mixed(old.seconds if old else None, seconds) or seconds,
            _mixed(old.prompt_tokens if old else None, response.prompt_tokens),
            _mixed(old.completion_tokens if old else None, response.completion_tokens),
            loading,
        )

    def _make_room(self, provider: LLMProvider, model: str) -> None:
        """Remove the previous local model from memory when another one is needed.

        Args:
            provider: Access to the model.
            model: Identifier of the model at the provider.
        """
        if provider.is_cloud or self._last == (provider, model):
            return
        if self._last:
            previous, old_model = self._last
            try:
                previous.unload(old_model)
            except AppError:
                _logger.warning("Could not unload model %s", old_model)
        self._last = (provider, model)


def _mixed(old: float | None, new: float | None) -> float | None:
    """Return a moving average, or the only known value.

    Args:
        old: The average so far, or `None`.
        new: The new value, or `None`.

    Returns:
        The average, or `None` when both values are unknown.
    """
    if old is None or new is None:
        return old if new is None else new
    return 0.8 * old + 0.2 * new


class _SharedProvider(LLMProvider):
    """A provider whose questions go through the shared queue.

    Attributes:
        id: Identifier of the original provider.
        name: Its display name.
        is_cloud: Whether prompts leave the local computer.
    """

    def __init__(self, provider: LLMProvider, hub: ModelHub) -> None:
        """Store the original provider and the hub with its queue.

        Args:
            provider: The original provider.
            hub: The hub whose queue is used.
        """
        self._provider = provider
        self._hub = hub
        self.id = provider.id
        self.name = provider.name
        self.is_cloud = provider.is_cloud

    def status(self) -> ProviderStatus:
        """Return the status of the original provider.

        Returns:
            Availability with an explanation or advice.
        """
        return self._provider.status()

    def list_models(self) -> list[ModelInfo]:
        """Return the models of the original provider.

        Returns:
            Models with the details that the provider knows.
        """
        return self._provider.list_models()

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Ask the model through the common queue.

        Args:
            question: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The answer of the model.
        """
        return self._hub.generate(self._provider, question, cancel)

    def unload(self, model: str) -> None:
        """Remove a model from memory with the original provider.

        Args:
            model: Identifier of the model at the provider.
        """
        self._provider.unload(model)
