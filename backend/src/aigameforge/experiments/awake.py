"""Keeping the computer awake during long experiments."""

import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_CAFFEINATE = Path("/usr/bin/caffeinate")


@contextmanager
def keep_awake() -> Iterator[None]:
    """Block idle sleep on macOS. Elsewhere, also in Docker, this does nothing.

    A closed lid or an empty battery still puts the computer to sleep.

    Yields:
        Nothing; sleep is blocked until the end of the `with` block.
    """
    if not _CAFFEINATE.is_file():
        yield
        return
    # A fixed system program without a shell. It also ends when this process does.
    helper = subprocess.Popen(  # noqa: S603
        [str(_CAFFEINATE), "-i", "-w", str(os.getpid())]
    )
    try:
        yield
    finally:
        helper.terminate()
        helper.wait()
