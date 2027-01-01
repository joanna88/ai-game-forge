"""API endpoints for experiments, games, strategies and the Playground.

Functions in this module only translate requests. The work is done in the `experiments` package.
"""

from collections.abc import Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import Field

from aigameforge.agents.registry import list_agents
from aigameforge.api.experiment_views import (
    AgentView,
    Command,
    Created,
    DecisionView,
    EpisodeView,
    ExperimentDetails,
    ExperimentView,
    GameView,
    HumanMove,
    MatchCommand,
    MatchView,
    StrategyDetails,
    StrategyView,
    experiment_basics,
)
from aigameforge.api.security import require_session
from aigameforge.composition import Services
from aigameforge.experiments.compare import ComparedExperiment, compare_experiments
from aigameforge.experiments.config import (
    HUMAN,
    LearningConfig,
    MatchConfig,
    SeriesConfig,
)
from aigameforge.experiments.estimate import Estimate, estimate
from aigameforge.experiments.statistics import DashboardData, TrendPoint, dashboard, trend
from aigameforge.experiments.storage import (
    OldKind,
    OldResults,
    StorageView,
    delete_old,
    old_results,
    storage,
)
from aigameforge.experiments.transfer import export_csv, export_json
from aigameforge.games.registry import list_games
from aigameforge.games.replay import replay
from aigameforge.learning.description import describe

router = APIRouter(prefix="/api", dependencies=[Depends(require_session)])

type NewExperiment = Annotated[SeriesConfig | LearningConfig, Field(discriminator="kind")]
type Identifier = Annotated[str, Path(pattern=r"^[0-9a-f-]{36}$")]
type RowId = Annotated[int, Path(ge=1, lt=2**63)]
type Limit = Annotated[int, Query(ge=1, le=200)]
type Days = Annotated[int, Query(ge=0, le=36_500)]
type Offset = Annotated[int, Query(ge=0, le=10**9)]


def _services(request: Request) -> Services:
    """Return the services created at the start of the application.

    Args:
        request: The HTTP request.

    Returns:
        Services for experiments and Playground games.
    """
    services: Services = request.app.state.services
    return services


@router.get("/games")
def games() -> list[GameView]:
    """Return available games.

    Returns:
        Games with their rules and number of players.
    """
    return [GameView.model_validate(spec) for spec in list_games()]


@router.get("/agents")
def agents() -> list[AgentView]:
    """Return available agents and the seat for a person.

    Returns:
        Agents with their descriptions and requirements.
    """
    views = [
        AgentView(
            id=spec.id,
            name=spec.name,
            description=spec.description,
            needs_llm=spec.needs_llm,
            learns=spec.learns,
            games=sorted(spec.games) if spec.games else None,
        )
        for spec in list_agents()
    ]
    person = AgentView(
        id=HUMAN,
        name="Human",
        description="You choose the moves yourself.",
        needs_llm=False,
        learns=False,
        games=None,
        playground_only=True,
    )
    return [*views, person]


