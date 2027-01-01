"""Comparing results before and after learning."""

from collections.abc import Sequence
from random import Random
from statistics import fmean
from typing import Literal

from pydantic import BaseModel, ConfigDict

type Verdict = Literal["improved", "no_evidence", "worse"]

MIN_GAMES = 20
RECOMMENDED_GAMES = 100
_RESAMPLES = 5000


class Comparison(BaseModel):
    """Difference between two series of games played on the same seeds.

    Attributes:
        games: Number of compared pairs.
        before: Average outcome of the first series.
        after: Average outcome of the second series.
        difference: `after - before`.
        low: Lower end of the 95% confidence interval of the difference.
        high: Upper end of that interval.
        verdict: Conclusion drawn from the interval.
        explanation: The conclusion in words.
    """

    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    games: int
    before: float
    after: float
    difference: float
    low: float
    high: float
    verdict: Verdict
    explanation: str


def compare(before: Sequence[float], after: Sequence[float], seed: int = 0) -> Comparison:
    """Compare paired outcomes using a bootstrap confidence interval.

    The differences between pairs are drawn again thousands of times to see how much their
    average can vary by chance. The agent improved only when the whole interval is above zero.

    Args:
        before: Outcomes of the first series.
        after: Outcomes of the second series; the same position means the same seed.
        seed: Randomness of the bootstrap, so that the result can be repeated.

    Returns:
        Averages, the interval of the difference and the verdict.

    Raises:
        ValueError: When the series are empty or differ in length.
    """
    if not before or len(before) != len(after):
        raise ValueError("Both series need the same non-zero number of games")
    count = len(before)
    changes = [new - old for old, new in zip(before, after, strict=True)]
    rng = Random(seed)  # noqa: S311 - statistics, not security
    means = sorted(fmean(rng.choices(changes, k=count)) for _ in range(_RESAMPLES))
    low, high = means[int(0.025 * _RESAMPLES)], means[int(0.975 * _RESAMPLES) - 1]
    verdict: Verdict = "no_evidence"
    if count < MIN_GAMES:
        reason = f"{count} games are too few for a verdict; at least {MIN_GAMES} are needed."
    elif low > 0:
        verdict = "improved"
        reason = "The whole confidence interval is above zero."
    elif high < 0:
        verdict = "worse"
        reason = "The whole confidence interval is below zero."
    else:
        reason = "The confidence interval contains zero, so the difference may be chance."
    return Comparison(
        games=count,
        before=fmean(before),
        after=fmean(after),
        difference=fmean(changes),
        low=low,
        high=high,
        verdict=verdict,
        explanation=reason,
    )
