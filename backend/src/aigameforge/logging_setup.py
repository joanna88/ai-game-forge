"""Logging configuration that hides secrets."""

import logging
import re
from collections.abc import Iterable
from logging.handlers import RotatingFileHandler
from pathlib import Path

_MASK = "[HIDDEN]"
_SECRET_PATTERN = re.compile(r"\bhf_[A-Za-z0-9]{8,}|(?i:(?<=bearer )\S+)")


class RedactingFormatter(logging.Formatter):
    """Format entries and hide secrets in them, including in exception traces.

    It covers tokens that could appear by accident, e.g. in the text of an exception.
    """

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        """Take the exact values that must not reach the logs.

        Args:
            secrets: Values to hide.
        """
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._secrets = tuple(s for s in secrets if s)

    def format(self, record: logging.LogRecord) -> str:
        """Return the finished entry with secrets masked.

        Args:
            record: The log entry.

        Returns:
            Text ready to be written.
        """
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, _MASK)
        return _SECRET_PATTERN.sub(_MASK, text)


def configure_logging(level: str, path: Path, secrets: Iterable[str] = ()) -> None:
    """Send all logs to the console and to a file of limited size.

    Args:
        level: Lowest level to record, e.g. `INFO`.
        path: Log file. Its directory is created if needed.
        secrets: Values to hide.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    formatter = RedactingFormatter(secrets)
    handlers: list[logging.Handler] = [
        logging.StreamHandler(),
        RotatingFileHandler(path, maxBytes=5_000_000, backupCount=3, encoding="utf-8"),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=handlers, force=True)
