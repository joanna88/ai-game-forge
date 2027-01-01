"""Putting experiments side by side."""

from pydantic import BaseModel

from aigameforge.core.errors import AppError
from aigameforge.experiments.config import LearningConfig, MatchConfig
from aigameforge.experiments.records import Experiment
from aigameforge.experiments.store import ExperimentStore
from aigameforge.games.registry import create_game
from aigameforge.metrics.comparison import Comparison, compare
from aigameforge.metrics.summary import SeriesMetrics

MAX_COMPARED = 10


class ComparedExperiment(BaseModel):
    """One experiment in a comparison.

    Attributes:
        id: Identifier of the experiment.
        name: Name given by the user.
        game_id: The game.
        agent_id: The tested agent.
        model: The model, if the agent used one.
        phase: Phase whose games are compared.
        metrics: Metrics of that phase, or `None` when it has no games.
        against_first: Difference to the first experiment, when a fair one exists.
        problem: Why there is no fair difference.
    """

    id: str
    name: str
    game_id: str
    agent_id: str
    model: str | None
    phase: str
    metrics: SeriesMetrics | None
    against_first: Comparison | None = None
    problem: str = ""


def compare_experiments(store: ExperimentStore, identifiers: list[str]) -> list[ComparedExperiment]:
    """Return metrics and differences to the first experiment.

    A difference is computed only for games on the same boards against the same
    opponent. Anything else would compare luck or difficulty.

    Args:
        store: Where experiments are stored.
        identifiers: Identifiers of the experiments, the reference first.

    Returns:
        Experiments in the given order; the first one has no difference.

    Raises:
        AppError: When there are too few or too many experiments or one does not exist.
    """
    if not 2 <= len(identifiers) <= MAX_COMPARED or len(set(identifiers)) != len(identifiers):
        raise AppError(
            "wrong_number", f"Choose from 2 to {MAX_COMPARED} different experiments.", 422
        )
    experiments = [store.experiment(identifier) for identifier in identifiers]
    first, first_phase = experiments[0], _phase(store, experiments[0])
    base = store.outcomes(first.id, first_phase)
    compared = []
    for experiment in experiments:
        config = experiment.config
        if isinstance(config, MatchConfig):
            raise AppError("not_comparable", "A single game cannot be compared.", 422)
        phase = _phase(store, experiment)
        item = ComparedExperiment(
            id=experiment.id,
            name=config.name,
            game_id=config.game_id,
            agent_id=config.agent_id,
            model=config.model.settings.model if config.model else None,
            phase=phase,
            metrics=store.metrics(experiment.id).get(phase),
        )
        if experiment is not first:
            outcomes = store.outcomes(experiment.id, phase)
            item.problem = _problem(first, experiment, base, outcomes)
            if not item.problem:
                games = min(len(base), len(outcomes))
                item.against_first = compare(base[:games], outcomes[:games], config.seed)
        compared.append(item)
    return compared


def _phase(store: ExperimentStore, experiment: Experiment) -> str:
    """Return the phase that shows what the agent can do in the end.

    Args:
        store: Where experiments are stored.
        experiment: The stored experiment.

    Returns:
        `play` for a series, `test` for learning or, before its final test, `baseline`.
    """
    if not isinstance(experiment.config, LearningConfig):
        return "play"
    return "test" if store.outcomes(experiment.id, "test") else "baseline"


def _problem(first: Experiment, other: Experiment, base: list[float], new: list[float]) -> str:
    """Return why two experiments cannot be compared fairly, or an empty text.

    Args:
        first: The experiment to compare with.
        other: The compared experiment.
        base: Outcomes of the first experiment.
        new: Outcomes of the compared experiment.

    Returns:
        The explanation for the user.
    """
    a, b = first.config, other.config
    if a.game_id != b.game_id:
        return "Different games."
    if a.difficulty != b.difficulty:
        return "Different difficulty levels."
    if a.seed != b.seed:
        return "Different seeds, so the boards were not the same."
    two_players = create_game(a.game_id).spec.players == 2
    if two_players and getattr(a, "opponent_id", "") != getattr(b, "opponent_id", ""):
        return "Different opponents."
    if not base or not new:
        return "One of the experiments has no finished games to compare."
    return ""
