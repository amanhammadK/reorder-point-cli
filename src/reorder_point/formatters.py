"""JSON, CSV, and Markdown output formatters for inventory planning reports."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from reorder_point.models import (
    AlertStatus,
    PlanningReport,
    SkuPlan,
    SkuSensitivity,
)


def _fmt_num(val: float | None, decimals: int = 1) -> str:
    if val is None:
        return "-"
    return f"{val:,.{decimals}f}"


def _fmt_money(val: float) -> str:
    return f"${val:,.2f}"


def _fmt_pct(val: float) -> str:
    return f"{val * 100.0:.1f}%"


def _markdown_table(headers: list[str], rows: list[list[str]], right_align: set[int]) -> str:
    if not rows:
        return "_No matching rows._"
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    def render_row(cells: list[str]) -> str:
        parts: list[str] = []
        for idx, cell in enumerate(cells):
            if idx in right_align:
                parts.append(cell.rjust(widths[idx]))
            else:
                parts.append(cell.ljust(widths[idx]))
        return "| " + " | ".join(parts) + " |"

    sep_parts: list[str] = []
    for idx, width in enumerate(widths):
        if idx in right_align:
            sep_parts.append("-" * max(2, width - 1) + ":")
        else:
            sep_parts.append("-" * max(3, width))

    lines = [render_row(headers), "| " + " | ".join(sep_parts) + " |"]
    lines.extend(render_row(row) for row in rows)
    return "\n".join(lines)


def _write_csv(fieldnames: list[str], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def _round_sku_csv_row(sku: SkuPlan) -> dict[str, Any]:
    return {
        "sku": sku.sku,
        "name": sku.name,
        "status": sku.status.value,
        "abc_xyz": sku.abc_xyz_class,
        "abc": sku.abc_class,
        "xyz": sku.xyz_class,
        "daily_mean": round(sku.daily_mean_demand, 4),
        "daily_std": round(sku.daily_std_demand, 4),
        "demand_cv": "" if sku.demand_cv is None else round(sku.demand_cv, 4),
        "annual_demand": round(sku.annual_demand, 2),
        "annual_revenue": round(sku.annual_revenue, 2),
        "service_level": round(sku.service_level, 4),
        "z_score": round(sku.z_score, 4),
        "lead_time_days": round(sku.lead_time_days, 2),
        "lead_time_std_days": round(sku.lead_time_std_days, 2),
        "lead_time_demand_mean": round(sku.lead_time_demand_mean, 2),
        "lead_time_demand_std": round(sku.lead_time_demand_std, 2),
        "safety_stock": round(sku.safety_stock, 2),
        "reorder_point": round(sku.reorder_point, 2),
        "eoq": round(sku.eoq, 2),
        "on_hand": round(sku.on_hand, 2),
        "on_order": round(sku.on_order, 2),
        "inventory_position": round(sku.inventory_position, 2),
        "dos_on_hand": ""
        if sku.days_of_supply_on_hand is None
        else round(sku.days_of_supply_on_hand, 2),
        "dos_position": ""
        if sku.days_of_supply_position is None
        else round(sku.days_of_supply_position, 2),
        "needs_reorder": str(sku.needs_reorder).lower(),
        "recommended_order_qty": round(sku.recommended_order_qty, 2),
        "estimated_order_cost": round(sku.estimated_order_cost, 2),
    }


PLAN_CSV_FIELDS = [
    "sku",
    "name",
    "status",
    "abc_xyz",
    "abc",
    "xyz",
    "daily_mean",
    "daily_std",
    "demand_cv",
    "annual_demand",
    "annual_revenue",
    "service_level",
    "z_score",
    "lead_time_days",
    "lead_time_std_days",
    "lead_time_demand_mean",
    "lead_time_demand_std",
    "safety_stock",
    "reorder_point",
    "eoq",
    "on_hand",
    "on_order",
    "inventory_position",
    "dos_on_hand",
    "dos_position",
    "needs_reorder",
    "recommended_order_qty",
    "estimated_order_cost",
]


def format_plan(
    report: PlanningReport,
    fmt: str = "markdown",
    *,
    only_reorder: bool = False,
) -> str:
    """Format the full inventory plan / reorder sheet as markdown, csv, or json."""
    skus = [s for s in report.skus if (not only_reorder or s.needs_reorder)]

    if fmt == "json":
        payload = report.to_dict()
        if only_reorder:
            payload["skus"] = [s.to_dict() for s in skus]
        return json.dumps(payload, indent=2) + "\n"

    if fmt == "csv":
        rows = [_round_sku_csv_row(s) for s in skus]
        return _write_csv(PLAN_CSV_FIELDS, rows)

    # Markdown report
    s = report.summary
    lines = [
        "# Inventory Reorder Plan",
        "",
        (
            f"- **SKUs Evaluated:** {s.total_skus} "
            f"({s.active_skus} active, {s.inactive_count} inactive)"
        ),
        (
            f"- **Alerts:** {s.stockout_count} STOCKOUT, {s.critical_count} CRITICAL, "
            f"{s.reorder_count} REORDER, {s.watch_count} WATCH, {s.ok_count} OK"
        ),
        f"- **Default Service Level:** {_fmt_pct(report.config.service_level)}",
        f"- **Total Annual Revenue:** {_fmt_money(s.total_annual_revenue)}",
        f"- **Safety Stock Inventory Value:** {_fmt_money(s.total_safety_stock_value)}",
        (
            f"- **Recommended Reorder Spend ({s.skus_needing_reorder} SKUs):** "
            f"{_fmt_money(s.total_recommended_order_spend)}"
        ),
        "",
        "## Reorder Sheet",
        "",
    ]

    headers = [
        "SKU",
        "Class",
        "Status",
        "Mean/d",
        "Std/d",
        "LT(d)",
        "SS",
        "ROP",
        "EOQ",
        "OnHand",
        "Pos",
        "DOS(d)",
        "OrderQty",
        "EstSpend",
    ]
    rows_md: list[list[str]] = []
    for sku in skus:
        rows_md.append(
            [
                sku.sku,
                sku.abc_xyz_class,
                sku.status.value,
                _fmt_num(sku.daily_mean_demand, 2),
                _fmt_num(sku.daily_std_demand, 2),
                _fmt_num(sku.lead_time_days, 1),
                _fmt_num(sku.safety_stock, 1),
                _fmt_num(sku.reorder_point, 1),
                _fmt_num(sku.eoq, 1),
                _fmt_num(sku.on_hand, 0),
                _fmt_num(sku.inventory_position, 0),
                _fmt_num(sku.days_of_supply_on_hand, 1),
                _fmt_num(sku.recommended_order_qty, 0),
                _fmt_money(sku.estimated_order_cost),
            ]
        )

    lines.append(_markdown_table(headers, rows_md, right_align=set(range(3, len(headers)))))
    return "\n".join(lines) + "\n"


def format_alerts(
    report: PlanningReport,
    fmt: str = "markdown",
    *,
    min_severity: AlertStatus = AlertStatus.REORDER,
) -> str:
    """Format stockout and reorder alerts at or above ``min_severity``."""
    max_rank = min_severity.severity_rank
    alerts = [s for s in report.skus if s.status.severity_rank <= max_rank]

    if fmt == "json":
        payload = {
            "min_severity": min_severity.value,
            "alert_count": len(alerts),
            "total_recommended_order_spend": sum(a.estimated_order_cost for a in alerts),
            "alerts": [
                {
                    "sku": a.sku,
                    "name": a.name,
                    "status": a.status.value,
                    "abc_xyz_class": a.abc_xyz_class,
                    "on_hand": a.on_hand,
                    "on_order": a.on_order,
                    "inventory_position": a.inventory_position,
                    "safety_stock": a.safety_stock,
                    "reorder_point": a.reorder_point,
                    "rop_deficit": max(0.0, a.reorder_point - a.inventory_position),
                    "days_of_supply_on_hand": a.days_of_supply_on_hand,
                    "lead_time_days": a.lead_time_days,
                    "recommended_order_qty": a.recommended_order_qty,
                    "estimated_order_cost": a.estimated_order_cost,
                }
                for a in alerts
            ],
        }
        return json.dumps(payload, indent=2) + "\n"

    if fmt == "csv":
        fieldnames = [
            "sku",
            "name",
            "status",
            "abc_xyz",
            "on_hand",
            "on_order",
            "inventory_position",
            "safety_stock",
            "reorder_point",
            "rop_deficit",
            "dos_on_hand",
            "lead_time_days",
            "recommended_order_qty",
            "estimated_order_cost",
        ]
        rows = [
            {
                "sku": a.sku,
                "name": a.name,
                "status": a.status.value,
                "abc_xyz": a.abc_xyz_class,
                "on_hand": round(a.on_hand, 2),
                "on_order": round(a.on_order, 2),
                "inventory_position": round(a.inventory_position, 2),
                "safety_stock": round(a.safety_stock, 2),
                "reorder_point": round(a.reorder_point, 2),
                "rop_deficit": round(max(0.0, a.reorder_point - a.inventory_position), 2),
                "dos_on_hand": ""
                if a.days_of_supply_on_hand is None
                else round(a.days_of_supply_on_hand, 2),
                "lead_time_days": round(a.lead_time_days, 2),
                "recommended_order_qty": round(a.recommended_order_qty, 2),
                "estimated_order_cost": round(a.estimated_order_cost, 2),
            }
            for a in alerts
        ]
        return _write_csv(fieldnames, rows)

    lines = [
        f"# Stockout & Reorder Alerts (Severity >= {min_severity.value})",
        "",
        f"- **Triggered SKUs:** {len(alerts)} / {report.summary.total_skus}",
        (
            f"- **Estimated Replenishment Spend:** "
            f"{_fmt_money(sum(a.estimated_order_cost for a in alerts))}"
        ),
        "",
    ]
    headers = [
        "SKU",
        "Status",
        "Class",
        "OnHand",
        "OnOrder",
        "ROP",
        "Deficit",
        "DOS(d)",
        "LT(d)",
        "OrderQty",
        "EstSpend",
    ]
    rows_md = [
        [
            a.sku,
            a.status.value,
            a.abc_xyz_class,
            _fmt_num(a.on_hand, 0),
            _fmt_num(a.on_order, 0),
            _fmt_num(a.reorder_point, 1),
            _fmt_num(max(0.0, a.reorder_point - a.inventory_position), 1),
            _fmt_num(a.days_of_supply_on_hand, 1),
            _fmt_num(a.lead_time_days, 1),
            _fmt_num(a.recommended_order_qty, 0),
            _fmt_money(a.estimated_order_cost),
        ]
        for a in alerts
    ]
    lines.append(_markdown_table(headers, rows_md, right_align=set(range(3, len(headers)))))
    return "\n".join(lines) + "\n"


def format_abc_xyz(report: PlanningReport, fmt: str = "markdown") -> str:
    """Format the 9-box ABC x XYZ matrix and per-SKU classification."""
    if fmt == "json":
        payload = {
            "cutoffs": {
                "abc_a": report.config.abc_a_cutoff,
                "abc_b": report.config.abc_b_cutoff,
                "xyz_x": report.config.xyz_x_cutoff,
                "xyz_y": report.config.xyz_y_cutoff,
            },
            "matrix": [cell.to_dict() for cell in report.matrix],
            "skus": [
                {
                    "sku": s.sku,
                    "name": s.name,
                    "abc_class": s.abc_class,
                    "xyz_class": s.xyz_class,
                    "abc_xyz_class": s.abc_xyz_class,
                    "annual_revenue": s.annual_revenue,
                    "revenue_share": s.revenue_share,
                    "cumulative_revenue_share": s.cumulative_revenue_share,
                    "demand_cv": s.demand_cv,
                }
                for s in sorted(report.skus, key=lambda x: (-x.annual_revenue, x.sku))
            ],
        }
        return json.dumps(payload, indent=2) + "\n"

    if fmt == "csv":
        fieldnames = [
            "cell",
            "abc",
            "xyz",
            "sku_count",
            "annual_revenue",
            "revenue_share",
            "safety_stock_value",
            "policy_hint",
        ]
        rows = [
            {
                "cell": cell.code,
                "abc": cell.abc_class,
                "xyz": cell.xyz_class,
                "sku_count": cell.sku_count,
                "annual_revenue": round(cell.annual_revenue, 2),
                "revenue_share": round(cell.revenue_share, 4),
                "safety_stock_value": round(cell.safety_stock_value, 2),
                "policy_hint": cell.policy_hint,
            }
            for cell in report.matrix
        ]
        return _write_csv(fieldnames, rows)

    lines = [
        "# ABC x XYZ 9-Box SKU Classification",
        "",
        (
            f"- **ABC Cutoffs (Cumulative Revenue):** "
            f"A <= {_fmt_pct(report.config.abc_a_cutoff)}, "
            f"B <= {_fmt_pct(report.config.abc_b_cutoff)}, "
            f"C > {_fmt_pct(report.config.abc_b_cutoff)}"
        ),
        (
            f"- **XYZ Cutoffs (Demand CV):** X <= {report.config.xyz_x_cutoff:.2f}, "
            f"Y <= {report.config.xyz_y_cutoff:.2f}, Z > {report.config.xyz_y_cutoff:.2f}"
        ),
        "",
        "## 9-Box Matrix Summary",
        "",
    ]

    matrix_headers = ["Cell", "SKUs", "Annual Revenue", "Rev Share", "SS Value", "Policy Guidance"]
    matrix_rows = [
        [
            cell.code,
            str(cell.sku_count),
            _fmt_money(cell.annual_revenue),
            _fmt_pct(cell.revenue_share),
            _fmt_money(cell.safety_stock_value),
            cell.policy_hint,
        ]
        for cell in report.matrix
    ]
    lines.append(_markdown_table(matrix_headers, matrix_rows, right_align={1, 2, 3, 4}))

    lines.extend(["", "## SKU Breakdown (Sorted by Revenue)", ""])
    sku_headers = ["SKU", "Name", "Class", "Annual Revenue", "Rev Share", "Cum Share", "Demand CV"]
    sku_rows = [
        [
            s.sku,
            s.name or "-",
            s.abc_xyz_class,
            _fmt_money(s.annual_revenue),
            _fmt_pct(s.revenue_share),
            _fmt_pct(s.cumulative_revenue_share),
            _fmt_num(s.demand_cv, 3),
        ]
        for s in sorted(report.skus, key=lambda x: (-x.annual_revenue, x.sku))
    ]
    lines.append(_markdown_table(sku_headers, sku_rows, right_align={3, 4, 5, 6}))
    return "\n".join(lines) + "\n"


def format_sensitivity(
    sensitivities: tuple[SkuSensitivity, ...],
    fmt: str = "markdown",
) -> str:
    """Format multi-service-level safety stock and ROP comparison."""
    if fmt == "json":
        payload = {"skus": [s.to_dict() for s in sensitivities]}
        return json.dumps(payload, indent=2) + "\n"

    if fmt == "csv":
        fieldnames = [
            "sku",
            "name",
            "abc_xyz",
            "service_level",
            "z_score",
            "safety_stock",
            "reorder_point",
            "annual_safety_holding_cost",
        ]
        rows: list[dict[str, Any]] = []
        for s in sensitivities:
            for pt in s.points:
                rows.append(
                    {
                        "sku": s.sku,
                        "name": s.name,
                        "abc_xyz": s.abc_xyz_class,
                        "service_level": round(pt.service_level, 4),
                        "z_score": round(pt.z_score, 4),
                        "safety_stock": round(pt.safety_stock, 2),
                        "reorder_point": round(pt.reorder_point, 2),
                        "annual_safety_holding_cost": round(pt.annual_safety_holding_cost, 2),
                    }
                )
        return _write_csv(fieldnames, rows)

    lines = ["# Service-Level Safety Stock & ROP Sensitivity", ""]
    headers = ["SKU", "Class", "Service Level", "z-Score", "Safety Stock", "ROP", "Annual SS Hold"]
    rows_md: list[list[str]] = []
    for s in sensitivities:
        for pt in s.points:
            rows_md.append(
                [
                    s.sku,
                    s.abc_xyz_class,
                    _fmt_pct(pt.service_level),
                    _fmt_num(pt.z_score, 3),
                    _fmt_num(pt.safety_stock, 1),
                    _fmt_num(pt.reorder_point, 1),
                    _fmt_money(pt.annual_safety_holding_cost),
                ]
            )
    lines.append(_markdown_table(headers, rows_md, right_align={2, 3, 4, 5, 6}))
    return "\n".join(lines) + "\n"
