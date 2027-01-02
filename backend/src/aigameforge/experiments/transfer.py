"""Moving experiments between computers and exporting results.

An imported file is untrusted: its shape is checked, every game is replayed and must
give the recorded result, and nothing in it is ever executed.
"""

import csv
import io
from collections.abc import Iterable, Iterator
from dataclasses import asdict, fields
from datetime import UTC, datetime
from itertools import batched
from math import isclose
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aigameforge.agents.registry import list_agents
from aigameforge.core.errors import AppError
from aigameforge.experiments.config import (
    HUMAN,
    AnyConfig,
    LearningConfig,
    MatchConfig,
    load_config,
)
from aigameforge.experiments.learning import LearningResult
from aigameforge.experiments.records import EpisodeInfo
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.base import GameRecord
from aigameforge.games.registry import create_game
from aigameforge.learning.strategies import load_strategy
from aigameforge.llm.parsing import clean
from aigameforge.persistence.database import Database
from aigameforge.persistence.models import DecisionRow, EpisodeRow, ExperimentRow, StrategyRow

# Reading a package takes about eight times its size in memory.
MAX_PACKAGE_BYTES = 250_000_000
_GROUP = 200


class DamagedPackageError(AppError):
    """A file whose parts contradict each other or the rules of the games."""

    def __init__(self) -> None:
        """Create the error with a fixed message."""
        super().__init__("invalid_package", "The file contradicts itself or the game rules.", 422)


# Text that is shown to people. Control characters could change what a terminal shows.
type Text = Annotated[str, Field(max_length=500), AfterValidator(lambda text: clean(text, 500))]
# Far above any real result, and low enough for the database to add up all games.
type Count = Annotated[int, Field(ge=0, le=10**12)]
type Milliseconds = Annotated[float, Field(ge=0, le=10**12)]


def _usual_date(moment: datetime) -> datetime:
    """Refuse dates near the limits of the calendar, which cannot change time zones.

    Args:
        moment: Date and time with a time zone.

    Returns:
        The unchanged date.

    Raises:
        ValueError: When the year is not usual.
    """
    if not 1970 <= moment.year < 9000:
        raise ValueError("the date is out of range")
    return moment


type Moment = Annotated[datetime, AfterValidator(_usual_date)]


class _Part(BaseModel):
    """Base of parts of a package.

    Unknown fields are refused.
    """

    model_config = ConfigDict(extra="forbid", from_attributes=True)


class DecisionPart(_Part):
    """Details of one decision.

    Attributes:
        move: Number of the move in the game.
        reason: Justification given by the agent, not a record of its reasoning.
        errors: Codes of consecutive failed attempts to get a move.
        fallback: Whether the move was drawn at random because no valid one was given.
        response_excerpt: Shortened and cleaned response of the model.
        latency_ms: Time of the decision in milliseconds.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
    """

    move: Count
    reason: Text
    errors: list[Text] = Field(max_length=20)
    fallback: bool
    response_excerpt: Text
    latency_ms: Milliseconds
    prompt_tokens: Count | None
    completion_tokens: Count | None


class EpisodePart(_Part):
    """One game.

    Attributes:
        strategy_id: The strategy used by the agent, if it is stored.
        sequence: Number of the game within the experiment, from 1.
        phase: Part of the experiment: `play`, `baseline`, `train`, `validation` or `test`.
        number: Number of the game within its phase, from 0.
        player: Seat of the tested agent.
        record: Everything needed to replay the game.
        outcome: Outcome of the tested agent from 0 to 1.
        score: Natural game points of the tested agent.
        ending: Why the game ended.
        moves: Number of moves of the tested agent.
        reward: Sum of the rewards of the tested agent.
        invalid_attempts: Number of rejected answers.
        fallback_moves: Number of moves drawn at random after failed answers.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
        decision_ms: Total time of the decisions in the game, in milliseconds.
        duration_ms: Time of the game in milliseconds, without waiting for a viewer.
        decisions: Stored details of decisions.
    """

    strategy_id: UUID | None
    sequence: Count
    phase: Literal["play", "baseline", "train", "validation", "test"]
    number: Count
    player: Count
    record: GameRecord
    outcome: float = Field(ge=0, le=1)
    score: float = Field(allow_inf_nan=False)
    ending: str = Field(max_length=50)
    moves: Count
    reward: float = Field(allow_inf_nan=False)
    invalid_attempts: Count
    fallback_moves: Count
    prompt_tokens: Count | None
    completion_tokens: Count | None
    decision_ms: Milliseconds
    duration_ms: Milliseconds
    decisions: list[DecisionPart]


