"""The Playground: one game at a time, also with a person."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from threading import Lock, Thread
from typing import Literal

from aigameforge.agents.human import HumanAgent
from aigameforge.core.errors import AppError
from aigameforge.experiments.config import MatchConfig
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.execution import build_agent, check_config, execute
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import Action
from aigameforge.games.registry import create_game
from aigameforge.live.bus import EventBus
from aigameforge.live.state import LiveState
from aigameforge.llm.hub import ModelHub

type MatchAction = Literal["pause", "resume", "stop", "set_delay"]

_STOP_SECONDS = 10


@dataclass(frozen=True, slots=True)
class MatchState:
    """The current or latest game.

    Attributes:
        id: Identifier of the game, the same as of a stored experiment.
        status: `running`, `paused` or how the game ended.
        error: What went wrong, if anything.
        seat: Seat of the person whose turn it is, or `None`.
        legal: Moves that person can make.
        state: The board, or `None` before the first one is ready.
        last: The latest move or the result.
    """

    id: str
    status: str
    error: str
    seat: int | None
    legal: tuple[Action, ...]
    state: Mapping[str, object] | None
    last: Mapping[str, object] | None


class MatchManager:
    """Run Playground games in the background, independently of experiments.

    A game here does not wait in the queue of experiments.
    """

    def __init__(self, store: ExperimentStore, hub: ModelHub, bus: EventBus) -> None:
        """Start without a game.

        Args:
            store: Where experiments are stored.
            hub: Access to models.
            bus: Where events for viewers are published.
        """
        self._store = store
        self._hub = hub
        self._bus = bus
        self._lock = Lock()
        self._thread: Thread | None = None
        self._control = RunControl()
        self._humans: dict[int, HumanAgent] = {}
        self._id: str | None = None
        self._status: dict[str, str] = {}
        self._live = LiveState()

    def start(self, config: MatchConfig) -> str:
        """Start a game and return its identifier.

        Args:
            config: Settings of the game.

        Returns:
            The identifier of the game.

        Raises:
            AppError: When the settings do not fit or another game is still running.
        """
        check_config(config, self._store, self._hub)
        game = create_game(config.game_id).spec
        agents = [build_agent(player, game, self._store, self._hub) for player in config.players]
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise AppError("match_running", "Stop the current game first.", 409)
            self._humans = {i: a for i, a in enumerate(agents) if isinstance(a, HumanAgent)}
            self._control = RunControl()
            self._id = identifier = self._store.create(config, queued=False)
            for seat, person in self._humans.items():
                person.on_turn = partial(self._announce_turn, identifier, seat)
            self._status = {"status": "running"}
            self._live.clear()
            self._thread = Thread(
                target=execute,
                args=(identifier, self._store, self._hub, self._control, self._publish, agents),
                name="playground",
                daemon=True,
            )
            self._thread.start()
        return identifier

    def state(self, match_id: str) -> MatchState:
        """Return the game as a viewer should see it now.

        Args:
            match_id: Identifier of the game.

        Returns:
            The board, the status and, when a person has to move, the legal moves.

        Raises:
            AppError: When this is not the current or latest game.
        """
        with self._lock:
            self._require(match_id)
            waiting = [(seat, human.legal) for seat, human in self._humans.items() if human.legal]
            seat, legal = waiting[0] if waiting else (None, ())
            live = self._live.current()
            return MatchState(
                id=match_id,
                status=self._status["status"],
                error=self._status.get("error", ""),
                seat=seat,
                legal=legal,
                state=live.state if live else None,
                last=live.last if live else None,
            )

    def act(self, match_id: str, seat: int, action: Action) -> None:
        """Make a move for a person.

        Args:
            match_id: Identifier of the game.
            seat: Number of the seat of the person.
            action: Identifier of the move.

        Raises:
            AppError: When it is not their turn or the move is not allowed.
        """
        with self._lock:
            self._require(match_id)
            human = self._humans.get(seat)
        if human is None:
            raise AppError("not_human", "No person plays at this seat.", 409)
        human.submit(action)

    def control(self, match_id: str, action: MatchAction, delay_ms: int = 0) -> None:
        """Pass a command to the game.

        Args:
            match_id: Identifier of the game.
            action: What to do: pause, resume, stop or change the speed.
            delay_ms: New pause after each move, used only when the speed changes.

        Raises:
            AppError: When the game is not running.
        """
        with self._lock:
            self._require(match_id)
            if self._status["status"] not in ("running", "paused"):
                raise AppError("not_running", "This game is already over.", 409)
            control = self._control
            match action:
                case "pause" | "resume":
                    paused = action == "pause"
                    control.pause() if paused else control.resume()
                    self._status = {"status": "paused" if paused else "running"}
                    self._store.set_paused(match_id, paused=paused)
                    self._bus.publish("status", {"experiment_id": match_id, **self._status})
                case "stop":
                    control.stop()
                case "set_delay":
                    control.set_delay(delay_ms)

    def close(self) -> None:
        """Interrupt the current game."""
        self._control.stop(interrupted=True)
        if self._thread:
            self._thread.join(_STOP_SECONDS)

    def _require(self, match_id: str) -> None:
        """Check that the identifier belongs to the current game.

        Args:
            match_id: Identifier of the game.

        Raises:
            AppError: When it is another game.
        """
        if match_id != self._id:
            raise AppError("unknown_match", "This is not the current game.", 404)

    def _announce_turn(self, match_id: str, seat: int, legal: tuple[Action, ...]) -> None:
        """Tell viewers that the game waits for a person.

        Args:
            match_id: Identifier of the game.
            seat: Number of the seat of the person.
            legal: Moves the person can make.
        """
        self._bus.publish("turn", {"experiment_id": match_id, "seat": seat, "legal": legal})

    def _publish(self, kind: str, data: Mapping[str, object]) -> None:
        """Remember the latest state and pass the event on.

        Args:
            kind: Kind of event.
            data: Contents of the event.
        """
        with self._lock:
            if kind == "status":
                self._status = {"status": str(data["status"]), "error": str(data.get("error", ""))}
            elif kind != "progress":
                self._live.update(data)
        self._bus.publish(kind, data)
