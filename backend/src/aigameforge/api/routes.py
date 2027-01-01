"""Basic API endpoints: application status and session."""

import logging
import time
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from aigameforge import __version__
from aigameforge.api.security import SESSION_COOKIE, SessionManager, SessionRequired
from aigameforge.persistence.database import Database

_logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


class Health(BaseModel):
    """Confirmation that the server responds.

    Attributes:
        status: Always `ok`.
    """

    status: Literal["ok"] = "ok"


class LoginRequest(BaseModel):
    """Token from the link printed in the terminal.

    Attributes:
        token: Token from the link printed in the terminal.
    """

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=200)


class DatabaseStatus(BaseModel):
    """Database status.

    Attributes:
        status: Whether the database responds.
        revision: Version of the database structure, or `None` when unknown.
    """

    status: Literal["ok", "error"]
    revision: str | None


class SystemStatus(BaseModel):
    """Application status, visible after signing in.

    Attributes:
        version: Version of the application.
        uptime_seconds: Time since the start of the application.
        database: State of the database.
    """

    version: str
    uptime_seconds: int
    database: DatabaseStatus


@router.get("/health")
def health() -> Health:
    """Confirm that the server is running. Needs no session and reveals no details.

    Returns:
        A fixed answer.
    """
    return Health()


@router.post("/session", status_code=204)
def login(body: LoginRequest, request: Request, response: Response) -> None:
    """Exchange the startup token for a session cookie.

    Args:
        body: The startup token.
        request: The HTTP request.
        response: The HTTP response, to which the cookie is added.
    """
    sessions: SessionManager = request.app.state.sessions
    response.set_cookie(
        SESSION_COOKIE, sessions.login(body.token), httponly=True, samesite="strict", path="/"
    )


@router.get("/session", status_code=204)
def check_session(_session: SessionRequired) -> None:
    """Return 204 for a valid session and 401 otherwise.

    Args:
        _session: Makes FastAPI check that the user is signed in.
    """


@router.get("/system")
def system_status(request: Request, _session: SessionRequired) -> SystemStatus:
    """Return the version, uptime and actual database status.

    Args:
        request: The HTTP request.
        _session: Makes FastAPI check that the user is signed in.

    Returns:
        The status; a database that does not respond is reported in it.
    """
    database: Database = request.app.state.database
    try:
        status = DatabaseStatus(status="ok", revision=database.revision())
    except SQLAlchemyError:
        _logger.exception("The database does not respond")
        status = DatabaseStatus(status="error", revision=None)
    uptime = int(time.monotonic() - request.app.state.started_at)
    return SystemStatus(version=__version__, uptime_seconds=uptime, database=status)
