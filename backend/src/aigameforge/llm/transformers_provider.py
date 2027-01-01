"""Models running inside the application through Hugging Face Transformers.

Transformers and PyTorch are an optional installation, so they are imported only
when a model is actually used.
"""

import gc
import time
from importlib.util import find_spec
from typing import Any

from aigameforge.core.cancel import CancelToken
from aigameforge.core.errors import AppError
from aigameforge.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    LLMUnavailableError,
    ModelInfo,
    ProviderStatus,
)
from aigameforge.llm.store import ModelStore


class TransformersProvider(LLMProvider):
    """Run safetensors models from the models directory, one at a time.

    Only the safetensors format is accepted, because its files cannot contain code.
    """

    id = "transformers"
    name = "Transformers"

    def __init__(self, store: ModelStore) -> None:
        """Take the directory with models.

        Args:
            store: Directory with models.
        """
        self._store = store
        self._loaded: tuple[str, Any, Any] | None = None

    def status(self) -> ProviderStatus:
        """Check whether the optional libraries are installed.

        Returns:
            Whether they are there, with the command that installs them.
        """
        if find_spec("torch") is None or find_spec("transformers") is None:
            return ProviderStatus(False, "Not installed. Run: make install-transformers")
        return ProviderStatus(True, "Installed")

    def list_models(self) -> list[ModelInfo]:
        """Return the safetensors models on disk.

        Returns:
            Models with their size and whether they are in memory.
        """
        return [
            ModelInfo(
                id=model.id,
                size_bytes=model.size_bytes,
                loaded=self._loaded is not None and self._loaded[0] == model.id,
            )
            for model in self._store.list_models()
            if model.kind == "safetensors"
        ]

    def generate(self, question: LLMRequest, cancel: CancelToken) -> LLMResponse:
        """Generate a response. Loading the model does not count towards the time limit.

        Args:
            question: The question with its limits.
            cancel: Cancellation signal.

        Returns:
            The answer with exact token counts.

        Raises:
            LLMTimeoutError: When time ran out.
            LLMUnavailableError: When the model cannot be loaded.
            RunCancelledError: When cancellation was requested.
        """
        model, tokenizer = self._load(question.model)
        import torch
        from transformers import StoppingCriteriaList

        deadline = time.monotonic() + question.timeout_seconds
        messages = [
            {"role": "system", "content": question.system},
            {"role": "user", "content": question.prompt},
        ]
        inputs = tokenizer.apply_chat_template(
            messages,
            add_generation_prompt=True,
            enable_thinking=False,
            return_dict=True,
            return_tensors="pt",
        ).to(model.device)
        prompt_tokens = inputs["input_ids"].shape[1]

        def should_stop(input_ids: Any, _scores: Any, **_kwargs: Any) -> Any:
            """Check after every token whether time ran out or cancellation was requested.

            Args:
                input_ids: Tokens generated so far.
                _scores: Not used; required by the library.
                _kwargs: Not used; required by the library.

            Returns:
                One flag per generated text.
            """
            stop = cancel.is_cancelled or time.monotonic() >= deadline
            return torch.full((input_ids.shape[0],), stop, device=input_ids.device)

        options: dict[str, Any] = {"do_sample": False}
        if question.temperature > 0:
            options = {"do_sample": True, "temperature": question.temperature}
        torch.manual_seed(question.seed % 2**31)
        with torch.inference_mode():
            output = model.generate(
                **inputs,
                **options,
                max_new_tokens=question.max_tokens,
                stopping_criteria=StoppingCriteriaList([should_stop]),
                pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
            )
        cancel.raise_if_cancelled()
        if time.monotonic() >= deadline:
            raise LLMTimeoutError
        answer = output[0][prompt_tokens:]
        text = tokenizer.decode(answer, skip_special_tokens=True)
        return LLMResponse(text, prompt_tokens, len(answer))

    def unload(self, model: str) -> None:
        """Drop the model and return its memory.

        Args:
            model: Identifier of the model at the provider.
        """
        if self._loaded is None or self._loaded[0] != model:
            return
        self._loaded = None
        gc.collect()
        import torch

        if torch.backends.mps.is_available():
            torch.mps.empty_cache()
        elif torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _load(self, model_id: str) -> tuple[Any, Any]:
        """Return the model and tokenizer, loading them if needed.

        Args:
            model_id: Name of the model, the same as of its directory.

        Returns:
            The model and the tokenizer.

        Raises:
            LLMUnavailableError: When the libraries or the model are missing or do not work.
        """
        if self._loaded and self._loaded[0] == model_id:
            return self._loaded[1], self._loaded[2]
        status = self.status()
        if not status.available:
            raise LLMUnavailableError(f"Transformers: {status.message}")
        try:
            path = self._store.path_of(model_id)
        except AppError as error:
            raise LLMUnavailableError(error.message) from error
        if self._loaded:
            self.unload(self._loaded[0])

        import torch
        from safetensors import SafetensorError
        from transformers import AutoModelForCausalLM, AutoTokenizer

        device = "cpu"
        if torch.backends.mps.is_available():
            device = "mps"
        elif torch.cuda.is_available():
            device = "cuda"
        safe = {"local_files_only": True, "trust_remote_code": False}
        try:
            tokenizer = AutoTokenizer.from_pretrained(path, **safe)
            model = AutoModelForCausalLM.from_pretrained(
                path, dtype="auto", use_safetensors=True, **safe
            ).to(device)
        except (
            OSError,
            ValueError,
            KeyError,
            RuntimeError,
            ImportError,
            SafetensorError,
        ) as error:
            raise LLMUnavailableError("Transformers could not load this model.") from error
        model.eval()
        self._loaded = (model_id, model, tokenizer)
        return model, tokenizer