class StrategyPart(_Part):
    """One strategy version.

    Attributes:
        id: Identifier.
        parent_id: The version it was made from, if there is one.
        version: Consecutive number within the experiment, from 0.
        kind: Kind of strategy: `value` or `reflective`.
        status: `initial`, `accepted` or `rejected`.
        summary: What changed in this version, for people.
        validation_outcome: Average outcome in the check, or `None` before it.
        prompt_tokens: Tokens used to prepare this version.
        completion_tokens: Tokens the model wrote for this version.
        payload: Contents of the strategy.
    """

    id: UUID
    parent_id: UUID | None
    version: Count
    kind: str = Field(max_length=50)
    status: Literal["initial", "accepted", "rejected"]
    summary: Text
    validation_outcome: float | None = Field(ge=0, le=1)
    prompt_tokens: Count
    completion_tokens: Count
    payload: dict[str, Any]


class ExperimentPart(_Part):
    """The experiment itself.

    Attributes:
        id: Identifier.
        created_at: When the experiment was created.
        finished_at: When the experiment ended.
        status: State of the experiment, e.g. `running` or `completed`.
        error: Explanation of a failure; empty when there was none.
        config: Settings of the experiment.
        result: Result of learning, or `None` for other experiments.
    """

    id: UUID
    created_at: Moment
    finished_at: Moment
    status: Literal["completed", "failed", "cancelled", "interrupted"]
    error: Text
    config: dict[str, Any]
    result: dict[str, Any] | None


class Package(_Part):
    """A complete experiment in one file.

    Attributes:
        format: Constant that identifies this kind of file.
        version: Version of the file format.
        experiment: The experiment itself.
        strategies: Strategy versions made in the experiment.
        episodes: Games with their decisions.
    """

    format: Literal["ai-game-forge-experiment"] = "ai-game-forge-experiment"
    version: Literal[1] = 1
    experiment: ExperimentPart
    strategies: list[StrategyPart]
    episodes: list[EpisodePart]


def export_json(database: Database, experiment_id: str) -> Iterator[str]:
    """Return a finished experiment as a JSON `Package`, piece by piece to save memory.

    Args:
        database: The application database.
        experiment_id: Identifier of the experiment.

    Returns:
        Pieces of the file in order.

    Raises:
        AppError: When it does not exist or has not finished.
    """
    with Session(database.engine) as session:
        row = session.get(ExperimentRow, experiment_id)
        if row is None:
            raise AppError("unknown_experiment", "There is no such experiment.", 404)
        if row.finished_at is None:
            raise AppError("experiment_active", "Wait until the experiment ends.", 409)
        head = Package(
            experiment=ExperimentPart.model_validate(row), strategies=[], episodes=[]
        ).model_dump_json(exclude={"strategies", "episodes"})
    return _package(ExperimentStore(database), experiment_id, head)


def _package(store: ExperimentStore, experiment_id: str, head: str) -> Iterator[str]:
    """Write a package in parts, so that large experiments do not fill the memory.

    Args:
        store: Where experiments are stored.
        experiment_id: Identifier of the experiment.
        head: The experiment as JSON, which begins the package.

    Yields:
        Pieces of the file in order.
    """
    yield head.removesuffix("}") + ',"strategies":['
    yield from _listed(
        StrategyPart.model_validate(row) for row in store.strategy_rows(experiment_id)
    )
    yield '],"episodes":['
    yield from _listed(EpisodePart.model_validate(row) for row in store.episode_rows(experiment_id))
    yield "]}"


