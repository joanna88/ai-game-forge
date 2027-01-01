"""Commands for the terminal."""

import json
import signal
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from aigameforge import cli
from aigameforge.cli import run_command
from aigameforge.config import Settings
from aigameforge.experiments.execution import execute
from aigameforge.experiments.store import ExperimentStore
from aigameforge.persistence.database import Database


@pytest.fixture
def stored(settings: Settings) -> Iterator[ExperimentStore]:
    """Store in the same database the commands use."""
    database = Database(settings.database_path)
    database.migrate()
    yield ExperimentStore(database)
    database.close()


def test_series_export_and_import(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str], stored: ExperimentStore
) -> None:
    assert run_command(settings, ["run", "--games", "30", "--agent", "rule_based"]) == 0
    printed = capsys.readouterr().out
    assert "Up to 30 games" in printed
    assert "Finished as completed" in printed
    (experiment,) = stored.experiments(matches=False, limit=5)
    assert run_command(settings, ["list"]) == 0
    assert experiment.id in capsys.readouterr().out

    for name in ("a.json", "a.csv"):
        assert run_command(settings, ["export", experiment.id, str(tmp_path / name)]) == 0
    # An existing file is never overwritten.
    assert run_command(settings, ["export", experiment.id, str(tmp_path / "a.csv")]) == 1
    assert run_command(settings, ["export", experiment.id, str(tmp_path / "a.exe")]) == 1
    assert run_command(settings, ["export", experiment.id, str(tmp_path / "no" / "a.csv")]) == 1
    assert run_command(settings, ["export", "x", str(tmp_path / "b.json")]) == 1
    assert not (tmp_path / "b.json").exists()

    stored.delete(experiment.id)
    # A bad file does not stop the others.
    files = [str(tmp_path / name) for name in ("a.csv", "a.json")]
    assert run_command(settings, ["import", *files]) == 1
    assert stored.experiment(experiment.id).games == 30


def test_learning_from_a_settings_file(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "config.json"
    file.write_text(
        json.dumps(
            {
                "kind": "learning",
                "game_id": "snake",
                "agent_id": "learning_value",
                "rounds": 1,
                "games_per_round": 100,
                "validation_games": 5,
                "test_games": 25,
            }
        )
    )
    assert run_command(settings, ["run", "--config", str(file)]) == 0
    printed = capsys.readouterr().out
    assert "Round 1" in printed
    assert "VERDICT: improved" in printed


@pytest.mark.parametrize(
    "arguments",
    [
        ["run", "--agent", "llm"],
        ["run", "--game", "chess"],
        ["run", "--games", "0"],
        ["run", "--config", "missing.json"],
        ["import", "missing.json"],
    ],
)
def test_problems_are_explained(
    settings: Settings, arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_command(settings, arguments) == 1
    assert capsys.readouterr().err.startswith("Error: ")


def test_playground_game_is_not_an_experiment(settings: Settings, tmp_path: Path) -> None:
    file = tmp_path / "config.json"
    file.write_text('{"kind": "match", "game_id": "snake", "players": [{"agent_id": "human"}]}')
    assert run_command(settings, ["run", "--config", str(file)]) == 1


def test_interrupting_keeps_games(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, stored: ExperimentStore
) -> None:
    real = execute

    def interrupted(identifier: str, store: Any, hub: Any, control: Any, publish: Any) -> Any:
        def stop(kind: str, data: Any) -> None:
            publish(kind, data)
            if kind == "progress":
                signal.raise_signal(signal.SIGINT)

        return real(identifier, store, hub, control, stop)

    monkeypatch.setattr(cli, "execute", interrupted)
    assert run_command(settings, ["run", "--games", "5000"]) == 1
    (experiment,) = stored.experiments(matches=False, limit=5)
    assert (experiment.status, 0 < experiment.games < 5000) == ("cancelled", True)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(None, "unknown"), (0.1, "about 1 s"), (120, "about 2 min"), (7200, "about 2.0 h")],
)
def test_durations(seconds: float | None, expected: str) -> None:
    assert expected in cli._duration(seconds)
