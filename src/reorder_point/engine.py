"""Core operations-research inventory planning engine."""

from __future__ import annotations

import math

from reorder_point.classification import build_abc_xyz_matrix, classify_abc, classify_xyz
from reorder_point.io import aggregate_demand_series
from reorder_point.models import (
    AlertStatus,
    DataValidationError,
    DemandObservation,
    ItemMaster,
    PlanningConfig,
    PlanningReport,
    PlanSummary,
    ServiceLevelPoint,
    SkuPlan,
    SkuSensitivity,
)
from reorder_point.stats import coefficient_of_variation, mean, normal_ppf, sample_std


def compute_eoq(
    annual_demand: float,
    order_cost: float,
    annual_holding_cost_per_unit: float,
) -> float:
    """Classic Wilson Economic Order Quantity: sqrt(2 * D * S / H)."""
    if annual_demand <= 0.0 or order_cost <= 0.0 or annual_holding_cost_per_unit <= 0.0:
        return 0.0
    return math.sqrt((2.0 * annual_demand * order_cost) / annual_holding_cost_per_unit)


def compute_lead_time_demand_std(
    daily_mean: float,
    daily_std: float,
    lead_time_days: float,
    lead_time_std_days: float,
) -> float:
    """Standard deviation of demand over stochastic lead time.

    Uses the law of total variance assuming independent daily demand and lead time:
        sigma_LT = sqrt(mu_L * sigma_d^2 + mu_d^2 * sigma_L^2)
    """
    variance = (lead_time_days * (daily_std**2)) + ((daily_mean**2) * (lead_time_std_days**2))
    return math.sqrt(max(0.0, variance))


def compute_safety_stock(lead_time_demand_std: float, service_level: float) -> tuple[float, float]:
    """Return (z_score, safety_stock) for a target cycle service level."""
    z = normal_ppf(service_level)
    ss = max(0.0, z * lead_time_demand_std)
    return z, ss


def apply_order_constraints(raw_qty: float, moq: float = 0.0, order_multiple: float = 0.0) -> float:
    """Apply minimum order quantity and case-pack rounding constraints."""
    if raw_qty <= 0.0:
        return 0.0
    qty = max(raw_qty, moq)
    if order_multiple > 0.0:
        packs = math.ceil(qty / order_multiple)
        qty = packs * order_multiple
    else:
        qty = float(math.ceil(qty))
    return qty


def _resolve_holding_cost(item: ItemMaster, config: PlanningConfig) -> float:
    if item.holding_cost is not None:
        return item.holding_cost
    rate = (
        item.holding_cost_rate
        if item.holding_cost_rate is not None
        else config.default_holding_rate
    )
    return item.unit_cost * rate


def _classify_status(
    *,
    daily_mean: float,
    on_hand: float,
    on_order: float,
    inventory_position: float,
    lead_time_days: float,
    safety_stock: float,
    reorder_point: float,
    dos_on_hand: float | None,
    watch_buffer_days: float,
) -> AlertStatus:
    if daily_mean <= 0.0:
        return AlertStatus.INACTIVE
    if on_hand <= 0.0:
        return AlertStatus.STOCKOUT
    if inventory_position <= safety_stock or (
        on_order <= 0.0 and dos_on_hand is not None and dos_on_hand < lead_time_days
    ):
        return AlertStatus.CRITICAL
    if inventory_position <= reorder_point:
        return AlertStatus.REORDER
    watch_threshold = reorder_point + (watch_buffer_days * daily_mean)
    if inventory_position <= watch_threshold:
        return AlertStatus.WATCH
    return AlertStatus.OK


