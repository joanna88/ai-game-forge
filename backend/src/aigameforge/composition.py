"""Building the parts of the application from its settings.

Other modules receive what they need from here, so they do not create it themselves and can be
tested with substitutes.
"""

from dataclasses import dataclass

from aigameforge.config import Settings
from aigameforge.experiments.manager import ExperimentManager
from aigameforge.experiments.matches import MatchManager
from aigameforge.experiments.store import ExperimentStore
from aigameforge.live.bus import EventBus
from aigameforge.llm.base import LLMProvider
from aigameforge.llm.downloads import DownloadManager
from aigameforge.llm.hub import ModelHub
from aigameforge.llm.ollama import OllamaProvider
from aigameforge.llm.openai_compatible import (
    CloudBudget,
    HuggingFaceCloudProvider,
    LlamaServerProvider,
)
from aigameforge.llm.store import ModelStore
from aigameforge.llm.transformers_provider import TransformersProvider
from aigameforge.persistence.database import Database


@dataclass(frozen=True, slots=True)
class ModelServices:
    """Everything related to models.

    Attributes:
        hub: Access to models.
        store: Models on the disk.
        downloads: Downloading from Hugging Face.
    """

    hub: ModelHub
    store: ModelStore
    downloads: DownloadManager


@dataclass(frozen=True, slots=True)
class Services:
    """Everything needed to run games in the background.

    Attributes:
        hub: Access to models.
        store: Stored experiments.
        bus: Events for viewers.
        manager: The queue of experiments.
        matches: Games in the Playground.
    """

    hub: ModelHub
    store: ExperimentStore
    bus: EventBus
    manager: ExperimentManager
    matches: MatchManager


def build_services(database: Database, hub: ModelHub) -> Services:
    """Connect the parts that run games. Nothing starts yet.

    Args:
        database: The application database.
        hub: Access to models.

    Returns:
        The connected parts.
    """
    store, bus = ExperimentStore(database), EventBus()
    return Services(
        hub, store, bus, ExperimentManager(store, hub, bus), MatchManager(store, hub, bus)
    )


def build_model_services(settings: Settings) -> ModelServices:
    """Create providers and model storage. Does not contact any server.

    Args:
        settings: Application settings.

    Returns:
        Model providers, stored models and downloads.
    """
    store = ModelStore(settings.models_path)
    token = settings.hf_token_value
    llama_url = settings.llama_server_url
    providers: list[LLMProvider] = [
        OllamaProvider(settings.server_url(settings.ollama_url)),
        LlamaServerProvider(settings.server_url(llama_url) if llama_url else None),
        HuggingFaceCloudProvider(
            token, CloudBudget(settings.hf_cloud_budget_usd), enabled=settings.hf_cloud_enabled
        ),
    ]
    if not settings.in_container:  # the image does not contain PyTorch
        providers.insert(1, TransformersProvider(store, four_bit=settings.transformers_4bit))
    return ModelServices(ModelHub(providers), store, DownloadManager(store, token))
