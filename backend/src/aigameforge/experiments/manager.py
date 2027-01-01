"""Queue of experiments, run one at a time in the background."""

import logging
from collections.abc import Mapping
from threading import Condition, Thread
from typing import Literal

from aigameforge.core.errors import AppError
from aigameforge.experiments.config import ExperimentConfig
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.execution import NOT_SAVED, check_config, execute
from aigameforge.experiments.store import ExperimentStore
from aigameforge.live.bus import EventBus
from aigameforge.live.state import LiveGame, LiveState
from aigameforge.llm.hub import ModelHub

type Action = Literal["pause", "resume", "stop", "watch_next", "set_delay"]

MAX_QUEUED = 50
_STOP_SECONDS = 10
_RETRY_SECONDS = 5
_logger = logging.getLogger(__name__)


class ExperimentManager:
    """Accept experiments, run them in order and pass on commands.

    One thread runs all experiments, because they share one computer and one model. The queue is
    stored in the database, so it survives a restart.
    """

    def __init__(self, store: ExperimentStore, hub: ModelHub, bus: EventBus) -> None:
        """Prepare the manager; `start` begins the work.

        Args:
            store: Where experiments are stored.
            hub: Access to models.
            bus: Where events for viewers are published.
        """
        self._store = store
        self._hub = hub
        self._bus = bus
        self._changed = Condition()
        self._closing = False
        self._current: tuple[str, RunControl] | None = None
        self._progress: dict[str, object] = {}
        self._live = LiveState()
        self._unrecorded: str | None = None  # an experiment whose end could not be saved
        self._worker = Thread(target=self._work, name="experiments", daemon=True)

    def start(self) -> None:
        """Mark experiments broken by a crash and continue with the queue."""
        self._store.mark_interrupted()
        self._worker.start()

    def close(self) -> None:
        """Interrupt the current experiment. The queue stays for the next start."""
        with self._changed:
            self._closing = True
            if self._current:
                self._current[1].stop(interrupted=True)
            self._changed.notify_all()
        if self._worker.is_alive():
            self._worker.join(_STOP_SECONDS)

    def submit(self, config: ExperimentConfig) -> str:
        """Add an experiment to the queue and return its identifier.

        Args:
            config: Settings of the experiment.

        Returns:
            The identifier of the experiment.

        Raises:
            AppError: When the settings do not fit together or the queue is full.
        """
        check_config(config, self._store, self._hub)
        with self._changed:
            if self._store.queued() >= MAX_QUEUED:
                raise AppError("queue_full", "The queue is full.", 429)
            identifier = self._store.create(config)
            self._changed.notify_all()
        return identifier

    def progress(self, experiment_id: str) -> dict[str, object] | None:
        """Return the latest progress of the running experiment, if there is any yet.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            Number of finished games, number of all games and the phase.
        """
        with self._changed:
            if self._current and self._current[0] == experiment_id:
                return dict(self._progress) or None
            return None

    def live_game(self, experiment_id: str) -> LiveGame | None:
        """Return the watched game of the running experiment, if there is one.

        Args:
            experiment_id: Identifier of the experiment.

        Returns:
            The board with the latest event.
        """
        with self._changed:
            if self._current and self._current[0] == experiment_id:
                return self._live.current()
            return None

    def control(self, experiment_id: str, action: Action, delay_ms: int = 0) -> None:
        """Pass a command to an experiment.

        Args:
            experiment_id: Identifier of the experiment.
            action: What to do: pause, resume, stop, watch the next game or change the speed.
            delay_ms: New pause after each move, used only when the speed changes.

        Raises:
            AppError: When the experiment does not exist or cannot take this command.
        """
        with self._changed:
            if self._current and self._current[0] == experiment_id:
                self._steer(experiment_id, self._current[1], action, delay_ms)
                return
        if action == "stop" and self._store.cancel_queued(experiment_id):
            return
        status = self._store.experiment(experiment_id).status
        if status in ("running", "paused"):
            message = "This experiment runs in another process, e.g. in the terminal."
        elif status == "queued":
            message = "This experiment has not started yet."
        else:
            message = "This experiment is already over."
        raise AppError("not_running", message, 409)

    def _steer(
        self, experiment_id: str, control: RunControl, action: Action, delay_ms: int
    ) -> None:
        """Carry out a command for the running experiment.

        Args:
            experiment_id: Identifier of the experiment.
            control: Control of the running experiment.
            action: What to do: pause, resume, stop, watch the next game or change the speed.
            delay_ms: New pause after each move, used only when the speed changes.
        """
        match action:
            case "pause" | "resume":
                paused = action == "pause"
                control.pause() if paused else control.resume()
                self._store.set_paused(experiment_id, paused=paused)
                self._bus.publish(
                    "status",
                    {"experiment_id": experiment_id, "status": "paused" if paused else "running"},
                )
            case "stop":
                control.stop()
            case "watch_next":
                control.watch_next()
            case "set_delay":
                control.set_delay(delay_ms)

    def _work(self) -> None:
        """Run experiments until the program closes. An error in one does not end the loop."""
        while True:
            try:
                if not self._run_next():
                    return
            except Exception:  # e.g. a full disk; the queue must survive it
                _logger.exception("The experiment queue had a problem")
                with self._changed:
                    self._changed.wait(_RETRY_SECONDS)

    def _run_next(self) -> bool:
        """Wait for an experiment and run it; return `False` when closing.

        Returns:
            Whether the queue should go on.
        """
        if self._unrecorded:
            self._store.finish(self._unrecorded, "failed", error=NOT_SAVED)
            self._unrecorded = None
        with self._changed:
            while True:
                if self._closing:
                    return False
                identifier = self._store.next_queued()
                if identifier is not None:
                    break
                self._changed.wait()
            control = RunControl()
            self._current, self._progress = (identifier, control), {}
            self._live.clear()
        try:
            execute(identifier, self._store, self._hub, control, self._publish)
        except Exception:
            self._unrecorded = identifier
            raise
        finally:
            with self._changed:
                self._current = None
        return True

    def _publish(self, kind: str, data: Mapping[str, object]) -> None:
        """Remember the latest state and pass the event on.

        Args:
            kind: Kind of event.
            data: Contents of the event.
        """
        if kind == "progress":
            with self._changed:
                self._progress = {k: v for k, v in data.items() if k != "experiment_id"}
        elif kind != "status":
            self._live.update(data)
        self._bus.publish(kind, data)