def build_plan(
    items: list[ItemMaster],
    observations: list[DemandObservation],
    config: PlanningConfig | None = None,
) -> PlanningReport:
    """Run full inventory planning across all SKUs in the item master."""
    cfg = config or PlanningConfig()
    cfg.validate()

    if not items:
        raise DataValidationError("Item master is empty; at least one SKU is required.")

    known_skus = [item.sku for item in items]
    series_by_sku = aggregate_demand_series(
        observations,
        known_skus,
        fill_missing_days=cfg.fill_missing_days,
    )

    days_per_period = cfg.demand_period.days_per_period
    periods_per_year = cfg.demand_period.periods_per_year

    # First pass: demand stats and annual revenue for ABC classification.
    demand_stats: dict[str, tuple[int, float, float, float, float, float, float]] = {}
    revenues_by_sku: dict[str, float] = {}

    for item in items:
        series = series_by_sku.get(item.sku, [])
        obs_count = len(series)
        p_mean = mean(series)
        p_std = sample_std(series)
        d_mean = p_mean / days_per_period
        d_std = p_std / math.sqrt(days_per_period)
        annual_demand = p_mean * periods_per_year
        annual_revenue = annual_demand * item.effective_unit_price

        demand_stats[item.sku] = (
            obs_count,
            p_mean,
            p_std,
            d_mean,
            d_std,
            annual_demand,
            annual_revenue,
        )
        revenues_by_sku[item.sku] = annual_revenue

    abc_map = classify_abc(
        revenues_by_sku,
        a_cutoff=cfg.abc_a_cutoff,
        b_cutoff=cfg.abc_b_cutoff,
    )

    plans: list[SkuPlan] = []
    unit_cost_by_sku: dict[str, float] = {}

    for item in items:
        unit_cost_by_sku[item.sku] = item.unit_cost
        (
            obs_count,
            p_mean,
            p_std,
            d_mean,
            d_std,
            annual_demand,
            annual_revenue,
        ) = demand_stats[item.sku]

        abc_class, rev_share, cum_rev_share = abc_map[item.sku]
        cv = coefficient_of_variation(p_mean, p_std)
        xyz_class = classify_xyz(cv, x_cutoff=cfg.xyz_x_cutoff, y_cutoff=cfg.xyz_y_cutoff)
        abc_xyz = f"{abc_class}{xyz_class}"

        service_level = item.service_level if item.service_level is not None else cfg.service_level
        lt_mean = d_mean * item.lead_time_days
        lt_std = compute_lead_time_demand_std(
            d_mean,
            d_std,
            item.lead_time_days,
            item.lead_time_std_days,
        )
        z_score, safety_stock = compute_safety_stock(lt_std, service_level)
        reorder_point = lt_mean + safety_stock

        order_cost = item.order_cost if item.order_cost is not None else cfg.default_order_cost
        holding_cost = _resolve_holding_cost(item, cfg)
        eoq = compute_eoq(annual_demand, order_cost, holding_cost)

        annual_ordering_cost = (annual_demand / eoq) * order_cost if eoq > 0.0 else 0.0
        annual_cycle_holding_cost = (eoq / 2.0) * holding_cost if eoq > 0.0 else 0.0
        annual_safety_holding_cost = safety_stock * holding_cost

        inventory_position = item.on_hand + item.on_order
        dos_on_hand = (item.on_hand / d_mean) if d_mean > 0.0 else None
        dos_position = (inventory_position / d_mean) if d_mean > 0.0 else None

        status = _classify_status(
            daily_mean=d_mean,
            on_hand=item.on_hand,
            on_order=item.on_order,
            inventory_position=inventory_position,
            lead_time_days=item.lead_time_days,
            safety_stock=safety_stock,
            reorder_point=reorder_point,
            dos_on_hand=dos_on_hand,
            watch_buffer_days=cfg.watch_buffer_days,
        )
        needs_reorder = d_mean > 0.0 and inventory_position <= reorder_point

        if needs_reorder:
            deficit = max(0.0, reorder_point - inventory_position)
            base_qty = max(eoq, deficit)
            rec_qty = apply_order_constraints(base_qty, item.moq, item.order_multiple)
        else:
            rec_qty = 0.0

        est_order_cost = rec_qty * item.unit_cost

        plans.append(
            SkuPlan(
                sku=item.sku,
                name=item.name,
                observations=obs_count,
                period_mean_demand=p_mean,
                period_std_demand=p_std,
                daily_mean_demand=d_mean,
                daily_std_demand=d_std,
                annual_demand=annual_demand,
                annual_revenue=annual_revenue,
                revenue_share=rev_share,
                cumulative_revenue_share=cum_rev_share,
                demand_cv=cv,
                abc_class=abc_class,
                xyz_class=xyz_class,
                abc_xyz_class=abc_xyz,
                service_level=service_level,
                z_score=z_score,
                lead_time_days=item.lead_time_days,
                lead_time_std_days=item.lead_time_std_days,
                lead_time_demand_mean=lt_mean,
                lead_time_demand_std=lt_std,
                safety_stock=safety_stock,
                reorder_point=reorder_point,
                eoq=eoq,
                annual_holding_cost_per_unit=holding_cost,
                order_cost=order_cost,
                annual_ordering_cost=annual_ordering_cost,
                annual_cycle_holding_cost=annual_cycle_holding_cost,
                annual_safety_holding_cost=annual_safety_holding_cost,
                on_hand=item.on_hand,
                on_order=item.on_order,
                inventory_position=inventory_position,
                days_of_supply_on_hand=dos_on_hand,
                days_of_supply_position=dos_position,
                status=status,
                needs_reorder=needs_reorder,
                recommended_order_qty=rec_qty,
                estimated_order_cost=est_order_cost,
            )
        )

    # Sort primarily by urgency severity, then annual revenue descending, then SKU ID.
    plans.sort(key=lambda s: (s.status.severity_rank, -s.annual_revenue, s.sku))

    matrix = build_abc_xyz_matrix(plans, unit_cost_by_sku)

    status_counts = {st: 0 for st in AlertStatus}
    for sku_plan in plans:
        status_counts[sku_plan.status] += 1

    summary = PlanSummary(
        total_skus=len(plans),
        active_skus=len(plans) - status_counts[AlertStatus.INACTIVE],
        skus_needing_reorder=sum(1 for p in plans if p.needs_reorder),
        stockout_count=status_counts[AlertStatus.STOCKOUT],
        critical_count=status_counts[AlertStatus.CRITICAL],
        reorder_count=status_counts[AlertStatus.REORDER],
        watch_count=status_counts[AlertStatus.WATCH],
        ok_count=status_counts[AlertStatus.OK],
        inactive_count=status_counts[AlertStatus.INACTIVE],
        total_annual_revenue=sum(p.annual_revenue for p in plans),
        total_safety_stock_value=sum(p.safety_stock * unit_cost_by_sku[p.sku] for p in plans),
        total_recommended_order_spend=sum(p.estimated_order_cost for p in plans),
    )

    return PlanningReport(
        config=cfg,
        summary=summary,
        skus=tuple(plans),
        matrix=matrix,
    )


