"""Downloading models from Hugging Face after the user's explicit consent."""

import hashlib
import json
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Lock, Thread
from typing import Any, Literal

import httpx2

from aigameforge.core.cancel import CancelToken, RunCancelledError
from aigameforge.core.errors import AppError
from aigameforge.llm.http import MAX_BODY, ssl_context
from aigameforge.llm.store import METADATA, ModelStore

DISK_RESERVE = 2_000_000_000
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
# Weights only in formats that cannot carry code. No .bin, .pt, .pkl or .py.
_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.(safetensors|json|txt|jinja|model)")
_GGUF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.gguf")
_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RemoteFile:
    """A file in a Hugging Face repository with the checksum to verify.

    Attributes:
        name: Path of the file in the repository.
        size: Size in bytes.
        checksum: Expected checksum of the file.
        algorithm: How the checksum is computed.
    """

    name: str
    size: int
    checksum: str
    algorithm: Literal["sha256", "git"]


@dataclass(frozen=True, slots=True)
class DownloadPlan:
    """Exactly what would be downloaded; the user agrees to this.

    Attributes:
        repo_id: Hugging Face repository.
        revision: Exact version, so that nothing changes after consent.
        license: Licence declared by the author.
        files: Files to download. Empty when a GGUF file must be chosen first.
        gguf_files: GGUF files to choose from.
        total_bytes: Total size of `files`.
        free_bytes: Free disk space.
    """

    repo_id: str
    revision: str
    license: str
    files: tuple[RemoteFile, ...]
    gguf_files: tuple[RemoteFile, ...]
    total_bytes: int
    free_bytes: int

    @property
    def fits_on_disk(self) -> bool:
        """Whether a safety reserve would remain on the disk."""
        return self.free_bytes >= self.total_bytes + DISK_RESERVE


@dataclass(frozen=True, slots=True)
class DownloadStatus:
    """Progress of the current or latest download.

    Attributes:
        state: Stage of the download.
        repo_id: Hugging Face repository.
        done_bytes: Bytes downloaded so far.
        total_bytes: Total size in bytes.
        message: Explanation of a failure.
    """

    state: Literal["idle", "running", "completed", "failed", "cancelled"] = "idle"
    repo_id: str = ""
    done_bytes: int = 0
    total_bytes: int = 0
    message: str = ""


