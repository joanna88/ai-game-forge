"""Pause, speed, events and a person's moves."""

import time
from threading import Thread, Timer

import pytest

from aigameforge.agents.base import EpisodeContext
from aigameforge.agents.human import HumanAgent
from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.core.errors import AppError
from aigameforge.experiments import awake
from aigameforge.experiments.control import RunControl
from aigameforge.games.base import Observation
from aigameforge.games.registry import create_game
from aigameforge.live.bus import QUEUE_LENGTH, EventBus
from aigameforge.metrics.summary import wilson


def elapsed(control: RunControl, *, slow: bool) -> float:
    """Return how long a wait between moves took."""
    started = time.monotonic()
    control.between_moves(slow=slow)
    return time.monotonic() - started


def test_only_watched_games_are_slowed_down() -> None:
    control = RunControl()
    control.set_delay(100)
    assert elapsed(control, slow=False) < 0.05
    assert elapsed(control, slow=True) >= 0.09


def test_changing_speed_works_at_once() -> None:
    control = RunControl()
    control.set_delay(10_000)
    timer = Timer(0.05, control.set_delay, (0,))
    timer.start()
    assert elapsed(control, slow=True) < 2
    timer.join()


def test_pause_waits_for_resume_or_stop() -> None:
    control = RunControl()
    control.pause()
    timer = Timer(0.1, control.resume)
    timer.start()
    assert elapsed(control, slow=False) >= 0.09
    timer.join()

    control.pause()
    timer = Timer(0.05, control.stop)
    timer.start()
    with pytest.raises(RunCancelledError):
        control.between_moves(slow=False)
    timer.join()


def test_watch_request_is_used_once() -> None:
    control = RunControl()
    assert not control.take_watch_request()
    control.watch_next()
    assert [control.take_watch_request(), control.take_watch_request()] == [True, False]


def test_slow_viewer_loses_old_events_without_blocking() -> None:
    bus = EventBus()
    bus.publish("before", {})
    viewer, other = bus.subscribe(), bus.subscribe()
    for _ in range(QUEUE_LENGTH + 50):
        bus.publish("move", {"x": 1})
    first = viewer.get(0)
    assert first is not None
    assert first.number == 52  # the gap after event 1 shows that some were lost
    bus.unsubscribe(viewer)
    bus.unsubscribe(viewer)
    bus.publish("last", {})
    received = [event for _ in range(QUEUE_LENGTH + 1) if (event := other.get(0))]
    assert received[-1].kind == "last"
    assert other.get(0.01) is None


def test_person_makes_only_legal_moves_in_turn() -> None:
    human = HumanAgent()
    cancel = CancelToken()
    human.start_episode(EpisodeContext(create_game("snake").spec, 0, 1, cancel=cancel))
    with pytest.raises(AppError, match="not your turn"):
        human.submit("up")
    answers: list[str] = []

    def play() -> None:
        observation = Observation(0, {}, "", "")
        answers.append(human.decide(observation, ("up", "down")).action)
        with pytest.raises(RunCancelledError):
            human.decide(observation, ("up",))

    thread = Thread(target=play)
    thread.start()
    while not human.legal:
        time.sleep(0.005)
    with pytest.raises(AppError, match="not allowed"):
        human.submit("left")
    human.submit("down")
    while not human.legal:
        time.sleep(0.005)
    cancel.cancel()
    thread.join(2)
    assert (answers, human.legal) == (["down"], ())


def test_wilson_interval() -> None:
    low, high = wilson(0.5, 100)
    assert (low, high) == pytest.approx((0.404, 0.596), abs=0.001)
    assert wilson(0, 10)[0] == 0
    assert wilson(1, 10)[1] == 1
    assert wilson(1, 10)[0] < 0.75


def test_awake_helper_ends(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    started = []

    class Helper:
        def __init__(self, command: list[str]) -> None:
            started.append(command)

        def terminate(self) -> None:
            started.append(["terminate"])

        def wait(self) -> None:
            """Nothing to wait for."""

    class Exists:
        def __init__(self, answer: bool) -> None:
            self.answer = answer

        def is_file(self) -> bool:
            return self.answer

        def __str__(self) -> str:
            return "/usr/bin/caffeinate"

    monkeypatch.setattr("subprocess.Popen", Helper)
    monkeypatch.setattr(awake, "_CAFFEINATE", Exists(False))
    with awake.keep_awake():
        assert started == []
    monkeypatch.setattr(awake, "_CAFFEINATE", Exists(True))
    with awake.keep_awake():
        assert started[0][:3] == ["/usr/bin/caffeinate", "-i", "-w"]
    assert started[-1] == ["terminate"]
