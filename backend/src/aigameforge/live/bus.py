"""Passing events to viewers without ever slowing a game down."""

from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Condition, Lock

type Publish = Callable[[str, Mapping[str, object]], None]

QUEUE_LENGTH = 200


@dataclass(frozen=True, slots=True)
class LiveEvent:
    """Something a viewer may want to see.

    Attributes:
        number: Consecutive number; a gap means that events were lost.
        kind: Kind of event, e.g. `move` or `progress`.
        data: Contents, ready to be sent as JSON.
    """

    number: int
    kind: str
    data: Mapping[str, object]


class Subscription:
    """Events waiting for one viewer. The oldest are dropped when the viewer is slow.

    A gap in the numbers of events tells the viewer that something was dropped.
    """

    def __init__(self, wake: Callable[[], None] | None = None) -> None:
        """Create an empty queue; `wake` is called after every new event.

        Args:
            wake: Function called after every new event.
        """
        self._wake = wake
        self._events: deque[LiveEvent] = deque(maxlen=QUEUE_LENGTH)
        self._changed = Condition()

    def put(self, event: LiveEvent) -> None:
        """Add an event; never waits.

        Args:
            event: The event to add.
        """
        with self._changed:
            self._events.append(event)
            self._changed.notify()
        if self._wake:
            self._wake()

    def get(self, timeout: float) -> LiveEvent | None:
        """Return the oldest event, or `None` when none came in time.

        Args:
            timeout: Seconds to wait.

        Returns:
            The event, which is removed from the queue.
        """
        with self._changed:
            if self._changed.wait_for(lambda: bool(self._events), timeout):
                return self._events.popleft()
            return None

    def take(self) -> list[LiveEvent]:
        """Return all waiting events at once.

        Returns:
            Events from the oldest; the queue is left empty.
        """
        with self._changed:
            events = list(self._events)
            self._events.clear()
            return events


class EventBus:
    """Send every event to all current viewers.

    Games publish events without knowing who is watching. The API subscribes on behalf of each
    open page.
    """

    def __init__(self) -> None:
        """Start without viewers."""
        self._lock = Lock()
        self._number = 0
        self._viewers: list[Subscription] = []

    def publish(self, kind: str, data: Mapping[str, object]) -> None:
        """Send an event; returns at once, even when nobody reads.

        Args:
            kind: Kind of event, e.g. `move` or `progress`.
            data: Contents of the event.
        """
        with self._lock:
            self._number += 1
            event = LiveEvent(self._number, kind, data)
            for viewer in self._viewers:
                viewer.put(event)

    @property
    def viewers(self) -> int:
        """Number of current viewers."""
        with self._lock:
            return len(self._viewers)

    def subscribe(self, wake: Callable[[], None] | None = None) -> Subscription:
        """Add a viewer, who gets events from now on.

        Args:
            wake: Called from the game's thread after every event; must return at once.

        Returns:
            The viewer's queue of events, to be given to `unsubscribe` at the end.
        """
        viewer = Subscription(wake)
        with self._lock:
            self._viewers.append(viewer)
        return viewer

    def unsubscribe(self, viewer: Subscription) -> None:
        """Remove a viewer.

        Args:
            viewer: The queue received from `subscribe`.
        """
        with self._lock:
            if viewer in self._viewers:
                self._viewers.remove(viewer)
