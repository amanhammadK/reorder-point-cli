"""Command-line interface for reorder-point-cli."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from reorder_point import __version__
from reorder_point.engine import build_plan, build_sensitivity
from reorder_point.formatters import (
    format_abc_xyz,
    format_alerts,
    format_plan,
    format_sensitivity,
)
from reorder_point.io import load_demand_history, load_item_master, write_sample_dataset
from reorder_point.models import (
    AlertStatus,
    DataValidationError,
    DemandPeriod,
    PlanningConfig,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_ALERT_GATE = 3


def _parse_float_pair(raw: str, name: str) -> tuple[float, float]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) != 2:
        raise DataValidationError(f"{name} must be two comma-separated numbers, got {raw!r}")
    try:
        return float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise DataValidationError(f"Invalid numeric values for {name}: {raw!r}") from exc


def _parse_float_list(raw: str, name: str) -> tuple[float, ...]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        raise DataValidationError(f"{name} must contain at least one number")
    try:
        return tuple(float(p) for p in parts)
    except ValueError as exc:
        raise DataValidationError(f"Invalid numeric values for {name}: {raw!r}") from exc


def _add_common_input_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--items",
        required=True,
        help="Path to SKU item-master file (CSV or JSONL).",
    )
    parser.add_argument(
        "--demand",
        required=True,
        help="Path to SKU demand-history file (CSV or JSONL).",
    )
    parser.add_argument(
        "--service-level",
        type=float,
        default=0.95,
        help="Default target cycle service level in (0, 1), e.g. 0.90, 0.95, 0.99 (default: 0.95).",
    )
    parser.add_argument(
        "--order-cost",
        type=float,
        default=50.0,
        help="Default fixed cost per purchase order when omitted in item master (default: 50.0).",
    )
    parser.add_argument(
        "--holding-rate",
        type=float,
        default=0.25,
        help="Default annual holding cost rate as fraction of unit cost (default: 0.25).",
    )
    parser.add_argument(
        "--demand-period",
        choices=[p.value for p in DemandPeriod],
        default=DemandPeriod.DAY.value,
        help="Granularity of demand-history rows: day, week, or month (default: day).",
    )
    parser.add_argument(
        "--fill-missing-days",
        action="store_true",
        help="Zero-fill missing ISO YYYY-MM-DD calendar dates across the full demand date range.",
    )
    parser.add_argument(
        "--watch-buffer-days",
        type=float,
        default=3.0,
        help="Days of demand above ROP that trigger a WATCH alert (default: 3.0).",
    )
    parser.add_argument(
        "--abc-thresholds",
        default="0.80,0.95",
        help="Cumulative revenue cutoffs for A and B tiers (default: 0.80,0.95).",
    )
    parser.add_argument(
        "--xyz-thresholds",
        default="0.50,1.00",
        help="Demand CV cutoffs for X and Y volatility tiers (default: 0.50,1.00).",
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "csv", "json"],
        default="markdown",
        help="Output format: markdown, csv, or json (default: markdown).",
    )
    parser.add_argument(
        "--output",
        help="Optional output file path. Writes to stdout when omitted.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reorder-point",
        description=(
            "Supply-chain inventory planning CLI computing Economic Order Quantity (EOQ), "
            "service-level safety stock, reorder points (ROP), stockout alerts, and "
            "ABC-XYZ 9-box SKU classification."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # plan
    plan_parser = subparsers.add_parser(
        "plan",
        help="Compute EOQ, safety stock, ROP, ABC-XYZ tiers, and reorder sheet.",
    )
    _add_common_input_args(plan_parser)
    plan_parser.add_argument(
        "--only-reorder",
        action="store_true",
        help="Include only SKUs that currently require replenishment.",
    )
    plan_parser.add_argument(
        "--fail-on-stockout",
        action="store_true",
        help="Exit with code 3 if any SKU is in STOCKOUT or CRITICAL status.",
    )

    # alerts
    alerts_parser = subparsers.add_parser(
        "alerts",
        help="List stockout and reorder alerts sorted by urgency.",
    )
    _add_common_input_args(alerts_parser)
    alerts_parser.add_argument(
        "--min-severity",
        choices=["watch", "reorder", "critical", "stockout"],
        default="reorder",
        help="Minimum alert severity to include (default: reorder).",
    )
    alerts_parser.add_argument(
        "--fail-on-alerts",
        action="store_true",
        help="Exit with code 3 if one or more SKUs match the alert filter.",
    )

    # abc-xyz
    abc_parser = subparsers.add_parser(
        "abc-xyz",
        help="Generate the 9-box ABC (revenue) x XYZ (volatility) SKU classification matrix.",
    )
    _add_common_input_args(abc_parser)

    # sensitivity
    sens_parser = subparsers.add_parser(
        "sensitivity",
        help="Compare safety stock, ROP, and holding cost across target service levels.",
    )
    _add_common_input_args(sens_parser)
    sens_parser.add_argument(
        "--levels",
        default="0.90,0.95,0.99",
        help="Comma-separated service levels to compare (default: 0.90,0.95,0.99).",
    )

    # init-sample
    sample_parser = subparsers.add_parser(
        "init-sample",
        help="Write a realistic sample item-master and demand-history dataset.",
    )
    sample_parser.add_argument(
        "--dir",
        default="sample_inventory",
        help="Target directory for sample files (default: sample_inventory).",
    )
    sample_parser.add_argument(
        "--format",
        choices=["csv", "jsonl"],
        default="csv",
        help="Sample file format: csv or jsonl (default: csv).",
    )

    return parser


def _build_config(args: argparse.Namespace) -> PlanningConfig:
    abc_a, abc_b = _parse_float_pair(args.abc_thresholds, "--abc-thresholds")
    xyz_x, xyz_y = _parse_float_pair(args.xyz_thresholds, "--xyz-thresholds")
    config = PlanningConfig(
        service_level=args.service_level,
        default_order_cost=args.order_cost,
        default_holding_rate=args.holding_rate,
        demand_period=DemandPeriod(args.demand_period),
        fill_missing_days=args.fill_missing_days,
        watch_buffer_days=args.watch_buffer_days,
        abc_a_cutoff=abc_a,
        abc_b_cutoff=abc_b,
        xyz_x_cutoff=xyz_x,
        xyz_y_cutoff=xyz_y,
    )
    config.validate()
    return config


def _emit_output(text: str, output_path: str | None) -> None:
    if output_path:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "init-sample":
            items_path, demand_path = write_sample_dataset(args.dir, file_format=args.format)
            sys.stdout.write(
                f"Wrote sample dataset:\n  items:  {items_path}\n  demand: {demand_path}\n"
            )
            return EXIT_OK

        config = _build_config(args)
        items = load_item_master(args.items)
        observations = load_demand_history(args.demand)
        report = build_plan(items, observations, config)

        if args.command == "plan":
            rendered = format_plan(report, args.format, only_reorder=args.only_reorder)
            _emit_output(rendered, args.output)
            if args.fail_on_stockout and (
                report.summary.stockout_count > 0 or report.summary.critical_count > 0
            ):
                return EXIT_ALERT_GATE
            return EXIT_OK

        if args.command == "alerts":
            severity = AlertStatus[args.min_severity.upper()]
            rendered = format_alerts(report, args.format, min_severity=severity)
            _emit_output(rendered, args.output)
            triggered = any(s.status.severity_rank <= severity.severity_rank for s in report.skus)
            if args.fail_on_alerts and triggered:
                return EXIT_ALERT_GATE
            return EXIT_OK

        if args.command == "abc-xyz":
            rendered = format_abc_xyz(report, args.format)
            _emit_output(rendered, args.output)
            return EXIT_OK

        if args.command == "sensitivity":
            levels = _parse_float_list(args.levels, "--levels")
            sensitivities = build_sensitivity(report, service_levels=levels)
            rendered = format_sensitivity(sensitivities, args.format)
            _emit_output(rendered, args.output)
            return EXIT_OK

        parser.error(f"Unknown command: {args.command}")
        return EXIT_ERROR

    except DataValidationError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_ERROR
    except OSError as exc:
        sys.stderr.write(f"error: I/O failure: {exc}\n")
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
