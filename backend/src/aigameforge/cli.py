"""Running and moving experiments from the terminal, without the web page."""

import argparse
import json
import signal
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pydantic import ValidationError

from aigameforge.composition import build_model_services
from aigameforge.config import Settings
from aigameforge.core.errors import AppError
from aigameforge.experiments.config import AnyConfig, LearningConfig, MatchConfig, load_config
from aigameforge.experiments.control import RunControl
from aigameforge.experiments.estimate import estimate
from aigameforge.experiments.execution import execute
from aigameforge.experiments.learning import LearningResult
from aigameforge.experiments.storage import delete_old, old_results
from aigameforge.experiments.store import ExperimentStore
from aigameforge.experiments.transfer import (
    MAX_PACKAGE_BYTES,
    export_csv,
    export_json,
    import_file,
)
from aigameforge.persistence.database import Database


def run_command(settings: Settings, arguments: Sequence[str]) -> int:
    """Run one command and return the exit code of the program.

    Args:
        settings: Application settings.
        arguments: Command and options given in the terminal.

    Returns:
        0 after success, 1 after a problem, which is described on the error output.
    """
    args = _parser().parse_args(arguments)
    database = Database(settings.database_path)
    try:
        database.migrate()
        command: Callable[[Settings, Database, argparse.Namespace], int] = args.command
        return command(settings, database, args)
    except AppError as error:
        print(f"Error: {error.message}", file=sys.stderr)
        return 1
    finally:
        database.close()


def _parser() -> argparse.ArgumentParser:
    """Define the commands and options of the terminal.

    Returns:
        A parser that stores the function to run as `command`.
    """
    parser = argparse.ArgumentParser(
        prog="aigameforge", description="Without a command, starts the application."
    )
    commands = parser.add_subparsers(required=True)

    run = commands.add_parser("run", help="run one experiment now")
    run.set_defaults(command=_run)
    run.add_argument("--config", type=Path, help="JSON file with settings; replaces other options")
    run.add_argument("--kind", choices=("series", "learning"), default="series")
    run.add_argument("--name", default="")
    run.add_argument("--game", default="tic_tac_toe")
    run.add_argument("--agent", default="random")
    run.add_argument("--opponent", default="random", choices=("random", "fixed_rules"))
    run.add_argument("--difficulty", default="easy", choices=("easy", "medium", "hard"))
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--strategy", help="identifier of a stored strategy to use")
    run.add_argument("--provider", default="ollama", help="model provider")
    run.add_argument("--model", help="model, for agents that need one")
    run.add_argument("--detail", choices=("full", "sampled", "summary"))
    run.add_argument("--games", type=int, default=100, help="number of games in a series")
    run.add_argument("--rounds", type=int, default=3, help="learning: number of rounds")
    run.add_argument("--train", type=int, default=10, help="learning: games per round")
    run.add_argument("--validation", type=int, default=50, help="learning: games per check")
    run.add_argument("--test", type=int, default=100, help="learning: games before and after")

    show = commands.add_parser("list", help="show stored experiments")
    show.set_defaults(command=_list)

    export = commands.add_parser("export", help="save an experiment to a file")
    export.set_defaults(command=_export)
    export.add_argument("experiment")
    export.add_argument("file", type=Path, help="name ending with .json (complete) or .csv")

    load = commands.add_parser("import", help="add experiments from .json files")
    load.set_defaults(command=_import)
    load.add_argument("files", type=Path, nargs="+", metavar="file")

    clean = commands.add_parser("clean", help="delete old experiments")
    clean.set_defaults(command=_clean)
    clean.add_argument("--older-than", type=int, required=True, metavar="DAYS")
    clean.add_argument("--kind", choices=("experiments", "matches"), default="experiments")
    clean.add_argument("--yes", action="store_true", help="delete; without it only count")
    return parser


