"""Verdicts about learning."""

from random import Random

import pytest

from aigameforge.metrics.comparison import compare


def test_clear_differences() -> None:
    low, high = [0.0, 0.5] * 50, [0.5, 1.0] * 50
    better = compare(low, high)
    assert (better.verdict, better.before, better.after) == ("improved", 0.25, 0.75)
    assert better.low == better.high == better.difference == 0.5
    assert compare(high, low).verdict == "worse"
    assert compare(low, low).verdict == "no_evidence"


def test_interval_matches_theory() -> None:
    rng = Random(1)
    changes = [rng.gauss(0.1, 1) for _ in range(400)]
    result = compare([0.0] * 400, changes)
    half = 1.96 * (sum((c - result.difference) ** 2 for c in changes) / 399) ** 0.5 / 20
    assert result.low == pytest.approx(result.difference - half, abs=0.015)
    assert result.high == pytest.approx(result.difference + half, abs=0.015)


def test_chance_rarely_looks_like_improvement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aigameforge.metrics.comparison._RESAMPLES", 400)
    rng = Random(2)
    verdicts = [
        compare(
            [rng.choice((0.0, 1.0)) for _ in range(50)],
            [rng.choice((0.0, 1.0)) for _ in range(50)],
            seed,
        ).verdict
        for seed in range(400)
    ]
    # In theory 2.5% each way; the limit leaves room for the randomness of this test.
    assert verdicts.count("improved") <= 24
    assert verdicts.count("worse") <= 24


def test_few_games_never_give_a_verdict() -> None:
    result = compare([0.0] * 19, [1.0] * 19)
    assert result.verdict == "no_evidence"
    assert "too few" in result.explanation


@pytest.mark.parametrize("after", [[], [1.0]])
def test_series_must_match(after: list[float]) -> None:
    with pytest.raises(ValueError, match="same non-zero"):
        compare([0.0, 1.0] if after else [], after)
