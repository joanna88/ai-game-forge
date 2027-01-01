"""Sharing one model slot between games."""

import time
from threading import Thread

import pytest

from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.core.errors import AppError
from aigameforge.llm.base import LLMRequest, LLMResponse, LLMUnavailableError
from aigameforge.llm.hub import ModelHub
from tests.fakes import FakeProvider


class SlowProvider(FakeProvider):
    """Record overlapping questions and unloaded models."""

    def __init__(self, name: str = "fake", *, cloud: bool = False) -> None:
        """Set the identity."""
        self.id = self.name = name
        self.is_cloud = cloud
        self.running = self.most = 0
        self.unloaded: list[str] = []

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Take a moment to answer."""
        self.running += 1
        self.most = max(self.most, self.running)
        time.sleep(0.02)
        self.running -= 1
        return LLMResponse("ok")

    def unload(self, model: str) -> None:
        """Remember the model, then fail as a stopped server would."""
        self.unloaded.append(model)
        raise LLMUnavailableError("off")


def ask(hub: ModelHub, provider: str, model: str, cancel: CancelToken | None = None) -> None:
    """Ask a trivial question."""
    question = LLMRequest(model, "", "", 0, 1, 1, 0)
    hub.get(provider).generate(question, cancel or CancelToken())


def test_one_question_at_a_time() -> None:
    provider = SlowProvider()
    hub = ModelHub([provider])
    threads = [Thread(target=ask, args=(hub, "fake", "m")) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert provider.most == 1


def test_waiting_can_be_cancelled() -> None:
    hub = ModelHub([SlowProvider()])
    cancel = CancelToken()
    cancel.cancel()
    with hub._busy, pytest.raises(RunCancelledError):
        ask(hub, "fake", "m", cancel)


def test_previous_local_model_is_unloaded() -> None:
    local, cloud = SlowProvider("local"), SlowProvider("cloud", cloud=True)
    hub = ModelHub([local, cloud])
    for provider, model in (("local", "a"), ("local", "a"), ("cloud", "x"), ("local", "b")):
        ask(hub, provider, model)
    assert local.unloaded == ["a"]
    assert cloud.unloaded == []


def test_unknown_provider() -> None:
    with pytest.raises(AppError, match="no such model provider"):
        ModelHub([]).get("x")


def test_loading_a_model_does_not_spoil_the_measurements() -> None:
    class Loading(SlowProvider):
        first = True

        def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
            time.sleep(0.2 if self.first else 0)
            self.first = False
            return LLMResponse("ok", 100, 10)

    hub = ModelHub([Loading()])
    assert hub.typical_answer("fake", "m") is None
    ask(hub, "fake", "m")
    alone = hub.typical_answer("fake", "m")
    assert alone is not None
    assert alone.with_loading
    ask(hub, "fake", "m")
    ask(hub, "fake", "other")
    ask(hub, "fake", "m")
    typical = hub.typical_answer("fake", "m")
    assert typical is not None
    assert typical.seconds < 0.1
    assert (typical.prompt_tokens, typical.with_loading) == (100, False)
