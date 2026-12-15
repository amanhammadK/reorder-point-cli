"""Pure-Python statistical primitives and exact standard normal quantiles."""

from __future__ import annotations

import math
from collections.abc import Sequence

_SQRT_2 = math.sqrt(2.0)
_SQRT_2PI = math.sqrt(2.0 * math.pi)

# Peter John Acklam's rational approximation coefficients for the inverse normal CDF.
_A = (
    -3.969683028665376e01,
    2.209460984245205e02,
    -2.759285104469687e02,
    1.383577518672690e02,
    -3.066479806614716e01,
    2.506628277459239e00,
)
_B = (
    -5.447609879822406e01,
    1.615858368580409e02,
    -1.556989798598866e02,
    6.680131188771972e01,
    -1.328068155288572e01,
)
_C = (
    -7.784894002430293e-03,
    -3.223964580411365e-01,
    -2.400758277161838e00,
    -2.549732539343734e00,
    4.374664141464968e00,
    2.938163982698783e00,
)
_D = (
    7.784695709041462e-03,
    3.224671290700398e-01,
    2.445134137142996e00,
    3.754408661907416e00,
)
_P_LOW = 0.02425
_P_HIGH = 1.0 - _P_LOW


def normal_cdf(z: float) -> float:
    """Standard normal cumulative distribution function Phi(z)."""
    return 0.5 * math.erfc(-z / _SQRT_2)


def normal_ppf(p: float) -> float:
    """Exact inverse standard normal CDF (quantile function) Phi^-1(p).

    Uses Acklam's minimax rational approximation followed by one Halley
    refinement iteration against ``math.erfc`` to achieve full IEEE-754 double
    precision (~1e-15 relative error) across (0, 1).
    """
    if not math.isfinite(p) or not (0.0 < p < 1.0):
        raise ValueError(f"probability p must satisfy 0 < p < 1, got {p}")

    if p < _P_LOW:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((_C[0] * q + _C[1]) * q + _C[2]) * q + _C[3]) * q + _C[4]) * q + _C[5]) / (
            (((_D[0] * q + _D[1]) * q + _D[2]) * q + _D[3]) * q + 1.0
        )
    elif p <= _P_HIGH:
        q = p - 0.5
        r = q * q
        x = (
            (((((_A[0] * r + _A[1]) * r + _A[2]) * r + _A[3]) * r + _A[4]) * r + _A[5])
            * q
            / (((((_B[0] * r + _B[1]) * r + _B[2]) * r + _B[3]) * r + _B[4]) * r + 1.0)
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((_C[0] * q + _C[1]) * q + _C[2]) * q + _C[3]) * q + _C[4]) * q + _C[5]) / (
            (((_D[0] * q + _D[1]) * q + _D[2]) * q + _D[3]) * q + 1.0
        )

    # One Halley refinement step brings accuracy to full double precision.
    err = normal_cdf(x) - p
    u = err * _SQRT_2PI * math.exp(0.5 * x * x)
    x -= u / (1.0 + 0.5 * x * u)
    return x


def mean(values: Sequence[float]) -> float:
    """Arithmetic mean of a sequence (0.0 if empty)."""
    if not values:
        return 0.0
    return math.fsum(values) / len(values)


def sample_std(values: Sequence[float], *, ddof: int = 1) -> float:
    """Sample standard deviation using Welford's numerically stable algorithm.

    Returns 0.0 if ``len(values) <= ddof``.
    """
    n = len(values)
    if n <= ddof:
        return 0.0
    avg = 0.0
    m2 = 0.0
    for idx, val in enumerate(values, start=1):
        delta = val - avg
        avg += delta / idx
        m2 += delta * (val - avg)
    return math.sqrt(max(0.0, m2) / (n - ddof))


def coefficient_of_variation(avg: float, std: float) -> float | None:
    """Coefficient of variation (std / mean), or None if mean <= 0."""
    if avg <= 0.0:
        return None
    return std / avg
