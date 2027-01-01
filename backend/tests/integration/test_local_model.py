"""Trial with a real model in Ollama. Run it with `make test-model`."""

import pytest

from aigameforge.agents.llm_agent import LLMAgent
from aigameforge.agents.random_agent import RandomAgent
from aigameforge.config import Settings
from aigameforge.core.cancel import CancelToken
from aigameforge.experiments.runner import run_episode
from aigameforge.games.registry import create_game
from aigameforge.llm.base import LLMRequest, LLMSettings, LLMTimeoutError
from aigameforge.llm.ollama import OllamaProvider

pytestmark = pytest.mark.local_model


@pytest.fixture
def provider() -> OllamaProvider:
    """Ollama on the local computer; the test is skipped when it is off or empty."""
    ollama = OllamaProvider(Settings().ollama_url)
    if not ollama.status().available or not ollama.list_models():
        pytest.skip("Ollama is not running or has no models")
    return ollama


def test_model_plays_a_whole_game(provider: OllamaProvider) -> None:
    model = provider.list_models()[0].id
    agent = LLMAgent(provider, LLMSettings(model=model, timeout_seconds=120))
    episode = run_episode(create_game("tic_tac_toe"), [agent, RandomAgent()], 1)
    stats = episode.players[0]
    assert stats.fallback_moves < stats.moves
    assert stats.prompt_tokens
    assert stats.completion_tokens
    assert any(info.id == model and info.loaded for info in provider.list_models())


def test_real_time_limit(provider: OllamaProvider) -> None:
    model = provider.list_models()[0].id
    question = LLMRequest(model, "", "Write a very long story.", 0.5, 4000, 0.5, 1)
    with pytest.raises(LLMTimeoutError):
        provider.generate(question, CancelToken())
