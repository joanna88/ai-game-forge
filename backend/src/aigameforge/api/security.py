"""User session and protection of HTTP requests."""

import secrets
from typing import Annotated

from fastapi import Depends, Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from aigameforge.core.errors import AppError

SESSION_COOKIE = "aigameforge_session"
_MAX_SESSIONS = 100
_MAX_LENGTH_DIGITS = 15  # Python refuses to read numbers with thousands of digits
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    # Pages from other ports of the local computer get the cookie, but not the answers.
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class SessionManager:
    """Exchange the startup token for sessions. Everything is lost on restart.

    The token is a part of the link printed in the terminal. Only someone who can see the
    terminal can sign in.

    Attributes:
        token: Startup token needed to sign in.
    """

    def __init__(self) -> None:
        """Create a random startup token."""
        self.token = secrets.token_urlsafe(32)
        self._sessions: dict[str, None] = {}

    def login(self, token: str) -> str:
        """Return the identifier of a new session.

        Args:
            token: Token from the link printed in the terminal.

        Returns:
            Random text to be stored in a cookie.

        Raises:
            AppError: When the token is invalid.
        """
        if not secrets.compare_digest(token.encode(), self.token.encode()):
            raise AppError("invalid_token", "Invalid token. Use the link from the terminal.", 401)
        if len(self._sessions) >= _MAX_SESSIONS:
            del self._sessions[next(iter(self._sessions))]
        session = secrets.token_urlsafe(32)
        self._sessions[session] = None
        return session

    def is_valid(self, session: str | None) -> bool:
        """Check whether the session exists.

        Args:
            session: Identifier from the cookie, if there is one.

        Returns:
            `True` for a session created since the start of the application.
        """
        return session is not None and session in self._sessions


def require_session(request: Request) -> None:
    """FastAPI dependency that rejects requests without a valid session.

    Args:
        request: The HTTP request.

    Raises:
        AppError: When the cookie is missing or its session does not exist.
    """
    sessions: SessionManager = request.app.state.sessions
    if not sessions.is_valid(request.cookies.get(SESSION_COOKIE)):
        raise AppError("unauthorized", "No valid session. Open the link from the terminal.", 401)


SessionRequired = Annotated[None, Depends(require_session)]


class RequestGuard:
    """Check the origin and size of requests and add security headers.

    Without the check of the origin, any page open in the browser could send commands to the
    application.
    """

    def __init__(self, app: ASGIApp, allowed_origins: frozenset[str], max_bytes: int) -> None:
        """Take the allowed origins and the maximum request size in bytes.

        Args:
            app: The application that handles accepted requests.
            allowed_origins: Addresses of pages that may change data.
            max_bytes: Largest accepted size of a request.
        """
        self._app = app
        self._origins = allowed_origins
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Let valid requests through and reject the others.

        Args:
            scope: ASGI description of the request.
            receive: ASGI function that gives the next part of the request.
            send: ASGI function that sends the response.
        """
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            """Add security headers to the response and send it.

            Args:
                message: Part of the response.
            """
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(_SECURITY_HEADERS)
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        received = 0

        async def limited_receive() -> Message:
            """Read the next part of the request, counting its size.

            Returns:
                The received part.

            Raises:
                HTTPException: When the request is too large.
            """
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                raise HTTPException(413)
            return message

        headers = Headers(scope=scope)
        if scope["method"] not in _SAFE_METHODS and headers.get("origin") not in self._origins:
            response = error_response("forbidden_origin", "Request origin not allowed.", 403)
            await response(scope, receive, send_with_headers)
        elif not self._fits(headers.get("content-length", "0")):
            response = error_response("request_too_large", "The request is too large.", 413)
            await response(scope, receive, send_with_headers)
        else:
            await self._app(scope, limited_receive, send_with_headers)

    def _fits(self, length: str) -> bool:
        """Check the declared size of a request, which may be any text.

        Args:
            length: Value of the `Content-Length` header.

        Returns:
            `True` when the size is a number within the limit.
        """
        return (
            length.isdecimal()
            and len(length) <= _MAX_LENGTH_DIGITS
            and int(length) <= self._max_bytes
        )


def error_response(
    code: str, message: str, status: int, details: list[dict[str, str]] | None = None
) -> JSONResponse:
    """Build a response in the uniform error format.

    Args:
        code: Identifier of the problem for programs.
        message: Explanation for people.
        status: HTTP status.
        details: Invalid fields, if any.

    Returns:
        A response with the code, the message and optional details.
    """
    return JSONResponse(
        {"error": {"code": code, "message": message, "details": details or []}}, status
    )
