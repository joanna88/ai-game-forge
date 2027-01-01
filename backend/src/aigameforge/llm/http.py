"""HTTP requests that respect a total time limit and cancellation.

The time limits of ordinary HTTP clients apply to each step separately, so a slow server could
keep a game waiting much longer than intended.
"""

import asyncio
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from ssl import SSLContext
from typing import Any

import httpx2

from aigameforge.core.cancel import CancelToken
from aigameforge.llm.base import LLMTimeoutError, LLMUnavailableError

MAX_BODY = 10_000_000
_POLL_SECONDS = 0.05
_MAX_COUNT = 10**15


@dataclass(frozen=True, slots=True)
class Reply:
    """Status and body of an HTTP response.

    Attributes:
        status: HTTP status code.
        body: Contents of the response.
    """

    status: int
    body: bytes

    def json(self) -> dict[str, Any]:
        """Return the body as a JSON object.

        Returns:
            The decoded object.

        Raises:
            LLMUnavailableError: When the body is something else.
        """
        try:
            value = json.loads(self.body)
        except (ValueError, RecursionError):
            value = None
        if not isinstance(value, dict):
            raise LLMUnavailableError("The model server returned an unexpected response.")
        return value


def fields(value: object) -> dict[str, Any]:
    """Return a part of a response if it is a JSON object, otherwise an empty one.

    Args:
        value: Part of a response, of any type.

    Returns:
        Fields by name.
    """
    return value if isinstance(value, dict) else {}


def objects(value: object) -> list[dict[str, Any]]:
    """Return the JSON objects from a part of a response that should be their list.

    Args:
        value: Part of a response, of any type.

    Returns:
        Only the elements that are JSON objects; the rest is skipped.
    """
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def whole(value: object) -> int | None:
    """Return a size or a count from a response, or `None` when it cannot be one.

    Args:
        value: Part of a response, of any type.

    Returns:
        A number that is not negative.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= _MAX_COUNT else None


@cache
def ssl_context() -> SSLContext:
    """Return a shared TLS configuration; building one is slow.

    Returns:
        The same object at every call.
    """
    return httpx2.create_ssl_context()


def request(
    method: str,
    url: str,
    *,
    server: str,
    timeout: float,
    payload: Mapping[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
    cancel: CancelToken | None = None,
) -> Reply:
    """Send a request and wait for the whole response.

    The connection is closed as soon as time runs out or cancellation is
    requested, which also makes a model server stop generating.

    Args:
        method: HTTP method.
        url: Full address.
        server: Server name for error messages.
        timeout: Seconds allowed for everything, from connecting to the last byte.
        payload: JSON to send.
        headers: Extra headers.
        cancel: Cancellation signal.

    Returns:
        The status and the body, also for an HTTP error.

    Raises:
        LLMTimeoutError: When time ran out.
        LLMUnavailableError: When the server cannot be reached or breaks the connection.
        RunCancelledError: When cancellation was requested.
    """
    return asyncio.run(
        _guarded(_send(method, url, payload, headers), server, timeout, cancel or CancelToken())
    )


async def _send(
    method: str,
    url: str,
    payload: Mapping[str, object] | None,
    headers: Mapping[str, str] | None,
) -> Reply:
    # Proxy variables are ignored so that local traffic never leaves the computer.
    """Send a request and read the response up to the size limit.

    Args:
        method: HTTP method.
        url: Full address.
        payload: Data sent as JSON, if any.
        headers: Additional HTTP headers, if any.

    Returns:
        The status and the body.

    Raises:
        LLMUnavailableError: When the response is too large.
    """
    async with (
        httpx2.AsyncClient(timeout=None, trust_env=False, verify=ssl_context()) as client,
        client.stream(method, url, json=payload, headers=headers) as response,
    ):
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body += chunk
            if len(body) > MAX_BODY:
                raise LLMUnavailableError("The model server returned too much data.")
        return Reply(response.status_code, bytes(body))


async def _guarded(work: Any, server: str, timeout: float, cancel: CancelToken) -> Reply:
    """Wait for a request, checking the time limit and cancellation.

    Args:
        work: The request to wait for.
        server: Name of the server shown in errors.
        timeout: Seconds allowed for the whole request.
        cancel: Cancellation signal.

    Returns:
        The finished response.

    Raises:
        LLMTimeoutError: When time ran out.
        LLMUnavailableError: When the server is off or broke the connection.
        RunCancelledError: When cancellation was requested.
    """
    task: asyncio.Task[Reply] = asyncio.create_task(work)
    deadline = time.monotonic() + timeout
    try:
        while True:
            cancel.raise_if_cancelled()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LLMTimeoutError
            done, _ = await asyncio.wait({task}, timeout=min(_POLL_SECONDS, remaining))
            if done:
                return task.result()
    except httpx2.ConnectError as error:
        raise LLMUnavailableError(f"{server} is not running.", passing=True) from error
    except httpx2.HTTPError as error:
        raise LLMUnavailableError(f"{server} broke the connection.", passing=True) from error
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