def _config(args: argparse.Namespace) -> AnyConfig:
    """Build the settings of an experiment from a file or from separate options.

    Args:
        args: Options given by the user.

    Returns:
        Checked settings.

    Raises:
        AppError: When the file cannot be read or the settings are wrong.
    """
    if args.config:
        try:
            return load_config(json.loads(args.config.read_text(encoding="utf-8")))
        except (OSError, ValueError) as error:
            raise AppError("invalid_config", "The settings file cannot be read.", 422) from error
    data: dict[str, object] = {
        "kind": args.kind,
        "name": args.name,
        "game_id": args.game,
        "agent_id": args.agent,
        "opponent_id": args.opponent,
        "difficulty": args.difficulty,
        "seed": args.seed,
        "strategy_id": args.strategy,
        "detail": args.detail,
    }
    if args.model:
        data["model"] = {"provider": args.provider, "settings": {"model": args.model}}
    if args.kind == "series":
        data["games"] = args.games
    else:
        data |= {
            "rounds": args.rounds,
            "games_per_round": args.train,
            "validation_games": args.validation,
            "test_games": args.test,
        }
    return load_config(data)


def _run(settings: Settings, database: Database, args: argparse.Namespace) -> int:
    """Run one experiment in the terminal and print its results.

    Args:
        settings: Application settings.
        database: The application database.
        args: Options given by the user.

    Returns:
        Exit code: 0 when the experiment was completed.

    Raises:
        AppError: When the settings are wrong or describe a Playground game.
    """
    config = _config(args)
    if isinstance(config, MatchConfig):
        raise AppError("invalid_config", "Single games can be played only in Playground.", 422)
    store = ExperimentStore(database)
    hub = build_model_services(settings).hub
    expected = estimate(config, store, hub)
    print(f"Up to {expected.games} games. Expected time: {_duration(expected.seconds)}.")
    if expected.cost_usd is not None:
        print(f"Expected cost: ${expected.cost_usd:.4f}")
    for warning in expected.warnings:
        print(f"Note: {warning}")

    control = RunControl()
    previous = signal.signal(signal.SIGINT, lambda *_: control.stop())
    printed = time.monotonic()

    def publish(kind: str, data: Mapping[str, object]) -> None:
        """Print progress, at most every 5 seconds.

        Args:
            kind: Kind of event.
            data: Contents of the event.
        """
        nonlocal printed
        if kind == "progress" and time.monotonic() - printed >= 5:
            printed = time.monotonic()
            print(f"  {data['done']} of {data['total']} games ({data['phase']})", flush=True)

    identifier = store.create(config, queued=False)
    print(f"Experiment {identifier}. Ctrl+C stops it.", flush=True)
    started = time.monotonic()
    try:
        status = execute(identifier, store, hub, control, publish)
    finally:
        signal.signal(signal.SIGINT, previous)
    _report(store, identifier)
    print(f"Finished as {status} after {time.monotonic() - started:.1f} s.")
    return 0 if status == "completed" else 1


def _report(store: ExperimentStore, identifier: str) -> None:
    """Print the results of an experiment, by phase and by round of learning.

    Args:
        store: Where experiments are stored.
        identifier: Identifier of the experiment.
    """
    experiment = store.experiment(identifier)
    if experiment.error:
        print(f"Error: {experiment.error}")
    for phase, item in store.metrics(identifier).items():
        print(
            f"{phase:<11}{item.games:>6} games, outcome {item.outcome:.2f} "
            f"(95% interval {item.low:.2f} to {item.high:.2f}), "
            f"{item.moves:.1f} moves per game, {item.decision_ms:.1f} ms per move, "
            f"{item.invalid_attempts} invalid answers, {item.fallback_share:.0%} fallback moves"
        )
    if not isinstance(experiment.config, LearningConfig) or experiment.result is None:
        return
    result = LearningResult.model_validate(experiment.result)
    for step in result.rounds:
        after = "-" if step.validation_after is None else f"{step.validation_after:.2f}"
        print(
            f"Round {step.round}: validation {step.validation_before:.2f} -> {after}, "
            f"{'accepted' if step.accepted else 'not accepted'}. {step.summary}"
        )
    versions = store.list_strategies(game_id=None, experiment_id=identifier, limit=200, offset=0)
    final = next(
        store.strategy(item.id).strategy
        for item in versions
        if item.version == result.final_version
    )
    if final.kind == "reflective":
        print("Final lessons:", *(f"  - {lesson}" for lesson in final.lessons), sep="\n")
    test = result.comparison
    print(
        f"Test on {test.games} new games: {test.before:.2f} -> {test.after:.2f}, difference "
        f"{test.difference:+.2f} (95% interval {test.low:+.2f} to {test.high:+.2f}); "
        f"random player {result.random_outcome:.2f}"
    )
    print(f"VERDICT: {test.verdict}. {test.explanation}", *result.warnings, sep="\n")


