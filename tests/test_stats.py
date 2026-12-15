"""Tests for pure-Python statistical primitives and exact normal quantiles."""

from __future__ import annotations

import math
import statistics

import pytest

from reorder_point.stats import (
    coefficient_of_variation,
    mean,
    normal_cdf,
    normal_ppf,
    sample_std,
)


@pytest.mark.parametrize(
    ("p", "expected"),
    [
        (0.50, 0.0),
        (0.90, 1.2815515655446004),
        (0.95, 1.6448536269514722),
        (0.975, 1.959963984540054),
        (0.99, 2.3263478740408408),
        (0.999, 3.090232306167813),
        (0.01, -2.3263478740408408),
        (0.001, -3.090232306167813),
    ],
)
def test_normal_ppf_matches_exact_quantiles(p: float, expected: float) -> None:
    z = normal_ppf(p)
    assert z == pytest.approx(expected, abs=1e-12)
    assert z == pytest.approx(statistics.NormalDist().inv_cdf(p), abs=1e-12)
    assert normal_cdf(z) == pytest.approx(p, abs=1e-12)


@pytest.mark.parametrize("bad_p", [0.0, 1.0, -0.1, 1.5, float("nan"), float("inf")])
def test_normal_ppf_rejects_invalid_probabilities(bad_p: float) -> None:
    with pytest.raises(ValueError, match="0 < p < 1"):
        normal_ppf(bad_p)


def test_mean_sample_std_and_cv() -> None:
    assert mean([]) == 0.0
    assert sample_std([]) == 0.0
    assert sample_std([42.0]) == 0.0

    values = [10.0, 12.0, 14.0, 16.0, 18.0]
    avg = mean(values)
    std = sample_std(values)
    assert avg == pytest.approx(14.0)
    assert std == pytest.approx(math.sqrt(10.0), rel=1e-12)
    assert coefficient_of_variation(avg, std) == pytest.approx(math.sqrt(10.0) / 14.0)
    assert coefficient_of_variation(0.0, 0.0) is None
