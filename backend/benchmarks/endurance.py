"""Run the real server for a long time and watch its memory.

Experiments follow one another, a viewer listens to live events, a page keeps asking for
data, and old results are deleted now and then. Uses a temporary data directory.
"""

import argparse
import itertools
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from threading import Thread
from typing import Any

import httpx2
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect
from websockets.typing import Origin

PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"
LEARNING = {"kind": "learning", "agent_id": "learning_value", "rounds": 5, "games_per_round": 1000}
SERIES = {"kind": "series", "agent_id": "rule_based", "games": 5000, "detail": "full"}
PLAN: list[dict[str, Any]] = [
    LEARNING | {"game_id": "connect_four"},
    SERIES | {"game_id": "tic_tac_toe", "live": {"every": 100, "delay_ms": 5}},
    LEARNING | {"game_id": "snake", "live": {"every": 50, "delay_ms": 2}},
    SERIES | {"game_id": "treasure_hunt"},
]


def main() -> None:
    """Run the test and print one line of measurements per interval."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=10)
    minutes = parser.parse_args().minutes
    with tempfile.TemporaryDirectory() as folder:
        environment = os.environ | {"AIGAMEFORGE_DATA_DIR": folder, "AIGAMEFORGE_PORT": str(PORT)}
        command = [sys.executable, "-m", "aigameforge.main"]
        server = subprocess.Popen(  # noqa: S603 - a program of this project
            command, env=environment, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        try:
            _watch(server, Path(folder), minutes * 60)
        finally:
            server.terminate()
            server.wait(20)


def _watch(server: subprocess.Popen[str], folder: Path, seconds: float) -> None:
    """Keep the server busy and print its memory, open files and speed.

    Args:
        server: The running application.
        folder: Directory with its data.
        seconds: How long to measure.

    Raises:
        SystemExit: When an experiment failed.
    """
    assert server.stdout  # noqa: S101 - for the type checker
    token = next(found[1] for line in server.stdout if (found := re.search(r"token=(\S+)", line)))
    page = httpx2.Client(base_url=ORIGIN, headers={"Origin": ORIGIN}, timeout=60, trust_env=False)
    while True:
        try:
            page.post("/api/session", json={"token": token}).raise_for_status()
            break
        except httpx2.ConnectError:
            time.sleep(0.2)
    received = [0]
    Thread(target=_listen, args=(page, received), daemon=True).start()

    plan = itertools.cycle(PLAN)
    started = shown = time.monotonic()
    current, finished, slowest = "", 0, 0.0
    print("  time  memory  files  database  experiments  events  slowest answer", flush=True)
    while (now := time.monotonic()) - started < seconds:
        if current:
            details = page.get(f"/api/experiments/{current}").raise_for_status().json()
            if details["status"] == "failed":
                raise SystemExit(f"An experiment failed: {details['error']}")
            if details["status"] == "completed":
                current, finished = "", finished + 1
                if finished % 8 == 0:
                    page.delete("/api/storage/old?kind=experiments&older_than_days=0")
        if not current:
            answer = page.post("/api/experiments", json=next(plan)).raise_for_status()
            current = answer.json()["id"]
        asked = time.monotonic()
        for path in ("/api/dashboard", "/api/experiments", f"/api/experiments/{current}/trend"):
            page.get(path).raise_for_status()
        slowest = max(slowest, time.monotonic() - asked)
        if now - shown >= min(60, seconds / 10):
            shown = now
            size = sum(file.stat().st_size for file in folder.glob("aigameforge.db*"))
            print(
                f"{now - started:>5.0f}s{_memory(server.pid):>5.0f} MB{_files(server.pid):>7}"
                f"{size / 1e6:>7.0f} MB{finished:>13}{received[0]:>8}{slowest:>13.2f} s",
                flush=True,
            )
            slowest = 0.0
        time.sleep(1)


def _listen(page: httpx2.Client, received: list[int]) -> None:
    """Count live events, like an open page.

    Args:
        page: HTTP client that is signed in.
        received: List with one number, which is increased by every move.
    """
    cookie = "; ".join(f"{name}={value}" for name, value in page.cookies.items())
    address = f"ws://127.0.0.1:{PORT}/api/live"
    try:
        with connect(
            address, origin=Origin(ORIGIN), additional_headers={"Cookie": cookie}
        ) as socket:
            for message in socket:
                received[0] += str(message).count('"number"')
    except ConnectionClosed:
        pass  # the test is over


def _memory(pid: int) -> float:
    """Return the memory of a process in megabytes.

    Args:
        pid: Number of the process.

    Returns:
        Memory in use now.
    """
    command = ["ps", "-o", "rss=", "-p", str(pid)]
    return int(subprocess.check_output(command)) / 1024  # noqa: S603


def _files(pid: int) -> int:
    """Return the number of files and connections a process has open.

    Args:
        pid: Number of the process.

    Returns:
        Number of entries reported by `lsof`.
    """
    command = ["lsof", "-p", str(pid)]
    return subprocess.check_output(command, text=True).count("\n")  # noqa: S603


if __name__ == "__main__":
    main()
