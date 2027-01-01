"""API endpoints for managing models."""

import os
import time
from dataclasses import asdict

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from aigameforge.agents.base import EpisodeContext
from aigameforge.agents.llm_agent import LLMAgent
from aigameforge.api.security import require_session
from aigameforge.composition import ModelServices
from aigameforge.core.errors import AppError
from aigameforge.experiments.config import ModelChoice
from aigameforge.games.base import GameConfig
from aigameforge.games.registry import create_game
from aigameforge.llm.base import LLMProvider, LLMSettings, ModelInfo, ProviderStatus
from aigameforge.persistence.active_model import ActiveModel, load_active_model, save_active_model

router = APIRouter(prefix="/api/models", dependencies=[Depends(require_session)])


class ModelView(BaseModel):
    """A model on the list. Estimated memory is only a rough guide.

    Attributes:
        id: Identifier.
        size_bytes: Size on disk.
        parameters: Number of parameters as text, e.g. `1.7B`.
        quantization: Numeric precision, e.g. `Q4_K_M`.
        context_length: Maximum number of tokens the model can take in.
        loaded: Whether the model is in memory right now.
        input_price: US dollars per million prompt tokens; cloud only.
        output_price: US dollars per million response tokens; cloud only.
        estimated_memory_bytes: Rough estimate of the memory needed to run the model.
        memory_warning: Whether the model may need more than half of the memory.
    """

    id: str
    size_bytes: int | None
    parameters: str
    quantization: str
    context_length: int | None
    loaded: bool
    input_price: float | None
    output_price: float | None
    estimated_memory_bytes: int | None
    memory_warning: bool


class ProviderView(BaseModel):
    """A provider with its status and models.

    Attributes:
        id: Identifier.
        name: Display name.
        is_cloud: Whether prompts leave the local computer.
        available: Whether the provider can be used right now.
        message: State of the provider or advice on what to do.
        models: Available models.
    """

    id: str
    name: str
    is_cloud: bool
    available: bool
    message: str
    models: list[ModelView]


class StoredModelView(BaseModel):
    """A model in the application's directory.

    Attributes:
        id: Identifier.
        kind: File format: `safetensors` or `gguf`.
        size_bytes: Size on disk.
        source: Hugging Face repository, when downloaded by the application.
        revision: Exact version of the repository.
    """

    id: str
    kind: str
    size_bytes: int
    source: str
    revision: str


class ModelsView(BaseModel):
    """Everything the Model Manager shows.

    Attributes:
        providers: All providers with their models.
        stored: Models in the application's directory.
        active: The model chosen by the user, if any.
        total_memory_bytes: Memory of the computer, or `None` when unknown.
    """

    providers: list[ProviderView]
    stored: list[StoredModelView]
    active: ModelChoice | None
    total_memory_bytes: int | None  # unknown inside a container


class ModelTestResult(BaseModel):
    """Answer of a model to a simple game position.

    Attributes:
        valid: Whether the model gave a legal move.
        action: The chosen move, or `None` when the answer was not valid.
        reason: Justification given by the agent, not a record of its reasoning.
        error: Code of the problem, or `None` for a valid answer.
        response_excerpt: Shortened and cleaned response of the model.
        latency_ms: Time of the answer in milliseconds.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
    """

    valid: bool
    action: str | None
    reason: str
    error: str | None
    response_excerpt: str
    latency_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None


class PlanRequest(BaseModel):
    """A repository to check before downloading.

    Attributes:
        repo_id: Hugging Face repository.
        gguf_file: The chosen GGUF file, if the repository has such files.
    """

    model_config = ConfigDict(extra="forbid")

    repo_id: str = Field(max_length=200)
    gguf_file: str | None = Field(default=None, max_length=200)


class DownloadRequest(PlanRequest):
    """Consent to a download: repeats the exact revision and size that were shown.

    Attributes:
        confirmed_revision: Exact version shown to the user.
        confirmed_bytes: Total size shown to the user.
    """

    confirmed_revision: str = Field(max_length=40)
    confirmed_bytes: int = Field(gt=0)


class FileView(BaseModel):
    """A file in a repository.

    Attributes:
        name: Path of the file in the repository.
        size: Size in bytes.
    """

    name: str
    size: int


class PlanView(BaseModel):
    """What would be downloaded.

    Attributes:
        repo_id: Hugging Face repository.
        revision: Exact version of the repository.
        license: Licence declared by the author.
        files: Files to download.
        gguf_files: GGUF files to choose from.
        total_bytes: Total size in bytes.
        free_bytes: Free disk space.
        fits_on_disk: Whether a safety reserve would remain on the disk.
    """

    repo_id: str
    revision: str
    license: str
    files: list[FileView]
    gguf_files: list[FileView]
    total_bytes: int
    free_bytes: int
    fits_on_disk: bool


class DownloadView(BaseModel):
    """Progress of a download.

    Attributes:
        state: `idle`, `running`, `completed`, `failed` or `cancelled`.
        repo_id: Hugging Face repository.
        done_bytes: Bytes downloaded so far.
        total_bytes: Total size in bytes.
        message: Explanation of a failure.
    """

    state: str
    repo_id: str
    done_bytes: int
    total_bytes: int
    message: str


def _services(request: Request) -> ModelServices:
    """Return the model services created at the start of the application.

    Args:
        request: The HTTP request.

    Returns:
        Services for models and downloads.
    """
    services: ModelServices = request.app.state.models
    return services


def total_memory() -> int:
    """Return the amount of RAM in the local computer.

    Returns:
        The amount in bytes.
    """
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def estimated_memory(size_bytes: int | None) -> int | None:
    """Estimate memory use: weights, a margin for computation and the context.

    Args:
        size_bytes: Size of the model on the disk.

    Returns:
        The estimate in bytes, or `None` when the size of the model is unknown.
    """
    return None if size_bytes is None else int(size_bytes * 1.2) + 500_000_000


