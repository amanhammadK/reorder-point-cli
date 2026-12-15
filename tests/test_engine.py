"""Tests for EOQ, lead-time variability, safety stock, ROP, and alert classification."""

from __future__ import annotations

import math

import pytest

from reorder_point.engine import (
    apply_order_constraints,
    build_plan,
    build_sensitivity,
    compute_eoq,
    compute_lead_time_demand_std,
    compute_safety_stock,
)
from reorder_point.models import (
    AlertStatus,
    DataValidationError,
    DemandObservation,
    DemandPeriod,
    ItemMaster,
    PlanningConfig,
)


def test_compute_eoq_formula_and_edge_cases() -> None:
    # D = 1000, S = 50, H = 4 -> sqrt(2 * 1000 * 50 / 4) = sqrt(25000)
    assert compute_eoq(1000.0, 50.0, 4.0) == pytest.approx(math.sqrt(25000.0), rel=1e-12)
    assert compute_eoq(0.0, 50.0, 4.0) == 0.0
    assert compute_eoq(1000.0, 0.0, 4.0) == 0.0
    assert compute_eoq(1000.0, 50.0, 0.0) == 0.0


def test_lead_time_demand_variability_and_safety_stock() -> None:
    # Constant lead time: sigma_LT = sigma_d * sqrt(L) = 4 * sqrt(9) = 12
    sigma_const = compute_lead_time_demand_std(
        daily_mean=20.0, daily_std=4.0, lead_time_days=9.0, lead_time_std_days=0.0
    )
    assert sigma_const == pytest.approx(12.0, rel=1e-12)

    # Stochastic lead time: sqrt(9 * 16 + 400 * 4) = sqrt(1744)
    sigma_var = compute_lead_time_demand_std(
        daily_mean=20.0, daily_std=4.0, lead_time_days=9.0, lead_time_std_days=2.0
    )
    assert sigma_var == pytest.approx(math.sqrt(1744.0), rel=1e-12)

    z95, ss95 = compute_safety_stock(sigma_const, 0.95)
    assert z95 == pytest.approx(1.6448536269514722, abs=1e-12)
    assert ss95 == pytest.approx(12.0 * z95, rel=1e-12)


def test_apply_order_constraints_moq_and_multiple() -> None:
    assert apply_order_constraints(0.0, moq=10.0, order_multiple=5.0) == 0.0
    assert apply_order_constraints(12.3, moq=0.0, order_multiple=0.0) == 13.0
    assert apply_order_constraints(12.3, moq=25.0, order_multiple=0.0) == 25.0
    assert apply_order_constraints(26.0, moq=20.0, order_multiple=10.0) == 30.0
    assert apply_order_constraints(11.0, moq=25.0, order_multiple=10.0) == 30.0


