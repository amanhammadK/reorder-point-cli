"""Tests for ABC (revenue) x XYZ (demand volatility) 9-box classification."""

from __future__ import annotations

import pytest

from reorder_point.classification import classify_abc, classify_xyz
from reorder_point.engine import build_plan
from reorder_point.models import DemandObservation, ItemMaster


def test_classify_abc_pareto_tiers() -> None:
    revenues = {
        "HIGH-1": 500.0,  # 50% -> A
        "HIGH-2": 320.0,  # cum 82% (prior 50% < 80%) -> A
        "MID-1": 100.0,  # cum 92% (prior 82% < 95%) -> B
        "MID-2": 40.0,  # cum 96% (prior 92% < 95%) -> B
        "LOW-1": 30.0,  # cum 99% -> C
        "LOW-2": 10.0,  # cum 100% -> C
    }
    tiers = classify_abc(revenues, a_cutoff=0.80, b_cutoff=0.95)
    assert tiers["HIGH-1"][0] == "A"
    assert tiers["HIGH-2"][0] == "A"
    assert tiers["MID-1"][0] == "B"
    assert tiers["MID-2"][0] == "B"
    assert tiers["LOW-1"][0] == "C"
    assert tiers["LOW-2"][0] == "C"
    assert sum(v[1] for v in tiers.values()) == pytest.approx(1.0)


def test_classify_abc_all_zero_revenue() -> None:
    tiers = classify_abc({"A": 0.0, "B": 0.0})
    assert tiers["A"] == ("C", 0.0, 0.0)
    assert tiers["B"] == ("C", 0.0, 0.0)


def test_classify_xyz_thresholds() -> None:
    assert classify_xyz(0.0) == "X"
    assert classify_xyz(0.50) == "X"
    assert classify_xyz(0.51) == "Y"
    assert classify_xyz(1.00) == "Y"
    assert classify_xyz(1.01) == "Z"
    assert classify_xyz(None) == "Z"


def test_nine_box_matrix_conserves_sku_counts_and_revenue() -> None:
    items = [
        ItemMaster(sku="AX-SKU", unit_cost=100.0, unit_price=200.0),
        ItemMaster(sku="BZ-SKU", unit_cost=20.0, unit_price=40.0),
        ItemMaster(sku="CY-SKU", unit_cost=5.0, unit_price=10.0),
    ]
    obs = [
        # AX: steady high revenue
        DemandObservation(sku="AX-SKU", period="2026-01-01", quantity=50.0),
        DemandObservation(sku="AX-SKU", period="2026-01-02", quantity=52.0),
        DemandObservation(sku="AX-SKU", period="2026-01-03", quantity=48.0),
        # BZ: lumpy medium revenue (CV > 1.0)
        DemandObservation(sku="BZ-SKU", period="2026-01-01", quantity=0.0),
        DemandObservation(sku="BZ-SKU", period="2026-01-02", quantity=0.0),
        DemandObservation(sku="BZ-SKU", period="2026-01-03", quantity=120.0),
        # CY: moderate volatility low revenue (CV ~ 0.65)
        DemandObservation(sku="CY-SKU", period="2026-01-01", quantity=5.0),
        DemandObservation(sku="CY-SKU", period="2026-01-02", quantity=15.0),
        DemandObservation(sku="CY-SKU", period="2026-01-03", quantity=25.0),
    ]
    report = build_plan(items, obs)
    assert len(report.matrix) == 9
    assert sum(cell.sku_count for cell in report.matrix) == len(items)
    assert sum(cell.revenue_share for cell in report.matrix) == pytest.approx(1.0)

    by_sku = {s.sku: s for s in report.skus}
    assert by_sku["AX-SKU"].abc_xyz_class == "AX"
    assert by_sku["BZ-SKU"].abc_xyz_class == "BZ"
    assert by_sku["CY-SKU"].abc_xyz_class == "CY"