def _model_view(model: ModelInfo, memory: int | None) -> ModelView:
    """Describe a model together with its expected use of memory.

    Args:
        model: The model described by its provider.
        memory: Memory of the computer in bytes, or `None` when unknown.

    Returns:
        The model with an estimate and a warning.
    """
    needed = estimated_memory(model.size_bytes)
    # Half of the memory is left for the system and the browser.
    warning = bool(needed and memory and needed > memory / 2)
    return ModelView(**asdict(model), estimated_memory_bytes=needed, memory_warning=warning)


def _provider_view(provider: LLMProvider, memory: int | None) -> ProviderView:
    """Describe a provider together with its models.

    A failure to list them marks the provider as unavailable.

    Args:
        provider: Access to the model.
        memory: Memory of the computer in bytes, or `None` when unknown.

    Returns:
        The provider with its state and models.
    """
    status = provider.status()
    models: list[ModelInfo] = []
    if status.available:
        try:
            models = provider.list_models()
        except AppError as error:
            status = ProviderStatus(False, error.message)
    return ProviderView(
        id=provider.id,
        name=provider.name,
        is_cloud=provider.is_cloud,
        available=status.available,
        message=status.message,
        models=[_model_view(model, memory) for model in models],
    )


@router.get("")
def list_models(request: Request) -> ModelsView:
    """Return providers, their models, models on disk and the active model.

    Args:
        request: The HTTP request.

    Returns:
        Providers, stored models, the active model and the memory of the computer.
    """
    services = _services(request)
    memory: int | None = request.app.state.total_memory
    active = load_active_model(request.app.state.database)
    choice = None
    if active:
        values = asdict(active)
        choice = ModelChoice(provider=values.pop("provider"), settings=LLMSettings(**values))
    return ModelsView(
        providers=[_provider_view(provider, memory) for provider in services.hub.providers()],
        stored=[StoredModelView(**asdict(model)) for model in services.store.list_models()],
        active=choice,
        total_memory_bytes=memory,
    )


@router.put("/active", status_code=204)
def choose_model(body: ModelChoice, request: Request) -> None:
    """Remember the model for later games. The model is not started.

    Args:
        body: The model and its parameters.
        request: The HTTP request.

    Raises:
        AppError: When the provider or the model does not exist.
    """
    provider = _services(request).hub.get(body.provider)
    if body.settings.model not in {model.id for model in provider.list_models()}:
        raise AppError("model_not_found", "The provider does not have this model.", 404)
    save_active_model(
        request.app.state.database, ActiveModel(body.provider, **body.settings.model_dump())
    )


@router.post("/test")
def test_model(body: ModelChoice, request: Request) -> ModelTestResult:
    """Ask a model for one move in Tic Tac Toe and check its answer.

    Args:
        body: The model and its parameters.
        request: The HTTP request.

    Returns:
        The move, or the reason why the answer was not valid.
    """
    agent = LLMAgent(
        _services(request).hub.get(body.provider), body.settings, max_retries=0, patient=False
    )
    game = create_game("tic_tac_toe")
    game.reset(0, GameConfig(random_opening=False))
    agent.start_episode(EpisodeContext(game.spec, 0, seed=0))
    started = time.perf_counter()
    decision = agent.decide(game.observe(0), game.legal_actions())
    return ModelTestResult(
        valid=not decision.fallback,
        action=None if decision.fallback else decision.action,
        reason="" if decision.fallback else decision.reason,
        error=decision.errors[0] if decision.errors else None,
        response_excerpt=decision.response_excerpt,
        latency_ms=(time.perf_counter() - started) * 1000,
        prompt_tokens=decision.prompt_tokens,
        completion_tokens=decision.completion_tokens,
    )


@router.post("/downloads/plan")
def plan_download(body: PlanRequest, request: Request) -> PlanView:
    """Show what would be downloaded and how large it is. Downloads no model files.

    Args:
        body: The repository and, if needed, the chosen GGUF file.
        request: The HTTP request.

    Returns:
        Files, sizes, the licence and the exact revision.
    """
    plan = _services(request).downloads.plan(body.repo_id, body.gguf_file)
    return PlanView(
        repo_id=plan.repo_id,
        revision=plan.revision,
        license=plan.license,
        files=[FileView(name=file.name, size=file.size) for file in plan.files],
        gguf_files=[FileView(name=file.name, size=file.size) for file in plan.gguf_files],
        total_bytes=plan.total_bytes,
        free_bytes=plan.free_bytes,
        fits_on_disk=plan.fits_on_disk,
    )


@router.post("/downloads", status_code=202)
def start_download(body: DownloadRequest, request: Request) -> DownloadView:
    """Start a download the user has agreed to.

    Args:
        body: The repository with the version and size the user agreed to.
        request: The HTTP request.

    Returns:
        The state of the download that has just started.
    """
    status = _services(request).downloads.start(
        body.repo_id, body.gguf_file, body.confirmed_revision, body.confirmed_bytes
    )
    return DownloadView(**asdict(status))


@router.get("/downloads")
def download_status(request: Request) -> DownloadView:
    """Return the progress of the current or latest download.

    Args:
        request: The HTTP request.

    Returns:
        State, size and progress in bytes.
    """
    return DownloadView(**asdict(_services(request).downloads.status()))


@router.delete("/downloads", status_code=204)
def cancel_download(request: Request) -> None:
    """Cancel the current download and remove its files.

    Args:
        request: The HTTP request.
    """
    _services(request).downloads.cancel()
