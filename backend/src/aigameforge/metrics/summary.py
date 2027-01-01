"""Metrics of a series of games."""

from pydantic import BaseModel, ConfigDict


class SeriesMetrics(BaseModel):
    """Summary of the tested agent's games.

    Attributes:
        games: Number of finished games.
        outcome: Average outcome from 0 to 1.
        low: Lower end of the 95% interval of the average outcome.
        high: Upper end of that interval.
        wins: Games with outcome 1.
        draws: Games with outcome 0.5 in two-player games.
        score: Average natural game points.
        reward: Average sum of rewards.
        moves: Average number of the agent's moves.
        total_moves: All moves of the agent.
        invalid_attempts: Rejected answers.
        fallback_share: Share of moves drawn at random after failed answers.
        decision_ms: Average time of one decision.
        game_ms: Average time of a game, without waiting for a viewer.
        prompt_tokens: Tokens in questions, or `None` when unknown.
        completion_tokens: Tokens in answers, or `None` when unknown.
        endings: Number of games by the reason they ended.
    """

    model_config = ConfigDict(frozen=True)

    games: int
    outcome: float
    low: float
    high: float
    wins: int
    draws: int
    score: float
    reward: float
    moves: float
    total_moves: int
    invalid_attempts: int
    fallback_share: float
    decision_ms: float
    game_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None
    endings: dict[str, int]


def wilson(average: float, games: int) -> tuple[float, float]:
    """Return the 95% Wilson interval of an average outcome between 0 and 1.

    For outcomes other than 0 and 1 the interval is wider than necessary, never narrower.

    The interval shows where the true average probably lies. The more games, the narrower it is.

    Args:
        average: Average outcome from 0 to 1.
        games: Number of games.

    Returns:
        The lower and the upper end.
    """
    z = 1.96
    scale = 1 + z**2 / games
    centre = (average + z**2 / (2 * games)) / scale
    half = z * (average * (1 - average) / games + z**2 / (4 * games**2)) ** 0.5 / scale
    return max(0.0, centre - half), min(1.0, centre + half)