@router.get("/experiments")
def experiments(
    request: Request,
    kind: Literal["experiments", "matches"] = "experiments",
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[ExperimentView]:
    """Return the newest experiments or Playground games.

    Args:
        request: The HTTP request.
        kind: Whether to use experiments or Playground games.
        limit: Largest number of results.
        offset: Number of results to skip.

    Returns:
        One page of the list, the newest first.
    """
    items = _services(request).store.experiments(
        matches=kind == "matches", limit=limit, offset=offset
    )
    return [ExperimentView(**experiment_basics(item)) for item in items]


@router.post("/experiments", status_code=201)
def create(body: NewExperiment, request: Request) -> Created:
    """Add an experiment to the queue.

    Args:
        body: Settings of the experiment.
        request: The HTTP request.

    Returns:
        The identifier of the new experiment.
    """
    return Created(id=_services(request).manager.submit(body))


@router.post("/experiments/estimate")
def estimate_experiment(body: NewExperiment, request: Request) -> Estimate:
    """Return the expected time and cost, without starting anything.

    Args:
        body: Settings of the experiment.
        request: The HTTP request.

    Returns:
        Number of games, time, cost and warnings.
    """
    services = _services(request)
    return estimate(body, services.store, services.hub)


@router.get("/experiments/compare")
def compare(
    request: Request, ids: Annotated[list[str], Query(max_length=20)]
) -> list[ComparedExperiment]:
    """Compare experiments with the first one.

    Args:
        request: The HTTP request.
        ids: Identifiers of the experiments, the reference first.

    Returns:
        The given experiments in the same order.
    """
    return compare_experiments(_services(request).store, ids)


@router.get("/experiments/{experiment_id}")
def experiment(experiment_id: Identifier, request: Request) -> ExperimentDetails:
    """Return an experiment with its metrics and progress.

    Args:
        experiment_id: Identifier of the experiment.
        request: The HTTP request.

    Returns:
        Settings, state, results and, while it runs, the watched game.
    """
    services = _services(request)
    item = services.store.experiment(experiment_id)
    return ExperimentDetails(
        **experiment_basics(item),
        progress=services.manager.progress(experiment_id),
        live=services.manager.live_game(experiment_id),
        result=item.result,
        metrics=services.store.metrics(experiment_id),
    )


@router.delete("/experiments/{experiment_id}", status_code=204)
def remove(experiment_id: Identifier, request: Request) -> None:
    """Delete an experiment with its games and strategies.

    Args:
        experiment_id: Identifier of the experiment.
        request: The HTTP request.
    """
    _services(request).store.delete(experiment_id)


@router.post("/experiments/{experiment_id}/control", status_code=204)
def control(experiment_id: Identifier, body: Command, request: Request) -> None:
    """Pause, resume, stop, watch the next game or change the speed.

    Args:
        experiment_id: Identifier of the experiment.
        body: The command and, for a change of speed, the new pause.
        request: The HTTP request.
    """
    _services(request).manager.control(experiment_id, body.action, body.delay_ms)


@router.get("/experiments/{experiment_id}/episodes")
def episodes(
    experiment_id: Identifier,
    request: Request,
    phase: Annotated[str | None, Query(max_length=20)] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[EpisodeView]:
    """Return games in the order they were played.

    Args:
        experiment_id: Identifier of the experiment.
        request: The HTTP request.
        phase: Only games of this phase.
        limit: Largest number of results.
        offset: Number of results to skip.

    Returns:
        One page of the list, without moves.
    """
    items = _services(request).store.episodes(
        experiment_id, phase=phase, limit=limit, offset=offset
    )
    return [EpisodeView.model_validate(item) for item in items]


@router.get("/experiments/{experiment_id}/trend")
def experiment_trend(experiment_id: Identifier, request: Request) -> list[TrendPoint]:
    """Return averages of consecutive games, for charts.

    Args:
        experiment_id: Identifier of the experiment.
        request: The HTTP request.

    Returns:
        Points of the chart in the order of games.
    """
    return trend(request.app.state.database, experiment_id)


@router.get("/dashboard")
def dashboard_data(request: Request) -> DashboardData:
    """Return the overall state of the application.

    Args:
        request: The HTTP request.

    Returns:
        Totals, active agents and results by game.
    """
    return dashboard(request.app.state.database)


@router.get("/storage")
def storage_use(request: Request) -> StorageView:
    """Return the space used by results and the free space.

    Args:
        request: The HTTP request.

    Returns:
        Both sizes in bytes.
    """
    return storage(request.app.state.database)


@router.get("/storage/old")
def count_old(kind: OldKind, older_than_days: Days, request: Request) -> OldResults:
    """Count what a cleanup would delete.

    Args:
        kind: Whether to use experiments or Playground games.
        older_than_days: Smallest age in days.
        request: The HTTP request.

    Returns:
        The number of experiments and games that would disappear.
    """
    return old_results(request.app.state.database, kind, older_than_days)


@router.delete("/storage/old")
def remove_old(kind: OldKind, older_than_days: Days, request: Request) -> OldResults:
    """Delete finished experiments or Playground games of the given age.

    Args:
        kind: Whether to use experiments or Playground games.
        older_than_days: Smallest age in days.
        request: The HTTP request.

    Returns:
        The number of deleted experiments and games.
    """
    return delete_old(request.app.state.database, kind, older_than_days)


@router.get("/experiments/{experiment_id}/export")
def export(
    experiment_id: Identifier, request: Request, format: Literal["json", "csv"] = "json"
) -> Response:
    """Download the complete experiment (JSON) or a table of games (CSV).

    Args:
        experiment_id: Identifier of the experiment.
        request: The HTTP request.
        format: `json` for everything or `csv` for a table of games.

    Returns:
        The file, sent piece by piece.
    """
    services = _services(request)
    # The identifier contains only digits, letters and dashes, see `Identifier`.
    file_name = f"experiment-{experiment_id}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{file_name}"'}
    if format == "json":
        pieces = export_json(request.app.state.database, experiment_id)
        return StreamingResponse(pieces, media_type="application/json", headers=headers)
    services.store.experiment(experiment_id)
    return StreamingResponse(
        export_csv(services.store, experiment_id), media_type="text/csv", headers=headers
    )


@router.get("/episodes/{episode_id}/replay")
def replay_episode(episode_id: RowId, request: Request) -> list[dict[str, Any]]:
    """Return all boards of a stored game.

    Args:
        episode_id: Identifier of the stored game.
        request: The HTTP request.

    Returns:
        The initial board and one board after every move.
    """
    return list(replay(_services(request).store.record(episode_id)))


@router.get("/episodes/{episode_id}/decisions")
def decisions(episode_id: RowId, request: Request) -> list[DecisionView]:
    """Return every decision of a stored game.

    Args:
        episode_id: Identifier of the stored game.
        request: The HTTP request.

    Returns:
        Decisions of all players in the order of moves.
    """
    items = _services(request).store.decisions(episode_id)
    return [DecisionView.model_validate(item) for item in items]


@router.get("/strategies")
def strategies(
    request: Request,
    game_id: Annotated[str | None, Query(max_length=50)] = None,
    experiment_id: Annotated[str | None, Query(max_length=50)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[StrategyView]:
    """Return stored strategy versions.

    Args:
        request: The HTTP request.
        game_id: Only strategies for this game.
        experiment_id: Only strategies made in this experiment.
        limit: Largest number of results.
        offset: Number of results to skip.

    Returns:
        One page of the list, the newest experiments first.
    """
    items: Sequence[object] = _services(request).store.list_strategies(
        game_id=game_id, experiment_id=experiment_id, limit=limit, offset=offset
    )
    return [StrategyView.model_validate(item) for item in items]


@router.get("/strategies/{strategy_id}")
def strategy(strategy_id: Identifier, request: Request) -> StrategyDetails:
    """Return a strategy with what changed since the version it was made from.

    Args:
        strategy_id: Identifier of the strategy version.
        request: The HTTP request.

    Returns:
        The description together with the differences from the parent.
    """
    store = _services(request).store
    version = store.strategy(strategy_id)
    parent = store.strategy(version.parent_id).strategy if version.parent_id else None
    return StrategyDetails(
        id=version.id,
        experiment_id=version.experiment_id,
        parent_id=version.parent_id,
        game_id=version.strategy.game_id,
        kind=version.strategy.kind,
        version=version.version,
        status=version.status,
        summary=version.summary,
        validation_outcome=version.validation_outcome,
        description=describe(version.strategy, parent),
    )


@router.post("/matches", status_code=201)
def start_match(body: MatchConfig, request: Request) -> Created:
    """Start a Playground game.

    Args:
        body: Settings of the game.
        request: The HTTP request.

    Returns:
        The identifier of the new game.
    """
    return Created(id=_services(request).matches.start(body))


@router.get("/matches/{match_id}")
def match_state(match_id: Identifier, request: Request) -> MatchView:
    """Return the board, whose turn it is and the latest move.

    Args:
        match_id: Identifier of the game.
        request: The HTTP request.

    Returns:
        The state of the current or latest game.
    """
    return MatchView.model_validate(_services(request).matches.state(match_id))


@router.post("/matches/{match_id}/actions", status_code=204)
def human_move(match_id: Identifier, body: HumanMove, request: Request) -> None:
    """Make a move for a person.

    Args:
        match_id: Identifier of the game.
        body: The move and the seat of the person.
        request: The HTTP request.
    """
    _services(request).matches.act(match_id, body.seat, body.action)


@router.post("/matches/{match_id}/control", status_code=204)
def control_match(match_id: Identifier, body: MatchCommand, request: Request) -> None:
    """Pause, resume, stop or change the speed.

    Args:
        match_id: Identifier of the game.
        body: The command and, for a change of speed, the new pause.
        request: The HTTP request.
    """
    _services(request).matches.control(match_id, body.action, body.delay_ms)
