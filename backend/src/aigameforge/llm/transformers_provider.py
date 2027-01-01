"""Models running inside the application through Hugging Face Transformers.

Transformers and PyTorch are an optional installation, so they are imported only
when a model is actually used.
"""

import gc
import logging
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

_logger = logging.getLogger(__name__)


class TransformersProvider(LLMProvider):
    """Run safetensors models from the models directory, one at a time.

    Only the safetensors format is accepted, because its files cannot contain code.
    """

    id = "transformers"
    name = "Transformers"

    def __init__(self, store: ModelStore, *, four_bit: bool = False) -> None:
        """Take the directory with models.

        Args:
            store: Directory with models.
            four_bit: Whether to compress models to 4 bits while loading them.
        """
        self._store = store
        self._four_bit = four_bit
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

        if self._four_bit and not torch.cuda.is_available():
            raise LLMUnavailableError("Loading a model in 4 bits needs an NVIDIA GPU.")
        safe = {"local_files_only": True, "trust_remote_code": False}
        placement = self._placement()
        try:
            tokenizer = AutoTokenizer.from_pretrained(path, **safe)
            model = AutoModelForCausalLM.from_pretrained(
                path, dtype="auto", use_safetensors=True, **placement, **safe
            )
        except (
            OSError,
            ValueError,
            KeyError,
            RuntimeError,
            ImportError,
            SafetensorError,
        ) as error:
            _logger.warning("Could not load %s: %s", model_id, error)
            raise LLMUnavailableError("Transformers could not load this model.") from error
        if {"cpu", "disk"} & {str(part) for part in getattr(model, "hf_device_map", {}).values()}:
            raise LLMUnavailableError("The model does not fit in the memory of the GPU.")
        if torch.backends.mps.is_available():
            model = model.to("mps")
        elif torch.cuda.is_available() and not placement:
            model = model.to("cuda")
        model.eval()
        self._loaded = (model_id, model, tokenizer)
        return model, tokenizer

    def _placement(self) -> dict[str, Any]:
        """Choose where the parts of a model go and whether they are compressed.

        A model that is too big for one GPU is divided between all of them. This needs the
        `accelerate` library, and 4 bits also need `bitsandbytes`.

        Returns:
            Arguments for loading the model; empty when it goes to one device as it is.
        """
        import torch

        if self._four_bit:
            from transformers import BitsAndBytesConfig

            compression = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.bfloat16,
            )
            return {"device_map": "auto", "quantization_config": compression}
        if torch.cuda.device_count() > 1 and find_spec("accelerate"):
            return {"device_map": "sequential"}  # the next GPU is used when the first is full
        return {}