class DownloadManager:
    """Download one model at a time in a background thread.

    It works in two steps: `plan` shows what would be downloaded and `start` downloads exactly
    that, after consent.
    """

    def __init__(
        self, store: ModelStore, token: str | None = None, url: str = "https://huggingface.co"
    ) -> None:
        """Take the target directory and optional access token.

        Args:
            store: Directory for downloaded models.
            token: Hugging Face token, needed only for some models.
            url: Address of Hugging Face.
        """
        self._store = store
        self._url = url
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._lock = Lock()
        self._cancel = CancelToken()
        self._thread: Thread | None = None
        self._status = DownloadStatus()

    def plan(self, repo_id: str, gguf_file: str | None = None) -> DownloadPlan:
        """Check what a repository contains, without downloading the model.

        Args:
            repo_id: Repository such as `Qwen/Qwen3-0.6B`.
            gguf_file: The GGUF file to download from a GGUF repository.

        Returns:
            Files, sizes and the exact revision to agree to.

        Raises:
            AppError: When the repository is unavailable or has no safe files.
        """
        if not _REPO.fullmatch(repo_id):
            raise AppError("invalid_repo", "Enter a repository as owner/name.", 422)
        info = self._repository(repo_id)
        gguf, regular = [], []
        for item in info.get("siblings") or []:
            file = _remote_file(item)
            if file and _GGUF.fullmatch(file.name):
                gguf.append(file)
            elif file and _FILE.fullmatch(file.name):
                regular.append(file)
        if gguf_file is not None:
            files = [file for file in gguf if file.name == gguf_file]
            if not files:
                raise AppError("file_not_found", "The repository has no such GGUF file.", 404)
        elif gguf:
            files = []
        else:
            files = _without_duplicate_weights(regular)
            names = {file.name for file in files}
            if "config.json" not in names or not any(n.endswith(".safetensors") for n in names):
                raise AppError(
                    "no_safe_files", "The repository has no safetensors or GGUF weights.", 422
                )
        self._store.root.mkdir(parents=True, exist_ok=True)
        card = info.get("cardData")
        return DownloadPlan(
            repo_id=repo_id,
            revision=str(info["sha"]),
            license=str((card if isinstance(card, dict) else {}).get("license", "unknown")),
            files=tuple(files),
            gguf_files=tuple(gguf),
            total_bytes=sum(file.size for file in files),
            free_bytes=shutil.disk_usage(self._store.root).free,
        )

    def start(
        self, repo_id: str, gguf_file: str | None, confirmed_revision: str, confirmed_bytes: int
    ) -> DownloadStatus:
        """Start a download the user agreed to.

        Args:
            repo_id: Repository.
            gguf_file: GGUF file, if any.
            confirmed_revision: Revision shown to the user.
            confirmed_bytes: Total size shown to the user.

        Returns:
            The state of the new download, which goes on in the background.

        Raises:
            AppError: When the plan has changed since consent, the model does not
                fit, is already on disk, or another download is running.
        """
        plan = self.plan(repo_id, gguf_file)
        if not plan.files:
            raise AppError("choose_gguf", "Choose one of the GGUF files.", 422)
        if (plan.revision, plan.total_bytes) != (confirmed_revision, confirmed_bytes):
            raise AppError("plan_changed", "The model has changed. Check its size again.", 409)
        if not plan.fits_on_disk:
            raise AppError("disk_full", "There is not enough free disk space.", 507)
        name = repo_id.replace("/", "--")
        target = self._store.new_path(f"{name}--{gguf_file}" if gguf_file else name)
        if target.exists():
            raise AppError("already_downloaded", "This model is already on disk.", 409)
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise AppError("download_running", "Another download is in progress.", 409)
            self._cancel = CancelToken()
            self._status = DownloadStatus("running", repo_id, 0, plan.total_bytes)
            self._thread = Thread(target=self._run, args=(plan, target), daemon=True)
            self._thread.start()
            return self._status

    def status(self) -> DownloadStatus:
        """Return the progress of the current or latest download.

        Returns:
            State, size and progress in bytes.
        """
        return self._status

    def cancel(self) -> None:
        """Stop the current download, if any, and wait until its files are removed."""
        self._cancel.cancel()
        if self._thread:
            self._thread.join(timeout=30)

    def _run(self, plan: DownloadPlan, target: Path) -> None:
        """Download to a temporary directory and rename it once complete.

        An interrupted download therefore never looks like a complete model.

        Args:
            plan: The confirmed list of files.
            target: Directory of the finished model.
        """
        state: Literal["completed", "failed", "cancelled"] = "failed"
        message = "The download failed. See the logs for details."
        try:
            with tempfile.TemporaryDirectory(prefix=".partial-", dir=self._store.root) as temporary:
                folder = Path(temporary) / "model"
                folder.mkdir()
                with httpx2.Client(
                    follow_redirects=True, timeout=30, trust_env=False, verify=ssl_context()
                ) as client:
                    for file in plan.files:
                        self._fetch(client, plan, file, folder / file.name)
                metadata = {"repo_id": plan.repo_id, "revision": plan.revision}
                (folder / METADATA).write_text(json.dumps(metadata), encoding="utf-8")
                folder.rename(target)
            state, message = "completed", f"Saved as {target.name}."
        except RunCancelledError:
            state, message = "cancelled", "The download was cancelled."
        except AppError as error:
            message = error.message
        except (httpx2.HTTPError, OSError):
            _logger.exception("Download of %s failed", plan.repo_id)
        self._status = DownloadStatus(
            state, plan.repo_id, self._status.done_bytes, plan.total_bytes, message
        )

    def _fetch(
        self, client: httpx2.Client, plan: DownloadPlan, file: RemoteFile, path: Path
    ) -> None:
        """Download one file and verify its size and checksum.

        Args:
            client: Open HTTP connection.
            plan: The confirmed list of files.
            file: The file to download.
            path: Where to save the file.

        Raises:
            AppError: When the server refuses, or the size or the checksum differs.
        """
        digest = (
            hashlib.sha256()
            if file.algorithm == "sha256"
            else hashlib.sha1(f"blob {file.size}\0".encode(), usedforsecurity=False)
        )
        address = f"{self._url}/{plan.repo_id}/resolve/{plan.revision}/{file.name}"
        received = 0
        with (
            client.stream("GET", address, headers=self._headers) as response,
            path.open("wb") as output,
        ):
            if self._url.startswith("https:") and response.url.scheme != "https":
                raise AppError("insecure_download", "The server redirected to an insecure address.")
            if response.status_code != 200:
                raise AppError(
                    "download_failed", f"Hugging Face refused a file (HTTP {response.status_code})."
                )
            for chunk in response.iter_bytes(1 << 18):
                self._cancel.raise_if_cancelled()
                received += len(chunk)
                if received > file.size:
                    break
                digest.update(chunk)
                output.write(chunk)
                self._status = DownloadStatus(
                    "running",
                    plan.repo_id,
                    self._status.done_bytes + len(chunk),
                    plan.total_bytes,
                    file.name,
                )
        if received != file.size or digest.hexdigest() != file.checksum:
            raise AppError("corrupted_file", f"The file {file.name} is damaged or was replaced.")

    def _repository(self, repo_id: str) -> dict[str, Any]:
        """Fetch the description of a repository.

        Args:
            repo_id: Hugging Face repository.

        Returns:
            The description given by Hugging Face.

        Raises:
            AppError: When the repository cannot be read.
        """
        address = f"{self._url}/api/models/{repo_id}"
        try:
            response = httpx2.get(
                address,
                params={"blobs": "true"},
                headers=self._headers,
                timeout=15,
                trust_env=False,
                verify=ssl_context(),
                follow_redirects=False,
            )
            info = response.json() if len(response.content) <= MAX_BODY else None
        except (httpx2.HTTPError, ValueError) as error:
            raise AppError("hub_unavailable", "Hugging Face does not respond.", 503) from error
        if response.status_code in {401, 403, 404}:
            raise AppError(
                "repo_not_found",
                "The repository does not exist or requires a token with access.",
                404,
            )
        if response.status_code != 200 or not isinstance(info, dict) or not _is_sha(info):
            raise AppError("hub_unavailable", "Hugging Face returned an unexpected response.", 503)
        return info