def test_alert_statuses_and_open_po_behavior() -> None:
    # Daily demand = 10, std = 0, lead_time = 5 -> LT demand = 50, SS = 0, ROP = 50.
    items = [
        ItemMaster(sku="S-STOCKOUT", unit_cost=10.0, lead_time_days=5.0, on_hand=0.0, on_order=0.0),
        ItemMaster(
            sku="S-STOCKOUT-COVERED",
            unit_cost=10.0,
            lead_time_days=5.0,
            on_hand=0.0,
            on_order=120.0,
        ),
        ItemMaster(
            sku="S-CRITICAL", unit_cost=10.0, lead_time_days=5.0, on_hand=30.0, on_order=0.0
        ),
        ItemMaster(
            sku="S-REORDER",
            unit_cost=10.0,
            lead_time_days=5.0,
            on_hand=50.0,
            on_order=0.0,
            moq=20.0,
            order_multiple=10.0,
        ),
        ItemMaster(sku="S-WATCH", unit_cost=10.0, lead_time_days=5.0, on_hand=70.0, on_order=0.0),
        ItemMaster(sku="S-OK", unit_cost=10.0, lead_time_days=5.0, on_hand=200.0, on_order=0.0),
        ItemMaster(
            sku="S-INACTIVE", unit_cost=10.0, lead_time_days=5.0, on_hand=15.0, on_order=0.0
        ),
    ]
    observations: list[DemandObservation] = []
    for item in items:
        if item.sku == "S-INACTIVE":
            continue
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            observations.append(DemandObservation(sku=item.sku, period=day, quantity=10.0))

    report = build_plan(items, observations, PlanningConfig(watch_buffer_days=3.0))
    by_sku = {s.sku: s for s in report.skus}

    assert by_sku["S-STOCKOUT"].status is AlertStatus.STOCKOUT
    assert by_sku["S-STOCKOUT"].needs_reorder is True
    assert by_sku["S-STOCKOUT"].recommended_order_qty > 0.0

    # Open PO exceeds ROP: still flagged STOCKOUT operationally, but no duplicate PO suggested.
    assert by_sku["S-STOCKOUT-COVERED"].status is AlertStatus.STOCKOUT
    assert by_sku["S-STOCKOUT-COVERED"].needs_reorder is False
    assert by_sku["S-STOCKOUT-COVERED"].recommended_order_qty == 0.0

    assert by_sku["S-CRITICAL"].status is AlertStatus.CRITICAL
    assert by_sku["S-CRITICAL"].days_of_supply_on_hand == pytest.approx(3.0)
    assert by_sku["S-REORDER"].status is AlertStatus.REORDER
    assert by_sku["S-REORDER"].recommended_order_qty % 10.0 == 0.0
    assert by_sku["S-WATCH"].status is AlertStatus.WATCH
    assert by_sku["S-OK"].status is AlertStatus.OK
    assert by_sku["S-INACTIVE"].status is AlertStatus.INACTIVE
    assert by_sku["S-INACTIVE"].days_of_supply_on_hand is None


def test_fill_missing_days_and_weekly_period_scaling() -> None:
    item = ItemMaster(sku="SKU-A", unit_cost=20.0, lead_time_days=7.0, on_hand=100.0)
    # 20 units across a 4-day calendar window -> mean 5/day when zero-filled vs 10/day raw.
    obs = [
        DemandObservation(sku="SKU-A", period="2026-01-01", quantity=10.0),
        DemandObservation(sku="SKU-A", period="2026-01-04", quantity=10.0),
    ]

    raw_report = build_plan([item], obs, PlanningConfig(fill_missing_days=False))
    filled_report = build_plan([item], obs, PlanningConfig(fill_missing_days=True))

    assert raw_report.skus[0].observations == 2
    assert raw_report.skus[0].daily_mean_demand == pytest.approx(10.0)

    assert filled_report.skus[0].observations == 4
    assert filled_report.skus[0].daily_mean_demand == pytest.approx(5.0)
    assert filled_report.skus[0].daily_std_demand > 0.0

    weekly_obs = [
        DemandObservation(sku="SKU-A", period="2026-W01", quantity=70.0),
        DemandObservation(sku="SKU-A", period="2026-W02", quantity=70.0),
    ]
    weekly_report = build_plan(
        [item],
        weekly_obs,
        PlanningConfig(demand_period=DemandPeriod.WEEK),
    )
    assert weekly_report.skus[0].daily_mean_demand == pytest.approx(10.0)
    assert weekly_report.skus[0].annual_demand == pytest.approx(70.0 * 52.0)


def test_sensitivity_sweep_monotonic_across_service_levels() -> None:
    item = ItemMaster(sku="SKU-1", unit_cost=50.0, lead_time_days=10.0, lead_time_std_days=1.0)
    obs = [
        DemandObservation(sku="SKU-1", period=f"2026-01-{d:02d}", quantity=float(q))
        for d, q in enumerate([10, 14, 8, 12, 16, 9, 13, 11], start=1)
    ]
    report = build_plan([item], obs)
    sens = build_sensitivity(report, service_levels=(0.90, 0.95, 0.99))

    assert len(sens) == 1
    pts = sens[0].points
    assert [p.service_level for p in pts] == [0.90, 0.95, 0.99]
    assert pts[0].safety_stock < pts[1].safety_stock < pts[2].safety_stock
    assert pts[0].reorder_point < pts[1].reorder_point < pts[2].reorder_point
    assert (
        pts[0].annual_safety_holding_cost
        < pts[1].annual_safety_holding_cost
        < pts[2].annual_safety_holding_cost
    )

    with pytest.raises(DataValidationError):
        build_sensitivity(report, service_levels=(1.0,))
