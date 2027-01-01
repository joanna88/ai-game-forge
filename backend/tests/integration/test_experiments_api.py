"""Queue, Playground and their API."""

import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from aigameforge.composition import Services, build_services
from aigameforge.core.errors import AppError
from aigameforge.experiments import manager as manager_module
from aigameforge.experiments.config import LearningConfig, ModelChoice, SeriesConfig, load_config
from aigameforge.experiments.store import ExperimentStore
from aigameforge.llm.base import LLMRequest, LLMResponse, LLMSettings
from aigameforge.llm.hub import ModelHub
from aigameforge.persistence.database import Database
from tests.fakes import FirstLegalProvider

FAST = {"kind": "series", "game_id": "tic_tac_toe", "agent_id": "random", "games": 5}
MODEL = ModelChoice(provider="fake", settings=LLMSettings(model="fake"))


def wait_for(condition: Callable[[], Any], seconds: float = 5) -> Any:
    """Wait until the condition gives a true value and return it."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := condition():
            return value
        time.sleep(0.005)
    raise AssertionError("it did not happen in time")


class SlowProvider(FirstLegalProvider):
    """Take a moment to answer, unless cancelled."""

    def generate(self, question: LLMRequest, cancel: Any) -> LLMResponse:
        """Wait, then answer."""
        for _ in range(4):
            cancel.raise_if_cancelled()
            time.sleep(0.005)
        return super().generate(question, cancel)


@pytest.fixture
def services(database: Database) -> Iterator[Services]:
    """A working application with a slow model."""
    services = build_services(database, ModelHub([SlowProvider()]))
    services.manager.start()
    yield services
    services.manager.close()
    services.matches.close()


def fast() -> SeriesConfig:
    """Return settings of an experiment that ends at once."""
    return SeriesConfig.model_validate(FAST)


def slow(**changes: Any) -> Any:
    """Return settings of an experiment that takes a while."""
    data = {"game_id": "snake", "agent_id": "llm", "games": 200, "model": MODEL.model_dump()}
    return load_config(FAST | data | changes)


def status(services: Services, identifier: str) -> str:
    """Return the current status."""
    return services.store.experiment(identifier).status


def test_queue_runs_experiments_in_order(services: Services) -> None:
    first = services.manager.submit(slow())
    wait_for(lambda: services.manager.progress(first))
    second, third = services.manager.submit(fast()), services.manager.submit(fast())
    assert (status(services, first), status(services, second)) == ("running", "queued")
    with pytest.raises(AppError, match="not started yet"):
        services.manager.control(second, "pause")
    services.manager.control(third, "stop")
    assert status(services, third) == "cancelled"

    services.manager.control(first, "stop")
    wait_for(lambda: status(services, second) == "completed")
    stopped = services.store.experiment(first)
    assert (stopped.status, 0 < stopped.games < 200) == ("cancelled", True)
    assert stopped.finished_at is not None
    assert services.manager.progress(first) is None
    with pytest.raises(AppError, match="already over"):
        services.manager.control(first, "resume")


def test_pause_really_stops_playing(services: Services) -> None:
    identifier = services.manager.submit(slow(games=100_000, agent_id="random", model=None))
    wait_for(lambda: services.store.experiment(identifier).games > 0)
    services.manager.control(identifier, "pause")
    assert status(services, identifier) == "paused"
    time.sleep(0.05)
    before = services.manager.progress(identifier)
    time.sleep(0.4)  # longer than the time between progress reports
    assert services.manager.progress(identifier) == before
    services.manager.control(identifier, "resume")
    assert status(services, identifier) == "running"
    wait_for(lambda: services.manager.progress(identifier) != before)
    services.manager.control(identifier, "pause")
    services.manager.control(identifier, "stop")
    wait_for(lambda: status(services, identifier) == "cancelled")


def test_next_game_can_be_watched_and_slowed_down(services: Services) -> None:
    viewer = services.bus.subscribe()
    identifier = services.manager.submit(slow(games=100_000, agent_id="random", model=None))
    wait_for(lambda: status(services, identifier) == "running")
    services.manager.control(identifier, "set_delay", 30)
    services.manager.control(identifier, "watch_next")
    kinds = []
    while "game_finished" not in kinds:
        event = viewer.get(5)
        assert event is not None
        kinds.append(event.kind)
    assert kinds.count("game_started") == 1
    assert "move" in kinds


def test_closing_interrupts_and_queue_continues_later(database: Database) -> None:
    services = build_services(database, ModelHub([SlowProvider()]))
    services.manager.start()
    running = services.manager.submit(slow())
    wait_for(lambda: status(services, running) == "running")
    waiting = services.manager.submit(fast())
    services.manager.close()
    assert (status(services, running), status(services, waiting)) == ("interrupted", "queued")

    again = build_services(database, ModelHub([]))
    again.manager.start()
    wait_for(lambda: status(again, waiting) == "completed")
    again.manager.close()


@pytest.mark.parametrize(("pid", "expected"), [(None, 1), (2**22 + 1, 1), ("own", 1), (1, 0)])
def test_crash_is_noticed_but_other_processes_are_left_alone(
    database: Database, pid: int | str | None, expected: int
) -> None:
    store = ExperimentStore(database)
    identifier = store.create(fast())
    store.start(identifier)
    number = os.getpid() if pid == "own" else pid
    with database.engine.begin() as connection:
        connection.execute(text("UPDATE experiments SET pid = :pid"), {"pid": number})
    assert store.mark_interrupted() == expected
    assert store.experiment(identifier).status == ("interrupted" if expected else "running")
    if not expected:
        services = build_services(database, ModelHub([]))
        with pytest.raises(AppError, match="another process"):
            services.manager.control(identifier, "stop")


def test_queue_is_limited_and_survives_problems(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manager_module, "MAX_QUEUED", 1)
    monkeypatch.setattr(manager_module, "_RETRY_SECONDS", 0.01)
    services = build_services(database, ModelHub([]))
    identifier = services.manager.submit(fast())
    with pytest.raises(AppError, match="queue is full"):
        services.manager.submit(fast())

    real, failures = services.store.next_queued, [OSError("disk"), OSError("disk")]

    def unreliable() -> str | None:
        if failures:
            raise failures.pop()
        return real()

    monkeypatch.setattr(services.store, "next_queued", unreliable)
    services.manager.start()
    wait_for(lambda: status(services, identifier) == "completed")
    services.manager.close()


def match(*players: Any, **changes: Any) -> Any:
    """Return settings of a Playground game."""
    data = {"kind": "match", "game_id": "tic_tac_toe", "live": {"delay_ms": 0}}
    return load_config(data | {"players": [{"agent_id": p} for p in players]} | changes)


def test_person_plays_against_an_agent(services: Services) -> None:
    identifier = services.matches.start(match("human", "rule_based"))
    with pytest.raises(AppError, match="Stop the current game"):
        services.matches.start(match("random", "random"))
    with pytest.raises(AppError, match="No person"):
        services.matches.act(identifier, 1, "0")
    while (state := services.matches.state(identifier)).status == "running":
        if state.legal:
            assert state.seat == 0
            assert state.state is not None
            services.matches.act(identifier, 0, state.legal[0])
        time.sleep(0.002)
    assert (state.status, state.legal) == ("completed", ())
    assert state.last is not None
    assert "ending" in state.last
    (episode,) = services.store.episodes(identifier)
    assert episode.detailed
    assert services.store.experiments(matches=False, limit=5) == []
    assert [e.id for e in services.store.experiments(matches=True, limit=5)] == [identifier]
    with pytest.raises(AppError, match="already over"):
        services.matches.control(identifier, "pause")
    with pytest.raises(AppError, match="not the current"):
        services.matches.state("other")


def test_person_does_not_see_the_treasure(services: Services) -> None:
    identifier = services.matches.start(match("human", game_id="treasure_hunt", difficulty="hard"))
    state = wait_for(lambda: services.matches.state(identifier).state)
    known = {tuple(cell) for cell in state["known"]}
    assert state["treasure"] is None
    assert "shortest_path" not in state
    assert {tuple(cell) for cell in state["obstacles"] + state["coins"]} <= known
    services.matches.control(identifier, "stop")
    wait_for(lambda: services.matches.state(identifier).status == "cancelled")


def test_agent_match_can_be_paused_and_slowed(services: Services) -> None:
    identifier = services.matches.start(match("random", "random", live={"delay_ms": 10_000}))
    wait_for(lambda: services.matches.state(identifier).last)
    services.matches.control(identifier, "pause")
    assert services.matches.state(identifier).status == "paused"
    services.matches.control(identifier, "set_delay", 0)
    services.matches.control(identifier, "resume")
    wait_for(lambda: services.matches.state(identifier).status == "completed")


def test_session_is_required(client: TestClient) -> None:
    unknown = "0" * 36
    for method, path in (
        ("GET", "/api/games"),
        ("GET", "/api/agents"),
        ("GET", "/api/experiments"),
        ("POST", "/api/experiments"),
        ("POST", "/api/experiments/estimate"),
        ("GET", "/api/experiments/compare"),
        ("GET", f"/api/experiments/{unknown}"),
        ("DELETE", f"/api/experiments/{unknown}"),
        ("POST", f"/api/experiments/{unknown}/control"),
        ("GET", f"/api/experiments/{unknown}/episodes"),
        ("GET", f"/api/experiments/{unknown}/export"),
        ("GET", "/api/episodes/1/replay"),
        ("GET", "/api/episodes/1/decisions"),
        ("GET", "/api/strategies"),
        ("GET", f"/api/strategies/{unknown}"),
        ("POST", "/api/matches"),
        ("GET", f"/api/matches/{unknown}"),
        ("POST", f"/api/matches/{unknown}/actions"),
        ("POST", f"/api/matches/{unknown}/control"),
    ):
        assert client.request(method, path).status_code == 401, path


def finished(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    """Run an experiment through the API and return its details."""
    response = client.post("/api/experiments", json=body)
    assert response.status_code == 201, response.text
    path = f"/api/experiments/{response.json()['id']}"
    details: dict[str, Any] = wait_for(
        lambda: (d := client.get(path).json())["status"] == "completed" and d
    )
    return details


def test_whole_path_through_the_api(logged_in: TestClient) -> None:
    client = logged_in
    assert next(g["id"] for g in client.get("/api/games").json()) == "tic_tac_toe"
    agents = {a["id"]: a for a in client.get("/api/agents").json()}
    assert agents["human"]["playground_only"]
    assert agents["learning_reflective"]["needs_llm"]
    assert client.post("/api/experiments/estimate", json=FAST).json()["games"] == 5

    details = finished(client, FAST | {"name": "First"})
    assert details["created_at"].endswith("Z")
    assert (details["config"]["name"], details["games"]) == ("First", 5)
    assert details["metrics"]["play"]["games"] == 5
    path = f"/api/experiments/{details['id']}"
    episodes = client.get(f"{path}/episodes", params={"limit": 2, "offset": 1}).json()
    assert [e["sequence"] for e in episodes] == [2, 3]
    episode = episodes[0]
    boards = client.get(f"/api/episodes/{episode['id']}/replay").json()
    moves = client.get(f"/api/episodes/{episode['id']}/decisions").json()
    assert (len(boards), boards[-1]["finished"]) == (len(moves) + 1, True)

    learning = finished(
        client,
        {
            "kind": "learning",
            "game_id": "tic_tac_toe",
            "agent_id": "learning_value",
            "rounds": 1,
            "games_per_round": 5,
            "validation_games": 2,
            "test_games": 5,
        },
    )
    listed = client.get("/api/experiments").json()
    assert [(e["id"], e["verdict"]) for e in listed] == [
        (learning["id"], "no_evidence"),
        (details["id"], None),
    ]
    strategies = client.get("/api/strategies", params={"experiment_id": learning["id"]}).json()
    assert client.get(f"/api/strategies/{strategies[-1]['id']}").json()["kind"] == "value"
    compared = client.get(
        "/api/experiments/compare", params={"ids": [details["id"], learning["id"]]}
    ).json()
    assert compared[1]["against_first"]["games"] == 5

    table = client.get(f"{path}/export", params={"format": "csv"})
    assert (table.headers["content-type"].split(";")[0], table.text.count("\r\n")) == (
        "text/csv",
        6,
    )
    package = client.get(f"{path}/export")
    assert f"experiment-{details['id']}.json" in package.headers["content-disposition"]
    assert package.json()["format"] == "ai-game-forge-experiment"
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404


def test_api_match(logged_in: TestClient) -> None:
    body = {
        "kind": "match",
        "game_id": "snake",
        "players": [{"agent_id": "human"}],
    }
    path = f"/api/matches/{logged_in.post('/api/matches', json=body).json()['id']}"
    view = wait_for(lambda: (v := logged_in.get(path).json())["legal"] and v)
    assert (view["seat"], view["state"]["game"]) == (0, "snake")
    move = {"seat": 0, "action": "left"}
    assert logged_in.post(f"{path}/actions", json=move).status_code == 422
    move["action"] = "up"
    assert logged_in.post(f"{path}/actions", json=move).status_code == 204
    wait_for(lambda: (logged_in.get(path).json()["last"] or {}).get("action") == "up")
    assert logged_in.post(f"{path}/control", json={"action": "stop"}).status_code == 204
    wait_for(lambda: logged_in.get(path).json()["status"] == "cancelled")


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "match"},
        {"games": 0},
        {"games": 10**6},
        {"seed": -1},
        {"live": {"every": 0}},
        {"opponent_id": "llm"},
        {"unknown": 1},
        {"name": "x" * 101},
    ],
)
def test_wrong_data_is_refused(logged_in: TestClient, change: dict[str, Any]) -> None:
    assert logged_in.post("/api/experiments", json=FAST | change).status_code == 422
    assert logged_in.get("/api/experiments").json() == []


def test_unknown_things(logged_in: TestClient, tmp_path: Path) -> None:
    unknown = "0" * 36
    for path in (
        f"/api/experiments/{unknown}",
        f"/api/experiments/{unknown}/export",
        f"/api/experiments/{unknown}/export?format=csv",
        f"/api/strategies/{unknown}",
        f"/api/matches/{unknown}",
        "/api/episodes/1/replay",
        "/api/episodes/1/decisions",
    ):
        assert logged_in.get(path).status_code == 404, path
    for path in ("/api/experiments/..%2f..%2fetc", "/api/episodes/99999999999999999999/replay"):
        assert logged_in.get(path).status_code in (404, 422), path


def test_metrics_can_be_read_while_games_are_added(services: Services) -> None:
    """Regression: a phase that appeared between two queries caused an error."""
    config = {
        "kind": "learning",
        "game_id": "tic_tac_toe",
        "agent_id": "learning_value",
        "rounds": 1,
        "games_per_round": 1,
        "validation_games": 1,
        "test_games": 1,
    }
    for _ in range(20):
        identifier = services.manager.submit(LearningConfig.model_validate(config))
        while status(services, identifier) != "completed":
            for metrics in services.store.metrics(identifier).values():
                assert sum(metrics.endings.values()) == metrics.games