def build_sensitivity(
    report: PlanningReport,
    service_levels: tuple[float, ...] = (0.90, 0.95, 0.99),
) -> tuple[SkuSensitivity, ...]:
    """Compare safety stock, ROP, and holding cost across multiple target service levels."""
    for level in service_levels:
        if not (0.0 < level < 1.0):
            raise DataValidationError(
                f"Sensitivity service level must be strictly between 0 and 1, got {level}"
            )

    rows: list[SkuSensitivity] = []
    for sku in report.skus:
        points: list[ServiceLevelPoint] = []
        for level in service_levels:
            z, ss = compute_safety_stock(sku.lead_time_demand_std, level)
            rop = sku.lead_time_demand_mean + ss
            holding = ss * sku.annual_holding_cost_per_unit
            points.append(
                ServiceLevelPoint(
                    service_level=level,
                    z_score=z,
                    safety_stock=ss,
                    reorder_point=rop,
                    annual_safety_holding_cost=holding,
                )
            )
        rows.append(
            SkuSensitivity(
                sku=sku.sku,
                name=sku.name,
                abc_xyz_class=sku.abc_xyz_class,
                lead_time_demand_mean=sku.lead_time_demand_mean,
                lead_time_demand_std=sku.lead_time_demand_std,
                points=tuple(points),
            )
        )
    return tuple(rows)
