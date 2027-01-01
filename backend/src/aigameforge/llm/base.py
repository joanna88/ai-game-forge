"""Interface of a language model provider.

The rest of the application uses only this interface, so it does not depend on where a model
runs.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from aigameforge.core.cancel import CancelToken
from aigameforge.core.errors import AppError


class LLMTimeoutError(AppError):
    """The model did not respond within the allotted time."""

    def __init__(self) -> None:
        """Create the error with a fixed message."""
        super().__init__("llm_timeout", "The model did not respond in time.", 504)


class LLMUnavailableError(AppError):
    """The model cannot be used, e.g. the program running it is off.

    Attributes:
        passing: Whether the problem may disappear by itself, e.g. a broken connection.
    """

    def __init__(self, message: str, *, passing: bool = False) -> None:
        """Create an error with an explanation for the user.

        Args:
            message: Explanation for the user.
            passing: Whether the problem may disappear by itself.
        """
        super().__init__("llm_unavailable", message, 503)
        self.passing = passing


class LLMSettings(BaseModel):
    """Model settings chosen by the user.

    Attributes:
        model: Identifier of the model at the provider.
        temperature: Randomness of responses.
        max_tokens: Maximum length of a response.
        timeout_seconds: Time allowed for a response.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str = Field(min_length=1, max_length=200)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=200, ge=1, le=4096)
    timeout_seconds: float = Field(default=30, gt=0, le=600)


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """A single question to the model.

    Attributes:
        model: Model identifier at the given provider.
        system: Fixed instructions.
        prompt: The question itself.
        temperature: Randomness of the response.
        max_tokens: Maximum length of the response.
        timeout_seconds: Time allowed for the whole response.
        seed: Sampling seed; a provider may not support it.
        json_schema: Expected shape of the response. Only a hint: not every model
            respects it, so the response must always be checked.
    """

    model: str
    system: str
    prompt: str
    temperature: float
    max_tokens: int
    timeout_seconds: float
    seed: int
    json_schema: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Model response. Token counts are `None` when the provider does not report them.

    Attributes:
        text: Text written by the model; it may be empty.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
    """

    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    """Whether a provider can be used, with an explanation for the user.

    Attributes:
        available: Whether the provider can be used right now.
        message: State of the provider or advice on what to do.
    """

    available: bool
    message: str


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """What is known about a model. Unknown values are `None` or empty.

    Attributes:
        id: Identifier to put in `LLMSettings.model`.
        size_bytes: Size on disk.
        parameters: Number of parameters as text, e.g. `1.7B`.
        quantization: Numeric precision, e.g. `Q4_K_M`.
        context_length: Maximum number of tokens the model can take in.
        loaded: Whether the model is in memory right now.
        input_price: US dollars per million prompt tokens; cloud only.
        output_price: US dollars per million response tokens; cloud only.
    """

    id: str
    size_bytes: int | None = None
    parameters: str = ""
    quantization: str = ""
    context_length: int | None = None
    loaded: bool = False
    input_price: float | None = None
    output_price: float | None = None


class LLMProvider(ABC):
    """Access to one kind of models, e.g. through Ollama.

    To add a provider, write a subclass and create it in `composition.py`.

    Attributes:
        id: Identifier used in the API and the database.
        name: Display name.
        is_cloud: Whether prompts leave the local computer.
    """

    id: str
    name: str
    is_cloud: bool = False

    @abstractmethod
    def status(self) -> ProviderStatus:
        """Check whether the provider can be used right now. Never raises.

        Returns:
            Availability with an explanation or advice.
        """

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """Return available models.

        Returns:
            Models with the details that the provider knows.

        Raises:
            LLMUnavailableError: When the provider cannot be used.
        """

    def unload(self, model: str) -> None:  # noqa: B027 - optional
        """Free the memory taken by a model, if the provider manages it.

        Args:
            model: Identifier of the model at the provider.
        """

    @abstractmethod
    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Ask a question and wait for the response.

        The implementation must stop by itself after `timeout_seconds` and react to
        `cancel`, because a thread waiting for a model cannot be stopped from outside.

        Args:
            question: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The text with token counts, if they are known.

        Raises:
            LLMTimeoutError: When the time for a response ran out.
            LLMUnavailableError: When the model cannot be used.
            RunCancelledError: When the operation was cancelled.
        """
