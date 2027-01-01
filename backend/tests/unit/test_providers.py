"""Model providers against a fake HTTP server."""

import time
from collections.abc import Callable
from threading import Timer
from typing import Any

import pytest

from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.llm import http
from aigameforge.llm.base import LLMProvider, LLMRequest, LLMTimeoutError, LLMUnavailableError
from aigameforge.llm.ollama import OllamaProvider
from aigameforge.llm.openai_compatible import (
    BudgetExceededError,
    CloudBudget,
    HuggingFaceCloudProvider,
    LlamaServerProvider,
)
from tests.fakes import Answer, FakeServer, Handler, RecordedRequest

type Serve = Callable[[Handler], FakeServer]

SCHEMA = {"type": "object"}
CHAT = {
    "choices": [{"message": {"content": "hi"}}],
    "usage": {"prompt_tokens": 100, "completion_tokens": 10},
}
CATALOGUE = {
    "data": [
        {
            "id": "lab/small",
            "providers": [
                {
                    "provider": "host",
                    "status": "live",
                    "pricing": {"input": 1.0, "output": 2.0},
                    "context_length": 8000,
                    "supports_structured_output": True,
                },
                {"provider": "plain", "status": "live", "pricing": {"input": 0, "output": 1}},
                {"provider": "down", "status": "error", "pricing": {"input": 1, "output": 1}},
                {"provider": "unpriced", "status": "live"},
            ],
        }
    ]
}


def question(model: str = "m", timeout: float = 5, max_tokens: int = 50) -> LLMRequest:
    """Return a typical question."""
    return LLMRequest(model, "rules", "board", 0.2, max_tokens, timeout, 2**40 + 7, SCHEMA)


def ollama_answers(received: RecordedRequest) -> Answer:
    """Behave like Ollama with one model."""
    model = {
        "name": "qwen3:1.7b",
        "size": 1000,
        "details": {"parameter_size": "2.0B", "quantization_level": "Q4_K_M"},
    }
    return {
        "/api/version": Answer({"version": "0.40"}),
        "/api/tags": Answer({"models": [model, {"name": "other", "details": None}]}),
        "/api/ps": Answer({"models": [{"name": "qwen3:1.7b"}]}),
        "/api/chat": Answer(
            {"message": {"content": "hi"}, "prompt_eval_count": 12, "eval_count": 3}
        ),
        "/api/generate": Answer({"done": True}),
    }[received.path]


def test_ollama(serve: Serve) -> None:
    server = serve(ollama_answers)
    provider = OllamaProvider(server.url)
    assert provider.status().available
    first, second = provider.list_models()
    assert (first.id, first.size_bytes, first.parameters) == ("qwen3:1.7b", 1000, "2.0B")
    assert (first.loaded, second.loaded) == (True, False)

    response = provider.generate(question(), CancelToken())
    assert (response.text, response.prompt_tokens, response.completion_tokens) == ("hi", 12, 3)
    sent = server.requests[-1].json()
    assert sent["messages"][0] == {"role": "system", "content": "rules"}
    assert sent["messages"][1] == {"role": "user", "content": "board"}
    assert (sent["think"], sent["stream"], sent["format"]) == (False, False, SCHEMA)
    assert sent["options"]["num_predict"] == 50
    assert 0 <= sent["options"]["seed"] < 2**31

    provider.unload("m")
    assert server.requests[-1].json() == {"model": "m", "keep_alive": 0}


def test_llama_server(serve: Serve) -> None:
    models = {"data": [{"id": "file.gguf", "meta": {"size": 5, "n_ctx_train": 9}}]}
    server = serve(lambda r: Answer(models if r.path == "/v1/models" else CHAT))
    provider = LlamaServerProvider(server.url)
    assert provider.status().available
    assert (provider.list_models()[0].id, provider.list_models()[0].context_length) == (
        "file.gguf",
        9,
    )
    assert provider.generate(question(), CancelToken()).completion_tokens == 10
    sent = server.requests[-1].json()
    assert sent["response_format"]["json_schema"]["schema"] == SCHEMA
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_llama_server_not_configured() -> None:
    provider = LlamaServerProvider(None)
    assert "Not configured" in provider.status().message
    with pytest.raises(LLMUnavailableError):
        provider.generate(question(), CancelToken())


