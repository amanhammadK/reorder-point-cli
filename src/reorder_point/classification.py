"""ABC (annual revenue) x XYZ (demand volatility) 9-box SKU classification."""

from __future__ import annotations

from collections import defaultdict

from reorder_point.models import MatrixCell, SkuPlan

POLICY_HINTS: dict[str, str] = {
    "AX": "Continuous review, tight safety stock, automated replenishment",
    "AY": "Continuous review, dynamic safety stock, close forecast tracking",
    "AZ": "High-value volatile; review make-to-order or supplier consignment",
    "BX": "Standard EOQ/ROP policy with periodic parameter audits",
    "BY": "ROP with moderate safety stock and monthly forecast refresh",
    "BZ": "Buffer selectively or shorten lead times via secondary sourcing",
    "CX": "Low-touch min/max or larger order batches to cut admin cost",
    "CY": "Periodic review with simple reorder triggers and pack rounding",
    "CZ": "Order-on-demand or rationalize SKU; avoid speculative buffer stock",
}


def classify_abc(
    revenues_by_sku: dict[str, float],
    *,
    a_cutoff: float = 0.80,
    b_cutoff: float = 0.95,
) -> dict[str, tuple[str, float, float]]:
    """Classify SKUs into A, B, or C tiers by cumulative annual revenue share.

    Returns ``{sku: (abc_class, revenue_share, cumulative_share)}``.
    SKUs are sorted descending by annual revenue (ties broken by SKU ID).
    The item that first crosses ``a_cutoff`` (when prior cumulative share < a_cutoff)
    remains in tier A, following standard Pareto inventory practice.
    """
    total_revenue = sum(max(0.0, rev) for rev in revenues_by_sku.values())
    ordered = sorted(revenues_by_sku.items(), key=lambda pair: (-pair[1], pair[0]))

    result: dict[str, tuple[str, float, float]] = {}
    if total_revenue <= 0.0:
        for sku, _ in ordered:
            result[sku] = ("C", 0.0, 0.0)
        return result

    cumulative = 0.0
    for sku, rev in ordered:
        share = max(0.0, rev) / total_revenue
        prev_cumulative = cumulative
        cumulative = min(1.0, cumulative + share)

        if rev <= 0.0:
            tier = "C"
        elif prev_cumulative < a_cutoff:
            tier = "A"
        elif prev_cumulative < b_cutoff:
            tier = "B"
        else:
            tier = "C"

        result[sku] = (tier, share, cumulative)

    return result


def classify_xyz(
    demand_cv: float | None,
    *,
    x_cutoff: float = 0.50,
    y_cutoff: float = 1.00,
) -> str:
    """Classify demand volatility via coefficient of variation (CV = std / mean)."""
    if demand_cv is None:
        return "Z"
    if demand_cv <= x_cutoff:
        return "X"
    if demand_cv <= y_cutoff:
        return "Y"
    return "Z"


def build_abc_xyz_matrix(
    skus: list[SkuPlan],
    unit_cost_by_sku: dict[str, float],
) -> tuple[MatrixCell, ...]:
    """Aggregate planned SKUs into all 9 ABC x XYZ matrix cells."""
    total_revenue = sum(sku.annual_revenue for sku in skus)
    buckets: dict[str, list[SkuPlan]] = defaultdict(list)
    for sku in skus:
        buckets[sku.abc_xyz_class].append(sku)

    cells: list[MatrixCell] = []
    for abc in ("A", "B", "C"):
        for xyz in ("X", "Y", "Z"):
            code = f"{abc}{xyz}"
            group = buckets.get(code, [])
            cell_revenue = sum(item.annual_revenue for item in group)
            rev_share = (cell_revenue / total_revenue) if total_revenue > 0.0 else 0.0
            ss_value = sum(item.safety_stock * unit_cost_by_sku[item.sku] for item in group)
            cells.append(
                MatrixCell(
                    abc_class=abc,
                    xyz_class=xyz,
                    code=code,
                    sku_count=len(group),
                    annual_revenue=cell_revenue,
                    revenue_share=rev_share,
                    safety_stock_value=ss_value,
                    policy_hint=POLICY_HINTS[code],
                )
            )
    return tuple(cells)