def _listed(parts: Iterable[_Part]) -> Iterator[str]:
    """Write parts as elements of a JSON list, in groups.

    Args:
        parts: Parts of one list.

    Yields:
        Pieces of the list, without its brackets.
    """
    separator = ""
    for group in batched(parts, _GROUP):
        yield separator + ",".join(part.model_dump_json() for part in group)
        separator = ","


def export_csv(store: ExperimentStore, experiment_id: str) -> Iterator[str]:
    """Return a table with one line per game, piece by piece.

    Args:
        store: Where experiments are stored.
        experiment_id: Identifier of the experiment.

    Yields:
        The header, then groups of lines.
    """
    names = [field.name for field in fields(EpisodeInfo)]
    yield ",".join(names) + "\r\n"
    for group in batched(store.every_episode(experiment_id), _GROUP):
        lines = io.StringIO()
        csv.writer(lines).writerows(asdict(episode).values() for episode in group)
        yield lines.getvalue()


def import_file(database: Database, path: Path) -> str:
    """Add an experiment from a file and return its identifier.

    Args:
        database: The application database.
        path: The JSON file.

    Returns:
        The identifier of the experiment, the same as on the other computer.

    Raises:
        AppError: When the file is too large, damaged, does not match the rules of the
            games or was imported before.
    """
    try:
        if path.stat().st_size > MAX_PACKAGE_BYTES:
            raise AppError("package_too_large", "The file is too large.", 413)
        package = Package.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise AppError("invalid_package", "This is not a valid experiment file.", 422) from error
    _check(package)
    try:
        with Session(database.engine) as session, session.begin():
            _add_experiment(session, package.experiment)
            _add_strategies(session, package)
            _add_games(session, package)
    except IntegrityError as error:
        raise AppError(
            "import_conflict", "This experiment is already here or its parts repeat.", 409
        ) from error
    return str(package.experiment.id)


def _add_experiment(session: Session, part: ExperimentPart) -> None:
    """Add the imported experiment to the session.

    Args:
        session: Open database session.
        part: The imported experiment.
    """
    config = load_config(part.config)
    session.add(
        ExperimentRow(
            **part.model_dump(exclude={"id", "created_at", "finished_at", "config"}),
            config=config.model_dump(mode="json"),
            id=str(part.id),
            created_at=_naive(part.created_at),
            finished_at=_naive(part.finished_at),
            kind=config.kind,
            name=config.name,
        )
    )
    session.flush()


def _add_strategies(session: Session, package: Package) -> None:
    """Add the imported strategies, parents before their children.

    Args:
        session: Open database session.
        package: The whole imported package.
    """
    known = {part.id for part in package.strategies}
    for part in sorted(package.strategies, key=lambda item: item.version):
        session.add(
            StrategyRow(
                **part.model_dump(exclude={"id", "parent_id"}),
                id=str(part.id),
                # A parent from another experiment may not exist here.
                parent_id=str(part.parent_id) if part.parent_id in known else None,
                experiment_id=str(package.experiment.id),
            )
        )
        session.flush()


def _add_games(session: Session, package: Package) -> None:
    """Add the imported games with their decisions, in groups.

    Args:
        session: Open database session.
        package: The whole imported package.
    """
    for group in batched(package.episodes, _GROUP):
        session.add_all(
            EpisodeRow(
                **game.model_dump(exclude={"strategy_id", "record", "decisions"}),
                experiment_id=str(package.experiment.id),
                strategy_id=str(game.strategy_id) if game.strategy_id else None,
                record=game.record.model_dump(mode="json"),
                decisions=[DecisionRow(**item.model_dump()) for item in game.decisions],
            )
            for game in group
        )
        session.flush()
        session.expunge_all()  # saved rows need not stay in memory