def _is_sha(info: dict[str, Any]) -> bool:
    """Check that a repository description names an exact version.

    Args:
        info: Description of the repository.

    Returns:
        `True` when it contains a full commit identifier.
    """
    return bool(re.fullmatch(r"[0-9a-f]{40}", str(info.get("sha"))))


def _remote_file(item: dict[str, Any]) -> RemoteFile | None:
    """Read a file description, skipping files that cannot be verified.

    Args:
        item: Description of the file from Hugging Face.

    Returns:
        The file with its size and checksum, or `None` when it is skipped.
    """
    name, size = item.get("rfilename"), item.get("size")
    lfs = item.get("lfs")
    checksum = lfs.get("sha256") if isinstance(lfs, dict) else item.get("blobId")
    if not isinstance(name, str) or not isinstance(size, int) or not isinstance(checksum, str):
        return None
    return RemoteFile(name, size, checksum, "sha256" if lfs else "git")


def _without_duplicate_weights(files: list[RemoteFile]) -> list[RemoteFile]:
    """Keep the standard `model*.safetensors` when a repository also has other copies.

    Args:
        files: Files of the repository.

    Returns:
        The files without other copies of the weights.
    """
    standard = any(f.name.startswith("model") and f.name.endswith(".safetensors") for f in files)
    return [
        f
        for f in files
        if not (standard and f.name.endswith(".safetensors") and not f.name.startswith("model"))
    ]
