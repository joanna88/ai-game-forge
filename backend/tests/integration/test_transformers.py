"""Transformers provider with a tiny random model built on the spot.

Skipped unless the optional libraries are installed (`make install-transformers`).
"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.llm.base import LLMRequest, LLMTimeoutError, LLMUnavailableError
from aigameforge.llm.store import ModelStore
from aigameforge.llm.transformers_provider import TransformersProvider

TEMPLATE = "{% for m in messages %}{{ m['content'] }} {% endfor %}"


@pytest.fixture
def store(tmp_path: Path) -> ModelStore:
    """Store with two tiny models."""
    pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    tokenizers = pytest.importorskip("tokenizers")
    words = {word: index for index, word in enumerate(["[UNK]", "[EOS]", "rules", "board", "up"])}
    raw = tokenizers.Tokenizer(tokenizers.models.WordLevel(words, unk_token="[UNK]"))
    raw.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    tokenizer = transformers.PreTrainedTokenizerFast(
        tokenizer_object=raw, unk_token="[UNK]", eos_token="[EOS]", chat_template=TEMPLATE
    )
    config = transformers.LlamaConfig(
        vocab_size=len(words),
        hidden_size=16,
        intermediate_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        max_position_embeddings=100_000,
        eos_token_id=None,
        bos_token_id=None,
    )
    for name in ("one", "two"):
        transformers.LlamaForCausalLM(config).save_pretrained(tmp_path / name)
        tokenizer.save_pretrained(tmp_path / name)
    return ModelStore(tmp_path)


def question(model: str = "one", timeout: float = 30, max_tokens: int = 5) -> LLMRequest:
    """Return a short question."""
    return LLMRequest(model, "rules", "board", 0.7, max_tokens, timeout, 2**50)


@pytest.mark.filterwarnings("default")
def test_generate_limits_and_switching(store: ModelStore) -> None:
    provider = TransformersProvider(store)
    first = provider.generate(question(), CancelToken())
    assert (first.prompt_tokens, first.completion_tokens) == (2, 5)
    assert provider.generate(question(), CancelToken()).text == first.text
    assert [m.loaded for m in provider.list_models()] == [True, False]

    with pytest.raises(LLMTimeoutError):
        provider.generate(question(timeout=0.2, max_tokens=50_000), CancelToken())
    cancel = CancelToken()
    cancel.cancel()
    with pytest.raises(RunCancelledError):
        provider.generate(question(max_tokens=50_000), cancel)

    provider.generate(question("two"), CancelToken())
    assert [m.loaded for m in provider.list_models()] == [False, True]
    provider.unload("two")
    assert [m.loaded for m in provider.list_models()] == [False, False]

    (store.root / "one" / "model.safetensors").write_bytes(b"broken")
    for name in ("one", "missing"):
        with pytest.raises(LLMUnavailableError):
            provider.generate(question(name), CancelToken())


def test_missing_libraries_are_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setattr("aigameforge.llm.transformers_provider.find_spec", lambda _name: None)
    provider = TransformersProvider(ModelStore(tmp_path))
    assert "install-transformers" in provider.status().message
    with pytest.raises(LLMUnavailableError, match="Not installed"):
        provider.generate(question(), CancelToken())


def test_big_models_are_compressed_or_divided(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cuda = SimpleNamespace(is_available=lambda: True, device_count=lambda: 2)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda, bfloat16="bf16"))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(BitsAndBytesConfig=dict))
    monkeypatch.setattr("aigameforge.llm.transformers_provider.find_spec", lambda _name: True)
    store = ModelStore(tmp_path)
    assert TransformersProvider(store)._placement() == {"device_map": "sequential"}
    placement = TransformersProvider(store, four_bit=True)._placement()
    assert placement["device_map"] == "auto"
    assert placement["quantization_config"]["load_in_4bit"] is True
    cuda.device_count = lambda: 1
    assert TransformersProvider(store)._placement() == {}


def test_four_bits_need_a_gpu(store: ModelStore) -> None:
    import torch

    if torch.cuda.is_available():
        pytest.skip("There is a GPU.")
    with pytest.raises(LLMUnavailableError, match="NVIDIA"):
        TransformersProvider(store, four_bit=True).generate(question(), CancelToken())