def _list(_settings: Settings, database: Database, _args: argparse.Namespace) -> int:
    """Print the latest experiments.

    Args:
        _settings: Not used by this command.
        database: The application database.
        _args: Not used by this command.

    Returns:
        Exit code, always 0.
    """
    for item in ExperimentStore(database).experiments(matches=False, limit=50):
        config = item.config
        agent = "" if isinstance(config, MatchConfig) else config.agent_id
        print(
            f"{item.id}  {item.created_at.astimezone():%Y-%m-%d %H:%M}  "
            f"{item.status:<12}{config.kind:<9}{config.game_id:<15}{agent:<20}"
            f"{item.games:>7} games  {config.name}"
        )
    return 0


def _export(_settings: Settings, database: Database, args: argparse.Namespace) -> int:
    """Write an experiment to a new JSON or CSV file.

    Args:
        _settings: Not used by this command.
        database: The application database.
        args: Options given by the user.

    Returns:
        Exit code, always 0.

    Raises:
        AppError: When the file name is wrong, the file exists or cannot be written.
    """
    kind = args.file.suffix
    if kind not in (".json", ".csv"):
        raise AppError("invalid_file", "The file name must end with .json or .csv.", 422)
    store = ExperimentStore(database)
    store.experiment(args.experiment)
    pieces = (
        export_json(database, args.experiment)
        if kind == ".json"
        else export_csv(store, args.experiment)
    )
    try:
        with args.file.open("x", encoding="utf-8", newline="") as file:
            try:
                file.writelines(pieces)
            except BaseException:
                args.file.unlink()  # half a file could be taken for a whole one
                raise
    except FileExistsError as error:
        raise AppError("file_exists", "This file already exists.", 409) from error
    except OSError as error:
        raise AppError("invalid_file", "The file cannot be written.", 422) from error
    print(f"Saved to {args.file}")
    if kind == ".json" and args.file.stat().st_size > MAX_PACKAGE_BYTES:
        print("Note: this file is too large to be imported again.")
    return 0


def _import(_settings: Settings, database: Database, args: argparse.Namespace) -> int:
    """Add experiments from JSON files.

    A wrong file does not stop the others.

    Args:
        _settings: Not used by this command.
        database: The application database.
        args: Options given by the user.

    Returns:
        Exit code: 1 when any file was rejected.
    """
    failed = False
    for file in args.files:
        try:
            print(f"{file.name}: added experiment {import_file(database, file)}")
        except AppError as error:
            failed = True
            print(f"Error: {file.name}: {error.message}", file=sys.stderr)
    return int(failed)


def _clean(_settings: Settings, database: Database, args: argparse.Namespace) -> int:
    """Delete old results, or only count them when `--yes` is missing.

    Args:
        _settings: Not used by this command.
        database: The application database.
        args: Options given by the user.

    Returns:
        Exit code, always 0.

    Raises:
        AppError: When the number of days is out of range.
    """
    if not 0 <= args.older_than <= 36_500:
        raise AppError("invalid_age", "The number of days must be from 0 to 36500.", 422)
    if args.yes:
        found, before = delete_old(database, args.kind, args.older_than), "Deleted"
    else:
        found, before = old_results(database, args.kind, args.older_than), "Would delete"
    print(f"{before} {found.experiments} {args.kind} with {found.games} stored games.")
    if not args.yes and found.experiments:
        print("Their strategies would be deleted too. Add --yes to do it.")
    return 0


def _duration(seconds: float | None) -> str:
    """Describe an expected time in words.

    Args:
        seconds: The expected time, or `None` when it cannot be estimated.

    Returns:
        Text with a suitable unit.
    """
    if seconds is None:
        return "unknown, this model has not been measured yet"
    if seconds < 60:
        return f"about {max(1, round(seconds))} s"
    if seconds < 5400:
        return f"about {round(seconds / 60)} min"
    return f"about {seconds / 3600:.1f} h"


def describe_settings_error(error: ValidationError) -> str:
    """Return a readable description of problems in the `.env` file.

    Args:
        error: Error reported while reading the settings.

    Returns:
        One line per problem, after a heading.
    """
    prefix = "AIGAMEFORGE_"
    problems = "\n".join(
        f"  - {prefix if e['loc'] else ''}{'.'.join(map(str, e['loc'])).upper()}: {e['msg']}"
        for e in error.errors()
    )
    return f"Invalid settings (check the .env file):\n{problems}"
