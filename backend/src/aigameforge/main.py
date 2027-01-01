"""Starting the application from the terminal."""

import os
import sys

import uvicorn
from pydantic import ValidationError

from aigameforge.api.app import create_app
from aigameforge.api.security import SessionManager
from aigameforge.cli import describe_settings_error, run_command
from aigameforge.config import Settings
from aigameforge.core.errors import AppError
from aigameforge.logging_setup import configure_logging
from aigameforge.persistence.database import Database


def main() -> None:
    """Run a command given in the terminal, or start the server and print the sign-in link."""
    os.umask(0o077)  # other users of the local computer get no access to new files
    try:
        settings = Settings()
    except ValidationError as error:
        sys.exit(describe_settings_error(error))
    if arguments := sys.argv[1:]:
        sys.exit(run_command(settings, arguments))

    if problem := _database_problem(settings):
        sys.exit(f"Error: {problem}")
    sessions = SessionManager()
    configure_logging(
        settings.log_level, settings.log_path, [sessions.token, settings.hf_token_value or ""]
    )
    if settings.frontend_dev_url is None and not (settings.frontend_dir / "index.html").is_file():
        print("Note: the web page has not been built. Use `make run`.", flush=True)
    # The link only goes to the screen. In the logs the token is hidden.
    link = f"{settings.browser_url}/#token={sessions.token}"
    print(f"\nOpen in your browser:\n  {link}\n", flush=True)
    uvicorn.run(
        create_app(settings, sessions),
        host=settings.listen_host,
        port=settings.port,
        log_config=None,
        server_header=False,
        proxy_headers=False,
        ws_max_size=1024,  # viewers have nothing to send
        timeout_graceful_shutdown=5,
    )


def _database_problem(settings: Settings) -> str | None:
    """Open the database once before starting, so that a problem is explained clearly.

    Args:
        settings: Application settings.

    Returns:
        A message for the user, or `None` when everything works.
    """
    try:
        database = Database(settings.database_path)
        try:
            database.migrate()
        finally:
            database.close()
    except AppError as error:
        return error.message
    except OSError as error:
        return f"The data directory cannot be used: {error}"
    return None


if __name__ == "__main__":
    main()
