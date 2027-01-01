"""The WebSocket with live events."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from aigameforge.api import live_routes
from aigameforge.live.bus import QUEUE_LENGTH, EventBus
from tests.conftest import ORIGIN

SERIES = {"kind": "series", "game_id": "snake", "agent_id": "rule_based", "games": 3}
HEADERS = {"Origin": ORIGIN}
LIVE = ORIGIN.replace("http", "ws") + "/api/live"


def events(socket: Any) -> Iterator[dict[str, Any]]:
    """Return events one by one."""
    while True:
        yield from socket.receive_json()["events"]


def until_finished(socket: Any, identifier: str) -> list[dict[str, Any]]:
    """Return all events up to the end of an experiment."""
    received = []
    for event in events(socket):
        received.append(event)
        same = event["data"].get("experiment_id") == identifier
        if same and event["kind"] == "status" and event["data"]["status"] == "completed":
            return received
    raise AssertionError


def test_watched_game_arrives_in_order(logged_in: TestClient) -> None:
    with logged_in.websocket_connect(LIVE, headers=HEADERS) as socket:
        assert socket.receive_json() == {"events": []}
        body = SERIES | {"live": {"numbers": [2], "delay_ms": 1}}
        identifier = logged_in.post("/api/experiments", json=body).json()["id"]
        received = until_finished(socket, identifier)
    numbers = [event["number"] for event in received]
    assert numbers == list(range(numbers[0], numbers[0] + len(numbers)))
    games = [e for e in received if e["kind"] in ("game_started", "move", "game_finished")]
    assert {event["data"]["game"] for event in games} == {2}
    assert (games[0]["kind"], games[-1]["kind"]) == ("game_started", "game_finished")
    moves = [e["data"] for e in games if e["kind"] == "move"]
    assert [m["move"] for m in moves] == [m["state"]["moves"] for m in moves]
    assert [m["move"] for m in moves] == list(range(1, len(moves) + 1))
    # What was seen live is what was stored.
    game = logged_in.get(f"/api/experiments/{identifier}/episodes").json()[1]
    boards = logged_in.get(f"/api/episodes/{game['id']}/replay").json()
    assert [m["state"] for m in moves] == boards[1:]


def test_person_is_told_about_their_turn(logged_in: TestClient) -> None:
    with logged_in.websocket_connect(LIVE, headers=HEADERS) as socket:
        players = [{"agent_id": "human"}]
        body = {"kind": "match", "game_id": "snake", "players": players}
        match = logged_in.post("/api/matches", json=body).json()["id"]
        turn = next(event for event in events(socket) if event["kind"] == "turn")["data"]
        assert (turn["experiment_id"], turn["seat"]) == (match, 0)
        # The person can move at once, because the turn is announced when it is open.
        move = {"seat": 0, "action": turn["legal"][0]}
        assert logged_in.post(f"/api/matches/{match}/actions", json=move).status_code == 204
        made = next(event for event in events(socket) if event["kind"] == "move")
        assert made["data"]["action"] == turn["legal"][0]


@pytest.mark.parametrize("origin", ["http://evil.example", "http://localhost:3000", None])
def test_foreign_pages_are_refused(logged_in: TestClient, origin: str | None) -> None:
    headers = {"Origin": origin} if origin else {}
    if origin is None:
        del logged_in.headers["Origin"]
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        logged_in.websocket_connect(LIVE, headers=headers),
    ):
        pass
    assert refused.value.code == 1008


def test_session_is_required(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(LIVE, headers=HEADERS),
    ):
        pass


def test_foreign_host_is_refused(logged_in: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        logged_in.websocket_connect(LIVE, headers=HEADERS | {"Host": "evil.example"}),
    ):
        pass


def test_viewer_who_talks_is_disconnected(logged_in: TestClient) -> None:
    with logged_in.websocket_connect(LIVE, headers=HEADERS) as socket:
        socket.receive_json()
        socket.send_text("stop everything")
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 1008


def test_number_of_viewers_is_limited(
    logged_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_routes, "MAX_VIEWERS", 1)
    with logged_in.websocket_connect(LIVE, headers=HEADERS) as first:
        first.receive_json()
        with (
            pytest.raises(WebSocketDisconnect) as refused,
            logged_in.websocket_connect(LIVE, headers=HEADERS),
        ):
            pass
        assert refused.value.code == 1013
    with logged_in.websocket_connect(LIVE, headers=HEADERS) as again:
        again.receive_json()  # leaving frees the place


def test_lost_events_leave_a_gap() -> None:
    bus = EventBus()
    viewer = bus.subscribe()
    for number in range(QUEUE_LENGTH + 5):
        bus.publish("move", {"n": number})
    received = viewer.take()
    assert (len(received), received[0].number, viewer.take()) == (QUEUE_LENGTH, 6, [])


def test_late_viewer_gets_the_current_board(logged_in: TestClient) -> None:
    body = SERIES | {"live": {"every": 1, "delay_ms": 10_000}}
    identifier = logged_in.post("/api/experiments", json=body).json()["id"]
    live = None
    while live is None or live["last"].get("move") != 1:
        live = logged_in.get(f"/api/experiments/{identifier}").json()["live"]
    assert (live["state"]["game"], live["state"]["moves"]) == ("snake", 1)
    logged_in.post(f"/api/experiments/{identifier}/control", json={"action": "stop"})


def test_dashboard_trend_and_strategy_through_the_api(logged_in: TestClient) -> None:
    learning = {
        "kind": "learning",
        "game_id": "snake",
        "agent_id": "learning_value",
        "rounds": 1,
        "games_per_round": 20,
        "validation_games": 5,
        "test_games": 5,
    }
    with logged_in.websocket_connect(LIVE, headers=HEADERS) as socket:
        identifier = logged_in.post("/api/experiments", json=learning).json()["id"]
        until_finished(socket, identifier)
    assert logged_in.get("/api/dashboard").json()["experiments"] == 1
    points = logged_in.get(f"/api/experiments/{identifier}/trend").json()
    assert {point["phase"] for point in points} >= {"baseline", "validation", "train"}
    versions = logged_in.get("/api/strategies", params={"experiment_id": identifier}).json()
    details = logged_in.get(f"/api/strategies/{versions[-1]['id']}").json()
    assert details["description"]["has_parent"]
    assert details["description"]["new_situations"] == details["description"]["situations"] > 0
