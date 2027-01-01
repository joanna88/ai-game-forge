"""All kinds of strategies and their changes."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError

from aigameforge.core.errors import AppError
from aigameforge.learning.reflective import ReflectiveStrategy
from aigameforge.learning.value import ValueStrategy

type Strategy = ValueStrategy | ReflectiveStrategy

_ADAPTER: TypeAdapter[Strategy] = TypeAdapter(
    Annotated[ValueStrategy | ReflectiveStrategy, Field(discriminator="kind")]
)


@dataclass(frozen=True, slots=True)
class Revision:
    """Proposal of a new strategy after a series of training games.

    Attributes:
        strategy: The proposed strategy, or `None` when nothing new was learned.
        summary: What changed, or why nothing did.
        prompt_tokens: Tokens used to prepare the proposal.
        completion_tokens: Tokens the model wrote for it.
    """

    strategy: Strategy | None
    summary: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


def load_strategy(data: object) -> Strategy:
    """Read a strategy from stored data, which is treated as untrusted.

    Args:
        data: Stored or imported data, not checked yet.

    Returns:
        A strategy of the right kind.

    Raises:
        AppError: When the data is not a valid strategy.
    """
    try:
        return _ADAPTER.validate_python(data)
    except ValidationError as error:
        raise AppError("invalid_strategy", "The strategy data is damaged.", 422) from error
