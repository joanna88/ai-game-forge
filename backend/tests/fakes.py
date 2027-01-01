"""Test doubles: scripted model providers and a local HTTP server."""

import json
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any

from aigameforge.core.cancel import CancelToken
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderStatus,
)


class FakeProvider(LLMProvider):
    """Common part of the test doubles."""

    id = "fake"
    name = "Fake"

    def status(self) -> ProviderStatus:
        """Always available."""
        return ProviderStatus(True, "")

    def list_models(self) -> list[ModelInfo]:
        """Offer one model."""
        return [ModelInfo("fake")]


class ScriptedProvider(FakeProvider):
    """Return the given answers in order; an exception in the script is raised."""

    def __init__(self, *answers: str | LLMResponse | Exception) -> None:
        """Store the script."""
        self._answers = list(answers)
        self.requests: list[LLMRequest] = []
        self.on_request: Callable[[], None] = lambda: None

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Record the request and play back the next answer."""
        self.requests.append(question)
        self.on_request()
        cancel.raise_if_cancelled()
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return LLMResponse(answer) if isinstance(answer, str) else answer


class FirstLegalProvider(FakeProvider):
    """Always answer with the first action allowed by the prompt."""

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Read the legal actions from the prompt, as a model would."""
        line = next(p for p in question.prompt.split("\n\n") if p.startswith("Legal actions: "))
        action = line.removeprefix("Legal actions: ").split(", ")[0]
        return LLMResponse(f'{{"action": "{action}", "reason": "first"}}', 10, 5)


type Handler = Callable[["RecordedRequest"], "Answer"]


@dataclass
class RecordedRequest:
    """A request received by the fake server."""

    method: str
    path: str
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        """Return the body as JSON."""
        return json.loads(self.body)


@dataclass
class Answer:
    """What the fake server sends back."""

    body: object = b""
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    delay: float = 0


class FakeServer:
    """A real HTTP server on the local computer with scripted answers."""

    def __init__(self, handler: Handler) -> None:
        """Start serving; `handler` decides about every answer."""
        self.requests: list[RecordedRequest] = []
        self.stopping = Event()
        server = self

        class _Handler(BaseHTTPRequestHandler):
            def _serve(self) -> None:
                size = int(self.headers.get("Content-Length", 0))
                headers = {key.lower(): value for key, value in self.headers.items()}
                received = RecordedRequest(self.command, self.path, headers, self.rfile.read(size))
                server.requests.append(received)
                answer = handler(received)
                server.stopping.wait(answer.delay)
                body = answer.body
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                with suppress(OSError):
                    self.send_response(answer.status)
                    for key, value in answer.headers.items():
                        self.send_header(key, value)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            do_GET = do_POST = _serve

            def log_message(self, format: str, *args: object) -> None:
                """Keep test output quiet."""

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self) -> None:
        """Stop serving."""
        self.stopping.set()
        self._server.shutdown()
        self._server.server_close()
