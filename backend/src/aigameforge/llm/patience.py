"""Surviving short breaks of a model server, such as its restart."""

import logging

from aigameforge.core.cancel import CancelToken
from aigameforge.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMUnavailableError

# Together about half a minute: enough to restart a server, short enough to notice.
WAITS = (2.0, 8.0, 20.0)
_logger = logging.getLogger(__name__)


def ask_patiently(provider: LLMProvider, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
    """Ask a model; when its server disappears, wait and ask again a few times.

    Without this a restart of the server would end a long experiment.

    Args:
        provider: Access to the model.
        question: The question with its limits.
        cancel: Cancellation signal.

    Returns:
        The answer of the model.

    Raises:
        LLMTimeoutError: When the model did not answer in time.
        LLMUnavailableError: When the problem did not pass.
        RunCancelledError: When the operation was cancelled, also while waiting.
    """
    for wait in WAITS:
        try:
            return provider.generate(question, cancel)
        except LLMUnavailableError as error:
            if not error.passing:
                raise
            _logger.warning("%s Trying again in %.0f s.", error.message, wait)
        cancel.wait(wait)
    return provider.generate(question, cancel)
