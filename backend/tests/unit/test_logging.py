"""Tests of hiding secrets in logs."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from aigameforge.logging_setup import configure_logging


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """Restore the logging configuration after a test."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.mark.usefixtures("restore_logging")
def test_secrets_never_reach_the_file(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "lab.log"
    configure_logging("INFO", path, ["my-token"])
    logger = logging.getLogger("test")

    logger.info("token=%s", "my-token")
    logger.info("key hf_abcdefgh12345678")
    logger.info("Authorization: Bearer abc.def")
    try:
        raise RuntimeError("error with my-token")
    except RuntimeError:
        logger.exception("exception")
    logger.debug("invisible")

    text = path.read_text(encoding="utf-8")
    assert "[HIDDEN]" in text
    for secret in ("my-token", "hf_abc", "abc.def", "invisible"):
        assert secret not in text
