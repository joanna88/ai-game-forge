"""Files that users get with the project: sample experiments and the Kaggle notebook."""

import ast
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aigameforge.config import PROJECT_ROOT
from aigameforge.experiments.config import MatchConfig, load_config
from aigameforge.experiments.execution import check_config
from aigameforge.experiments.store import ExperimentStore
from aigameforge.experiments.transfer import import_file
from aigameforge.llm.base import LLMSettings
from aigameforge.llm.hub import ModelHub
from aigameforge.persistence.database import Database

EXAMPLES = sorted((PROJECT_ROOT / "examples").glob("*.json"))


def test_samples_can_be_imported_and_replayed(database: Database) -> None:
    store = ExperimentStore(database)
    assert len(EXAMPLES) >= 5
    for file in EXAMPLES:
        identifier = import_file(database, file)  # replays every game
        experiment = store.experiment(identifier)
        assert (experiment.status, experiment.error) == ("completed", ""), file.name
        assert not isinstance(experiment.config, MatchConfig)
        assert experiment.config.name


@pytest.fixture
def notebook() -> list[str]:
    """Return the code cells of the Kaggle notebook."""
    content = json.loads(
        (PROJECT_ROOT / "kaggle" / "ai-game-forge.ipynb").read_text(encoding="utf-8")
    )
    cells = [cell for cell in content["cells"] if cell["cell_type"] == "code"]
    return ["".join(cell["source"]) for cell in cells]


def test_notebook_is_valid_and_asks_before_a_download(
    notebook: list[str], database: Database
) -> None:
    for cell in notebook:
        ast.parse(cell)
    settings: dict[str, Any] = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(notebook[0]).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    assert settings["AGREE_TO_DOWNLOAD"] is False
    LLMSettings(model="any", **settings["MODEL_SETTINGS"])
    config = load_config(settings["EXPERIMENT"] | {"agent_id": "score_table"})
    assert not isinstance(config, MatchConfig)
    check_config(config, ExperimentStore(database), ModelHub([]))


@pytest.mark.parametrize("quick", [True, False])
@pytest.mark.parametrize("kind", ["learning", "series", "comparison"])
def test_notebook_starts_valid_experiments(
    notebook: list[str], kind: str, quick: bool, tmp_path: Path
) -> None:
    source = re.sub(r"QUICK_TRIAL = \w+", f"QUICK_TRIAL = {quick}", notebook[0])
    source = re.sub(r"COMPARE_MODELS = \w+", f"COMPARE_MODELS = {kind == 'comparison'}", source)
    started = []
    values: dict[str, Any] = {
        "json": json,
        "os": SimpleNamespace(environ={}),
        "models": {"small": False, "big": True},
        "WORK": tmp_path,
        "show": lambda *command: started.append(load_config(json.loads(command[-1].read_text()))),
    }
    exec(source, values)  # noqa: S102 - the notebook is a part of the project
    if kind == "series":  # as its comments tell the reader to do
        removed = ("rounds", "games_per_round", "validation_games", "test_games")
        kept = {k: v for k, v in values["EXPERIMENT"].items() if k not in removed}
        values["EXPERIMENT"] = kept | {"kind": "series", "agent_id": "llm", "games": 200}
    (step,) = [cell for cell in notebook if "experiment.json" in cell]
    exec(step, values)  # noqa: S102
    if kind == "comparison":
        assert [getattr(config, "agent_id", "") for config in started] == [
            "random",
            "fixed_rules",
            "llm",
            "llm_rules",
            "llm",
            "llm_rules",
        ]
        assert values["os"].environ["AIGAMEFORGE_TRANSFORMERS_4BIT"] == "True"
        assert {config.total_games for config in started} == {3 if quick else 20}
    else:
        (config,) = started
        assert (config.kind, config.total_games < 25) == (kind, quick)