def _naive(moment: datetime) -> datetime:
    """Return the time in UTC, as it is stored.

    Args:
        moment: Date and time with a time zone.

    Returns:
        Time without a time zone.
    """
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _check(package: Package) -> None:
    """Check that all parts fit together and games really end as recorded.

    Args:
        package: The whole imported package.

    Raises:
        DamagedPackageError: When the parts contradict each other.
        AppError: When the settings, a strategy or the version of the rules is not valid.
    """
    config = load_config(package.experiment.config)
    _check_names(config)
    _check_result(config, package.experiment.result)
    known = {part.id for part in package.strategies}
    versions = {part.id: part.version for part in package.strategies}
    for part in package.strategies:
        strategy = load_strategy(part.payload)
        later = part.parent_id in known and versions[part.parent_id] >= part.version
        if strategy.kind != part.kind or strategy.game_id != config.game_id or later:
            raise DamagedPackageError
    for episode in package.episodes:
        record = episode.record
        if (
            record.game_id != config.game_id
            or record.config.difficulty != config.difficulty
            or (episode.strategy_id is not None and episode.strategy_id not in known)
            or len({item.move for item in episode.decisions}) != len(episode.decisions)
            or any(item.move > len(record.actions) for item in episode.decisions)
        ):
            raise DamagedPackageError
        _check_game(episode, record)
    if isinstance(config, MatchConfig) and len(package.episodes) > 1:
        raise DamagedPackageError


def _check_names(config: AnyConfig) -> None:
    """Check that the game and the agents exist. Their names are shown to people.

    Args:
        config: Settings of the experiment.

    Raises:
        DamagedPackageError: When an agent is unknown or a player is missing.
        AppError: When there is no such game.
    """
    game = create_game(config.game_id).spec
    known = {spec.id for spec in list_agents()}
    if isinstance(config, MatchConfig):
        used = {player.agent_id for player in config.players}
        known.add(HUMAN)
        if len(config.players) != game.players:
            raise DamagedPackageError
    else:
        used = {config.agent_id}
    if not used <= known:
        raise DamagedPackageError


def _check_result(config: AnyConfig, result: dict[str, Any] | None) -> None:
    """Check the shape of the result, which only learning experiments have.

    Args:
        config: Settings of the experiment.
        result: The result from the package.

    Raises:
        DamagedPackageError: When the result is damaged or should not be there.
    """
    if result is None:
        return
    if not isinstance(config, LearningConfig):
        raise DamagedPackageError
    try:
        LearningResult.model_validate(result)
    except ValidationError as error:
        raise DamagedPackageError from error


def _check_game(episode: EpisodePart, record: GameRecord) -> None:
    """Replay a game and compare the result.

    Args:
        episode: The imported game.
        record: The seed, the settings and the moves of the game.

    Raises:
        DamagedPackageError: When the game breaks the rules or ends otherwise than recorded.
        AppError: When the rules have changed since the game was played.
    """
    game = create_game(record.game_id)
    if game.spec.rules_version != record.rules_version:
        raise AppError(
            "replay_version_mismatch", "The file comes from another version of the rules.", 409
        )
    if episode.player >= game.spec.players:
        raise DamagedPackageError
    try:
        game.reset(record.seed, record.config)
        moves, reward = 0, 0.0
        for action in record.actions:
            moves += game.current_player() == episode.player
            reward += game.step(action).rewards[episode.player]
    except AppError as error:
        raise DamagedPackageError from error
    if episode.moves != moves or not isclose(episode.reward, reward, abs_tol=1e-6):
        raise DamagedPackageError
    if episode.fallback_moves > moves:
        raise DamagedPackageError
    result = game.result()
    if result is None:
        # Only a forfeited game ends before the rules say so; the one who gives up loses.
        if episode.ending != "forfeit" or episode.outcome not in (0.0, 1.0):
            raise DamagedPackageError
    elif (episode.outcome, episode.score, episode.ending) != (
        result.outcomes[episode.player],
        result.scores[episode.player],
        result.reason,
    ):
        raise DamagedPackageError