def local_providers(url: str) -> list[LLMProvider]:
    """Return both local HTTP providers."""
    return [OllamaProvider(url), LlamaServerProvider(url)]


@pytest.mark.parametrize("index", [0, 1])
def test_server_that_is_off(index: int) -> None:
    provider = local_providers("http://127.0.0.1:9")[index]
    assert "is not running" in provider.status().message
    assert not provider.status().available
    with pytest.raises(LLMUnavailableError, match="is not running"):
        provider.generate(question(), CancelToken())


@pytest.mark.parametrize("index", [0, 1])
def test_time_limit_is_enforced(index: int, serve: Serve) -> None:
    server = serve(lambda _: Answer({}, delay=5))
    started = time.monotonic()
    with pytest.raises(LLMTimeoutError):
        local_providers(server.url)[index].generate(question(timeout=0.2), CancelToken())
    assert time.monotonic() - started < 1


@pytest.mark.parametrize("index", [0, 1])
def test_cancellation_interrupts_waiting(index: int, serve: Serve) -> None:
    server = serve(lambda _: Answer({}, delay=5))
    cancel = CancelToken()
    timer = Timer(0.2, cancel.cancel)
    timer.start()
    started = time.monotonic()
    with pytest.raises(RunCancelledError):
        local_providers(server.url)[index].generate(question(timeout=30), cancel)
    assert time.monotonic() - started < 1
    timer.join()


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("body", [b"", b"not json", b"[1]", b"[" * 100_000])
def test_malformed_server_response(index: int, body: bytes, serve: Serve) -> None:
    provider = local_providers(serve(lambda _: Answer(body)).url)[index]
    with pytest.raises(LLMUnavailableError, match="unexpected response"):
        provider.generate(question(), CancelToken())


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("body", [{}, {"message": 1, "choices": []}, {"choices": [None]}])
def test_missing_text_becomes_empty(index: int, body: Any, serve: Serve) -> None:
    provider = local_providers(serve(lambda _: Answer(body)).url)[index]
    assert provider.generate(question(), CancelToken()).text == ""


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("odd", ["x", [1], -5, True, 10**30, None])
def test_strange_values_are_unknown(index: int, odd: Any, serve: Serve) -> None:
    models = [{"name": "m", "id": "m", "size": odd, "details": odd, "meta": odd}, odd]
    body = {"models": models, "data": models, "prompt_eval_count": odd, "eval_count": odd}
    usage = {"prompt_tokens": odd, "completion_tokens": odd}
    answer = Answer(body | {"message": odd, "choices": [{"message": odd}], "usage": usage})
    provider = local_providers(serve(lambda _: answer).url)[index]
    (model,) = provider.list_models()
    assert (model.id, model.size_bytes, model.context_length) == ("m", None, None)
    response = provider.generate(question(), CancelToken())
    assert (response.prompt_tokens, response.completion_tokens) == (None, None)


def test_missing_model_and_server_error(serve: Serve) -> None:
    with pytest.raises(LLMUnavailableError, match="ollama pull m"):
        OllamaProvider(serve(lambda _: Answer({}, 404)).url).generate(question(), CancelToken())
    with pytest.raises(LLMUnavailableError, match="HTTP 500"):
        OllamaProvider(serve(lambda _: Answer({}, 500)).url).generate(question(), CancelToken())


def test_too_large_response(serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "MAX_BODY", 100)
    provider = OllamaProvider(serve(lambda _: Answer(b"x" * 1000)).url)
    with pytest.raises(LLMUnavailableError, match="too much data"):
        provider.generate(question(), CancelToken())


