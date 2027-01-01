"""WebSocket with live events. It only sends; commands go through REST."""

import asyncio
from contextlib import suppress
from dataclasses import asdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from aigameforge.api.security import SESSION_COOKIE, SessionManager
from aigameforge.composition import Services

MAX_VIEWERS = 10
# A viewer gets events in groups, so that a fast game cannot flood the browser.
_GROUP_SECONDS = 0.03

router = APIRouter()


@router.websocket("/api/live")
async def live(socket: WebSocket) -> None:
    """Send events to one viewer until they leave.

    The first message contains no events. It tells the viewer to fetch the current state
    now, because every later event will reach them or leave a gap in the numbers.

    Args:
        socket: Connection of the viewer.
    """
    app = socket.app
    sessions: SessionManager = app.state.sessions
    allowed = socket.headers.get("origin") in app.state.allowed_origins
    if not allowed or not sessions.is_valid(socket.cookies.get(SESSION_COOKIE)):
        await socket.close(1008)
        return
    services: Services = app.state.services
    if services.bus.viewers >= MAX_VIEWERS:
        await socket.close(1013)
        return
    loop = asyncio.get_running_loop()
    ready = asyncio.Event()

    def wake() -> None:
        """Tell the connection that an event is waiting.

        It is called from the thread of the game.
        """
        with suppress(RuntimeError):  # the server is closing; the game must not notice
            loop.call_soon_threadsafe(ready.set)

    viewer = services.bus.subscribe(wake)
    try:
        await socket.accept()
        leaving = asyncio.create_task(_until_gone(socket))
        try:
            await socket.send_json({"events": []})
            while not leaving.done():
                waiting = asyncio.create_task(ready.wait())
                await asyncio.wait({waiting, leaving}, return_when=asyncio.FIRST_COMPLETED)
                waiting.cancel()
                ready.clear()
                if events := viewer.take():
                    await socket.send_json({"events": [asdict(event) for event in events]})
                    await asyncio.sleep(_GROUP_SECONDS)
        finally:
            leaving.cancel()
    except (WebSocketDisconnect, RuntimeError):
        pass  # the viewer left while a message was being sent
    finally:
        services.bus.unsubscribe(viewer)


async def _until_gone(socket: WebSocket) -> None:
    """Wait until the viewer leaves. One who sends anything is disconnected.

    Args:
        socket: Connection of the viewer.
    """
    message = await socket.receive()
    if message["type"] != "websocket.disconnect":
        with suppress(RuntimeError):
            await socket.close(1008)
