"""Turning exceptions into uniform API responses."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException
from starlette.responses import Response

from aigameforge.api.security import error_response
from aigameforge.core.errors import AppError

_logger = logging.getLogger(__name__)
_HTTP_ERRORS = {
    404: ("not_found", "Resource not found."),
    405: ("method_not_allowed", "Method not allowed."),
    413: ("request_too_large", "The request is too large."),
}


def register_error_handlers(app: FastAPI) -> None:
    """Register handlers for all kinds of errors.

    Args:
        app: The FastAPI application.
    """

    @app.exception_handler(AppError)
    async def _app_error(_request: Request, error: AppError) -> Response:
        """Report a problem described by the application.

        Args:
            _request: Not used by this handler.
            error: The reported problem.

        Returns:
            A response with its code, message and status.
        """
        return error_response(error.code, error.message, error.status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, error: RequestValidationError) -> Response:
        # Input values are left out on purpose: they may contain the token.
        """Report wrong data in a request, without repeating the values.

        Args:
            _request: Not used by this handler.
            error: Problems found in the data.

        Returns:
            A response with status 422 and a list of wrong fields.
        """
        details = [
            {"field": ".".join(map(str, item["loc"])), "problem": item["type"]}
            for item in error.errors()
        ]
        return error_response("validation_error", "Invalid data.", 422, details)

    @app.exception_handler(HTTPException)
    async def _http_error(_request: Request, error: HTTPException) -> Response:
        """Report an HTTP error, e.g.

        an unknown address.

        Args:
            _request: Not used by this handler.
            error: The reported error.

        Returns:
            A response with the original status.
        """
        code, message = _HTTP_ERRORS.get(
            error.status_code, ("http_error", "The request could not be handled.")
        )
        return error_response(code, message, error.status_code)

    @app.exception_handler(OperationalError)
    async def _database_error(_request: Request, error: OperationalError) -> Response:
        """Report a full disk or a busy database.

        Args:
            _request: Not used by this handler.
            error: The error of the database.

        Returns:
            A response with status 507 or 503.
        """
        _logger.error("The database refused an operation", exc_info=error)
        if "full" in str(error.orig):
            return error_response("disk_full", "The disk is full. Free some space.", 507)
        return error_response("database_busy", "The database is busy. Try again soon.", 503)

    @app.exception_handler(Exception)
    async def _unexpected_error(request: Request, error: Exception) -> Response:
        """Record an unexpected error in the logs and hide its details from the user.

        Args:
            request: The HTTP request.
            error: The unhandled error.

        Returns:
            A response with status 500.
        """
        _logger.error("Unexpected error: %s", request.url.path, exc_info=error)
        return error_response("internal_error", "Internal error. See the logs for details.", 500)
