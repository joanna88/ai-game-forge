"""Models stored in the application's directory."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from aigameforge.core.errors import AppError

METADATA = "aigameforge-model.json"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,299}")


@dataclass(frozen=True, slots=True)
class StoredModel:
    """A model on disk.

    Attributes:
        id: Name of its directory.
        kind: File format: `safetensors` for Transformers or `gguf` for llama-server.
        size_bytes: Total size of its files.
        source: Hugging Face repository, when downloaded by the application.
        revision: Exact version of that repository.
    """

    id: str
    kind: Literal["safetensors", "gguf"]
    size_bytes: int
    source: str = ""
    revision: str = ""


class ModelStore:
    """Directory in which every model has its own subdirectory.

    Attributes:
        root: Directory with models.
    """

    def __init__(self, root: Path) -> None:
        """Take the directory; it does not have to exist yet.

        Args:
            root: Directory with models.
        """
        self.root = root.resolve()

    def list_models(self) -> list[StoredModel]:
        """Return complete models, sorted by name.

        Returns:
            Models with their format, size and origin.
        """
        if not self.root.is_dir():
            return []
        models = (self._read(path) for path in sorted(self.root.iterdir()))
        return [model for model in models if model]

    def path_of(self, model_id: str) -> Path:
        """Return the directory of a stored model.

        Args:
            model_id: Name of the model, the same as of its directory.

        Returns:
            Full path of the directory.

        Raises:
            AppError: When there is no such model or the name leads elsewhere.
        """
        path = self.new_path(model_id)
        if self._read(path) is None:
            raise AppError("model_not_found", "There is no such model on disk.", 404)
        return path

    def new_path(self, model_id: str) -> Path:
        """Return a safe directory for a model name.

        Args:
            model_id: Name of the model, the same as of its directory.

        Returns:
            Full path; the directory is not created.

        Raises:
            AppError: When the name could lead outside the models directory.
        """
        path = (self.root / model_id).resolve() if _ID.fullmatch(model_id) else self.root
        if path.parent != self.root:
            raise AppError("invalid_model_name", "Invalid model name.", 422)
        return path

    def _read(self, path: Path) -> StoredModel | None:
        """Describe a directory, or return `None` when it holds no usable model.

        Args:
            path: Directory to describe.

        Returns:
            The model with its size and origin.
        """
        if not _ID.fullmatch(path.name) or path.resolve().parent != self.root or not path.is_dir():
            return None
        files = [file for file in path.iterdir() if file.is_file()]
        suffixes = {file.suffix for file in files}
        kind: Literal["safetensors", "gguf"]
        if ".safetensors" in suffixes and (path / "config.json").is_file():
            kind = "safetensors"
        elif ".gguf" in suffixes:
            kind = "gguf"
        else:
            return None
        try:
            metadata = json.loads((path / METADATA).read_text(encoding="utf-8"))
            source, revision = str(metadata["repo_id"]), str(metadata["revision"])
        except (OSError, ValueError, KeyError, TypeError):
            source = revision = ""
        size = sum(file.stat().st_size for file in files)
        return StoredModel(path.name, kind, size, source, revision)