def cloud(server: FakeServer, limit: float = 1) -> HuggingFaceCloudProvider:
    """Return an enabled cloud provider that talks to the fake server."""
    return HuggingFaceCloudProvider("hf_test", CloudBudget(limit), enabled=True, url=server.url)


def cloud_answers(received: RecordedRequest) -> Answer:
    """Behave like the cloud."""
    return Answer(CATALOGUE if received.path == "/v1/models" else CHAT)


def test_cloud_sends_nothing_when_off(serve: Serve) -> None:
    server = serve(cloud_answers)
    for token, enabled in ((None, True), ("hf_test", False)):
        provider = HuggingFaceCloudProvider(token, CloudBudget(1), enabled=enabled, url=server.url)
        assert not provider.status().available
        with pytest.raises(LLMUnavailableError, match="turned off"):
            provider.generate(question("lab/small:host"), CancelToken())
    assert server.requests == []


def test_cloud_models_prices_and_cost(serve: Serve) -> None:
    server = serve(cloud_answers)
    provider = cloud(server)
    models = provider.list_models()
    assert [model.id for model in models] == ["lab/small:host", "lab/small:plain"]
    assert (models[0].input_price, models[0].output_price) == (1.0, 2.0)

    provider.generate(question("lab/small:host"), CancelToken())
    assert provider.budget.spent == pytest.approx((100 * 1 + 10 * 2) / 1e6)
    sent = server.requests[-1]
    assert sent.headers["authorization"] == "Bearer hf_test"
    assert "response_format" in sent.json()
    provider.generate(question("lab/small:plain"), CancelToken())
    assert "response_format" not in server.requests[-1].json()
    assert "$0.0001" in provider.status().message


def test_cloud_requires_a_named_host(serve: Serve) -> None:
    server = serve(cloud_answers)
    with pytest.raises(LLMUnavailableError, match="host company"):
        cloud(server).generate(question("lab/small"), CancelToken())
    assert [r.path for r in server.requests] == ["/v1/models"]


def test_cloud_stops_before_exceeding_the_limit(serve: Serve) -> None:
    server = serve(cloud_answers)
    provider = cloud(server, limit=0.001)
    asked = 0
    with pytest.raises(BudgetExceededError):
        for _ in range(100):
            provider.generate(question("lab/small:host"), CancelToken())
            asked += 1
    assert 0 < asked < 9
    assert provider.budget.spent <= 0.001
    assert len(server.requests) == asked + 1


def test_cloud_counts_unknown_usage_at_the_highest_cost(serve: Serve) -> None:
    server = serve(
        lambda r: Answer(CATALOGUE if r.path == "/v1/models" else {"choices": []}, delay=0)
    )
    provider = cloud(server)
    provider.generate(question("lab/small:host"), CancelToken())
    assert provider.budget.spent > (50 * 2) / 1e6


@pytest.mark.parametrize(("status", "text"), [(401, "token"), (402, "credits"), (404, "model")])
def test_cloud_errors_cost_nothing(status: int, text: str, serve: Serve) -> None:
    server = serve(lambda r: Answer(CATALOGUE) if r.path == "/v1/models" else Answer({}, status))
    provider = cloud(server)
    with pytest.raises(LLMUnavailableError, match=text):
        provider.generate(question("lab/small:host"), CancelToken())
    assert provider.budget.spent == 0


def test_cloud_waits_when_overloaded(serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(HuggingFaceCloudProvider, "RETRY_DELAY", 0.01)
    answers = [Answer({}, 429), Answer({}, 503), Answer(CHAT)]
    server = serve(lambda r: Answer(CATALOGUE) if r.path == "/v1/models" else answers.pop(0))
    assert cloud(server).generate(question("lab/small:host"), CancelToken()).text == "hi"


def test_proxy_settings_are_ignored(serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    assert OllamaProvider(serve(ollama_answers).url).status().available
