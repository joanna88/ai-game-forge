"""Safety of model storage and downloads."""

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from aigameforge.core.errors import AppError
from aigameforge.llm import downloads
from aigameforge.llm.downloads import DownloadManager, DownloadPlan, DownloadStatus
from aigameforge.llm.store import METADATA, ModelStore
from tests.fakes import Answer, FakeServer, Handler, RecordedRequest

type Serve = Callable[[Handler], FakeServer]

SHA = "a" * 40
CONFIG = b'{"model_type": "tiny"}'
WEIGHTS = b"weights" * 100
GGUF = b"GGUF" * 10


def git_sha(data: bytes) -> str:
    """Return the checksum Git gives to a file."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324


def lfs(name: str, data: bytes) -> dict[str, Any]:
    """Describe a large file."""
    checksum = {"sha256": hashlib.sha256(data).hexdigest()}
    return {"rfilename": name, "size": len(data), "blobId": "x", "lfs": checksum}


def small(name: str, data: bytes) -> dict[str, Any]:
    """Describe a small file."""
    return {"rfilename": name, "size": len(data), "blobId": git_sha(data)}


class Repo:
    """A fake Hugging Face repository."""

    def __init__(self, *files: tuple[dict[str, Any], bytes]) -> None:
        """Store file descriptions and contents."""
        self.info: dict[str, Any] = {
            "sha": SHA,
            "cardData": {"license": "mit"},
            "siblings": [description for description, _ in files],
        }
        self.contents = {description["rfilename"]: data for description, data in files}
        self.delay = 0.0

    def __call__(self, received: RecordedRequest) -> Answer:
        """Serve the description or a file."""
        if received.path.startswith("/api/models/lab/tiny"):
            return Answer(self.info)
        name = received.path.removeprefix(f"/lab/tiny/resolve/{SHA}/")
        return Answer(self.contents[name], delay=self.delay)


def safe_repo() -> Repo:
    """Return a repository with safe and unsafe files."""
    return Repo(
        (small("config.json", CONFIG), CONFIG),
        (lfs("model.safetensors", WEIGHTS), WEIGHTS),
        (lfs("copy.safetensors", WEIGHTS), WEIGHTS),
        (lfs("pytorch_model.bin", b"pickle"), b"pickle"),
        (small("modeling_evil.py", b"import os"), b"import os"),
        (small("../../escape.json", b"{}"), b"{}"),
        (small("nested/config.json", b"{}"), b"{}"),
        (small(".hidden.json", b"{}"), b"{}"),
    )


@pytest.fixture
def store(tmp_path: Path) -> ModelStore:
    """An empty model store."""
    return ModelStore(tmp_path / "models")


def finish(manager: DownloadManager) -> DownloadStatus:
    """Wait for the end of a download."""
    deadline = time.monotonic() + 5
    while manager.status().state == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    return manager.status()


def start(manager: DownloadManager, plan: DownloadPlan, gguf: str | None = None) -> None:
    """Start a download with consent to the given plan."""
    manager.start(plan.repo_id, gguf, plan.revision, plan.total_bytes)


def test_only_safe_files_are_planned_and_saved(store: ModelStore, serve: Serve) -> None:
    server = serve(safe_repo())
    manager = DownloadManager(store, "hf_secret", server.url)
    plan = manager.plan("lab/tiny")
    assert [file.name for file in plan.files] == ["config.json", "model.safetensors"]
    assert (plan.license, plan.total_bytes) == ("mit", len(CONFIG) + len(WEIGHTS))
    assert store.list_models() == []
    assert len(server.requests) == 1  # planning downloads nothing

    start(manager, plan)
    status = finish(manager)
    assert (status.state, status.done_bytes) == ("completed", plan.total_bytes)
    (model,) = store.list_models()
    assert (model.id, model.kind, model.source, model.revision) == (
        "lab--tiny",
        "safetensors",
        "lab/tiny",
        SHA,
    )
    assert {p.name for p in store.path_of("lab--tiny").iterdir()} == {
        "config.json",
        "model.safetensors",
        METADATA,
    }
    assert all(r.headers["authorization"] == "Bearer hf_secret" for r in server.requests)
    with pytest.raises(AppError, match="already on disk"):
        start(manager, plan)


def test_gguf_file_must_be_chosen(store: ModelStore, serve: Serve) -> None:
    repo = Repo((lfs("q4.gguf", GGUF), GGUF), (lfs("q8.gguf", GGUF * 2), GGUF * 2))
    manager = DownloadManager(store, url=serve(repo).url)
    plan = manager.plan("lab/tiny")
    assert ([f.name for f in plan.gguf_files], plan.files) == (["q4.gguf", "q8.gguf"], ())
    with pytest.raises(AppError, match="Choose one"):
        start(manager, plan)
    with pytest.raises(AppError, match="no such GGUF"):
        manager.plan("lab/tiny", "../q4.gguf")
    start(manager, manager.plan("lab/tiny", "q4.gguf"), "q4.gguf")
    assert finish(manager).state == "completed"
    assert [(m.id, m.kind) for m in store.list_models()] == [("lab--tiny--q4.gguf", "gguf")]


@pytest.mark.parametrize("contents", [b"evil!!!" * 100, WEIGHTS[:-1], WEIGHTS + b"x", b""], ids=len)
def test_replaced_file_is_rejected(store: ModelStore, serve: Serve, contents: bytes) -> None:
    repo = safe_repo()
    repo.contents["model.safetensors"] = contents
    manager = DownloadManager(store, url=serve(repo).url)
    start(manager, manager.plan("lab/tiny"))
    status = finish(manager)
    assert (status.state, "damaged or was replaced" in status.message) == ("failed", True)
    assert list(store.root.iterdir()) == []


def test_consent_is_bound_to_version_and_size(store: ModelStore, serve: Serve) -> None:
    manager = DownloadManager(store, url=serve(safe_repo()).url)
    plan = manager.plan("lab/tiny")
    for revision, size in (("b" * 40, plan.total_bytes), (SHA, plan.total_bytes - 1)):
        with pytest.raises(AppError, match="has changed"):
            manager.start("lab/tiny", None, revision, size)
    assert manager.status().state == "idle"


def test_full_disk(store: ModelStore, serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(downloads, "DISK_RESERVE", 10**18)
    manager = DownloadManager(store, url=serve(safe_repo()).url)
    with pytest.raises(AppError, match="not enough free disk"):
        start(manager, manager.plan("lab/tiny"))


def test_cancelling_removes_files_and_one_download_runs(store: ModelStore, serve: Serve) -> None:
    repo = safe_repo()
    repo.delay = 0.3
    manager = DownloadManager(store, url=serve(repo).url)
    plan = manager.plan("lab/tiny")
    start(manager, plan)
    with pytest.raises(AppError, match="Another download"):
        start(manager, plan)
    manager.cancel()
    assert manager.status().state == "cancelled"
    assert list(store.root.iterdir()) == []


def test_token_is_not_sent_to_another_server(store: ModelStore, serve: Serve) -> None:
    repo = safe_repo()
    other = serve(lambda r: Answer(repo.contents[r.path[1:]]))

    def redirect(received: RecordedRequest) -> Answer:
        if received.path.startswith("/api/"):
            return repo(received)
        name = received.path.rsplit("/", 1)[1]
        return Answer(status=302, headers={"Location": f"{other.url}/{name}"})

    manager = DownloadManager(store, "hf_secret", serve(redirect).url)
    start(manager, manager.plan("lab/tiny"))
    assert finish(manager).state == "completed"
    assert other.requests
    assert all("authorization" not in r.headers for r in other.requests)


@pytest.mark.parametrize(
    "repo_id",
    ["", "tiny", "../x/y", "a/../b", "a/b/c", "http://evil/x", "a/b?x=1", "a/..", "a/b\n"],
)
def test_invalid_repository_names(store: ModelStore, repo_id: str) -> None:
    with pytest.raises(AppError, match="owner/name"):
        DownloadManager(store, url="http://127.0.0.1:9").plan(repo_id)


def test_hub_errors(store: ModelStore, serve: Serve) -> None:
    with pytest.raises(AppError, match="does not respond"):
        DownloadManager(store, url="http://127.0.0.1:9").plan("lab/tiny")
    for answer, message in (
        (Answer({}, 404), "does not exist"),
        (Answer({}, 500), "unexpected"),
        (Answer({"sha": "../../x"}), "unexpected"),
        (Answer(b"<html>"), "does not respond"),
        (Answer({"sha": SHA, "siblings": [{"rfilename": 1}]}), "no safetensors"),
    ):
        url = serve(lambda _, answer=answer: answer).url  # type: ignore[misc]
        with pytest.raises(AppError, match=message):
            DownloadManager(store, url=url).plan("lab/tiny")


@pytest.mark.parametrize("name", ["..", ".", "", "../secret", "/etc", "a/b", ".partial-x", "a\0"])
def test_store_never_leaves_its_directory(store: ModelStore, name: str) -> None:
    store.root.mkdir()
    with pytest.raises(AppError, match="Invalid model name"):
        store.path_of(name)


def test_links_and_incomplete_models_are_ignored(store: ModelStore, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    for folder in (outside, store.root / "own", store.root / "incomplete"):
        folder.mkdir(parents=True)
        (folder / "model.safetensors").write_bytes(b"x")
    for folder in (outside, store.root / "own"):
        (folder / "config.json").write_text("{}")
    (store.root / "link").symlink_to(outside)
    (store.root / "own" / METADATA).write_text(json.dumps([1]))
    assert [(m.id, m.source) for m in store.list_models()] == [("own", "")]
    with pytest.raises(AppError):
        store.path_of("link")
    with pytest.raises(AppError, match="no such model"):
        store.path_of("missing")
