"""CSV and JSONL loaders for item-master and demand-history files."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from reorder_point.models import DataValidationError, DemandObservation, ItemMaster


def _detect_format(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".jsonl", ".ndjson"}:
        return "jsonl"
    if suffix == ".csv":
        return "csv"
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                return "jsonl" if stripped.startswith("{") else "csv"
    return "csv"


def _read_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise DataValidationError(f"File not found: {path}")
    if not path.is_file():
        raise DataValidationError(f"Path is not a file: {path}")

    fmt = _detect_format(path)
    records: list[dict[str, Any]] = []

    if fmt == "jsonl":
        with path.open("r", encoding="utf-8-sig") as handle:
            for lineno, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise DataValidationError(
                        f"Malformed JSONL at {path}:{lineno}: {exc.msg}"
                    ) from exc
                if not isinstance(obj, dict):
                    raise DataValidationError(
                        f"Expected JSON object at {path}:{lineno}, got {type(obj).__name__}"
                    )
                records.append({str(k).strip().lower(): v for k, v in obj.items()})
    else:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise DataValidationError(f"Empty CSV or missing header row in {path}")
            for row in reader:
                if all(v is None or str(v).strip() == "" for v in row.values()):
                    continue
                normalized = {
                    str(k).strip().lower(): (v.strip() if isinstance(v, str) else v)
                    for k, v in row.items()
                    if k is not None
                }
                records.append(normalized)

    return records


def _parse_optional_float(
    row: dict[str, Any],
    keys: tuple[str, ...],
    *,
    context: str,
    min_value: float | None = None,
    strictly_greater_than: float | None = None,
    max_value: float | None = None,
    strictly_less_than: float | None = None,
) -> float | None:
    raw: Any = None
    matched_key = keys[0]
    for key in keys:
        if key in row and row[key] not in (None, ""):
            raw = row[key]
            matched_key = key
            break
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise DataValidationError(
            f"Invalid numeric value for '{matched_key}' in {context}: {raw!r}"
        ) from exc

    if value != value or value in (float("inf"), float("-inf")):
        raise DataValidationError(f"Non-finite value for '{matched_key}' in {context}: {raw!r}")
    if min_value is not None and value < min_value:
        raise DataValidationError(
            f"Field '{matched_key}' must be >= {min_value} in {context}, got {value}"
        )
    if strictly_greater_than is not None and value <= strictly_greater_than:
        raise DataValidationError(
            f"Field '{matched_key}' must be > {strictly_greater_than} in {context}, got {value}"
        )
    if max_value is not None and value > max_value:
        raise DataValidationError(
            f"Field '{matched_key}' must be <= {max_value} in {context}, got {value}"
        )
    if strictly_less_than is not None and value >= strictly_less_than:
        raise DataValidationError(
            f"Field '{matched_key}' must be < {strictly_less_than} in {context}, got {value}"
        )
    return value


def load_item_master(path: str | Path) -> list[ItemMaster]:
    """Load and validate SKU item-master records from CSV or JSONL."""
    file_path = Path(path)
    records = _read_records(file_path)
    if not records:
        raise DataValidationError(f"Item master file contains no records: {file_path}")

    items: list[ItemMaster] = []
    seen_skus: set[str] = set()

    for idx, row in enumerate(records, start=1):
        context = f"{file_path.name} record #{idx}"
        raw_sku = row.get("sku") or row.get("item_id") or row.get("id")
        sku = str(raw_sku).strip() if raw_sku is not None else ""
        if not sku:
            raise DataValidationError(f"Missing required 'sku' in {context}")
        if sku in seen_skus:
            raise DataValidationError(f"Duplicate SKU {sku!r} in {context}")
        seen_skus.add(sku)

        name = str(row.get("name") or row.get("description") or "").strip()
        unit_cost = (
            _parse_optional_float(row, ("unit_cost", "cost"), context=context, min_value=0.0) or 0.0
        )
        unit_price = _parse_optional_float(
            row, ("unit_price", "price"), context=context, min_value=0.0
        )
        order_cost = _parse_optional_float(
            row, ("order_cost", "ordering_cost", "setup_cost"), context=context, min_value=0.0
        )
        holding_cost = _parse_optional_float(
            row, ("holding_cost", "annual_holding_cost"), context=context, min_value=0.0
        )
        holding_cost_rate = _parse_optional_float(
            row,
            ("holding_cost_rate", "holding_rate", "carrying_rate"),
            context=context,
            strictly_greater_than=0.0,
        )
        lead_time_days = _parse_optional_float(
            row, ("lead_time_days", "lead_time"), context=context, min_value=0.0
        )
        lead_time_std_days = (
            _parse_optional_float(
                row,
                ("lead_time_std_days", "lead_time_std"),
                context=context,
                min_value=0.0,
            )
            or 0.0
        )
        on_hand = (
            _parse_optional_float(
                row, ("on_hand", "stock_on_hand", "inventory"), context=context, min_value=0.0
            )
            or 0.0
        )
        on_order = (
            _parse_optional_float(
                row, ("on_order", "in_transit", "open_po"), context=context, min_value=0.0
            )
            or 0.0
        )
        service_level = _parse_optional_float(
            row,
            ("service_level", "target_service_level"),
            context=context,
            strictly_greater_than=0.0,
            strictly_less_than=1.0,
        )
        moq = _parse_optional_float(row, ("moq", "min_order_qty"), context=context, min_value=0.0)
        order_multiple = _parse_optional_float(
            row, ("order_multiple", "pack_size", "case_pack"), context=context, min_value=0.0
        )

        items.append(
            ItemMaster(
                sku=sku,
                name=name,
                unit_cost=unit_cost,
                unit_price=unit_price,
                order_cost=order_cost,
                holding_cost=holding_cost,
                holding_cost_rate=holding_cost_rate,
                lead_time_days=7.0 if lead_time_days is None else lead_time_days,
                lead_time_std_days=lead_time_std_days,
                on_hand=on_hand,
                on_order=on_order,
                service_level=service_level,
                moq=0.0 if moq is None else moq,
                order_multiple=0.0 if order_multiple is None else order_multiple,
            )
        )

    return items


def load_demand_history(path: str | Path) -> list[DemandObservation]:
    """Load and validate demand-history records from CSV or JSONL."""
    file_path = Path(path)
    records = _read_records(file_path)
    if not records:
        raise DataValidationError(f"Demand history file contains no records: {file_path}")

    observations: list[DemandObservation] = []
    for idx, row in enumerate(records, start=1):
        context = f"{file_path.name} record #{idx}"
        raw_sku = row.get("sku") or row.get("item_id") or row.get("id")
        sku = str(raw_sku).strip() if raw_sku is not None else ""
        if not sku:
            raise DataValidationError(f"Missing required 'sku' in {context}")

        raw_period = row.get("date") or row.get("period") or row.get("day")
        period = str(raw_period).strip() if raw_period is not None else ""
        if not period:
            raise DataValidationError(f"Missing required 'date' or 'period' in {context}")

        qty = _parse_optional_float(
            row, ("quantity", "demand", "units", "qty"), context=context, min_value=0.0
        )
        if qty is None:
            raise DataValidationError(f"Missing required 'quantity' in {context}")

        observations.append(DemandObservation(sku=sku, period=period, quantity=qty))

    return observations


def aggregate_demand_series(
    observations: list[DemandObservation],
    known_skus: list[str],
    *,
    fill_missing_days: bool = False,
) -> dict[str, list[float]]:
    """Aggregate demand by (sku, period) and optionally zero-fill missing ISO dates."""
    by_sku_period: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for obs in observations:
        by_sku_period[obs.sku][obs.period] += obs.quantity

    if not fill_missing_days:
        return {
            sku: [by_sku_period[sku][period] for period in sorted(by_sku_period[sku])]
            for sku in known_skus
        }

    parsed_dates: list[date] = []
    for obs in observations:
        try:
            parsed_dates.append(date.fromisoformat(obs.period))
        except ValueError as exc:
            raise DataValidationError(
                f"--fill-missing-days requires ISO YYYY-MM-DD dates, got {obs.period!r}"
            ) from exc

    if not parsed_dates:
        return {sku: [] for sku in known_skus}

    start_day = min(parsed_dates)
    end_day = max(parsed_dates)
    span = (end_day - start_day).days + 1
    all_days = [(start_day + timedelta(days=offset)).isoformat() for offset in range(span)]

    result: dict[str, list[float]] = {}
    for sku in known_skus:
        sku_map = by_sku_period.get(sku, {})
        result[sku] = [sku_map.get(day, 0.0) for day in all_days]
    return result


def write_sample_dataset(output_dir: str | Path, *, file_format: str = "csv") -> tuple[Path, Path]:
    """Generate a realistic multi-SKU sample dataset covering all ABC-XYZ quadrants."""
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    sample_items = [
        {
            "sku": "SKU-101",
            "name": "Industrial Servo Motor",
            "unit_cost": 180.0,
            "unit_price": 320.0,
            "order_cost": 120.0,
            "holding_cost_rate": 0.25,
            "lead_time_days": 10,
            "lead_time_std_days": 1.5,
            "on_hand": 65,
            "on_order": 0,
            "moq": 20,
            "order_multiple": 10,
        },
        {
            "sku": "SKU-102",
            "name": "CNC Spindle Bearing",
            "unit_cost": 75.0,
            "unit_price": 145.0,
            "order_cost": 80.0,
            "holding_cost_rate": 0.22,
            "lead_time_days": 7,
            "lead_time_std_days": 1.0,
            "on_hand": 0,
            "on_order": 40,
            "moq": 25,
            "order_multiple": 5,
        },
        {
            "sku": "SKU-201",
            "name": "Optical Encoder Module",
            "unit_cost": 42.0,
            "unit_price": 90.0,
            "order_cost": 60.0,
            "holding_cost_rate": 0.25,
            "lead_time_days": 12,
            "lead_time_std_days": 2.0,
            "on_hand": 110,
            "on_order": 0,
            "moq": 10,
            "order_multiple": 5,
        },
        {
            "sku": "SKU-202",
            "name": "Hydraulic Seal Kit",
            "unit_cost": 18.0,
            "unit_price": 40.0,
            "order_cost": 45.0,
            "holding_cost_rate": 0.25,
            "lead_time_days": 5,
            "lead_time_std_days": 0.5,
            "on_hand": 210,
            "on_order": 0,
            "moq": 50,
            "order_multiple": 25,
        },
        {
            "sku": "SKU-301",
            "name": "M6 Titanium Fastener Pack",
            "unit_cost": 4.5,
            "unit_price": 11.0,
            "order_cost": 30.0,
            "holding_cost_rate": 0.30,
            "lead_time_days": 4,
            "lead_time_std_days": 0.0,
            "on_hand": 420,
            "on_order": 0,
            "moq": 100,
            "order_multiple": 50,
        },
        {
            "sku": "SKU-302",
            "name": "Specialty High-Temp Gasket",
            "unit_cost": 9.0,
            "unit_price": 22.0,
            "order_cost": 35.0,
            "holding_cost_rate": 0.25,
            "lead_time_days": 14,
            "lead_time_std_days": 3.0,
            "on_hand": 35,
            "on_order": 0,
            "moq": 10,
            "order_multiple": 10,
        },
    ]

    # Deterministic 14-day demand patterns spanning X (steady), Y (moderate), Z (lumpy).
    patterns: dict[str, list[int]] = {
        "SKU-101": [12, 11, 13, 12, 10, 14, 12, 11, 13, 12, 11, 13, 12, 12],
        "SKU-102": [8, 16, 4, 12, 18, 6, 10, 14, 5, 15, 9, 13, 7, 17],
        "SKU-201": [0, 0, 22, 0, 3, 0, 0, 28, 0, 0, 19, 0, 2, 0],
        "SKU-202": [20, 18, 22, 19, 21, 20, 17, 23, 20, 19, 21, 20, 18, 22],
        "SKU-301": [35, 32, 38, 34, 36, 33, 35, 37, 34, 36, 35, 33, 37, 35],
        "SKU-302": [0, 0, 0, 12, 0, 0, 0, 0, 15, 0, 0, 0, 8, 0],
    }

    start_day = date(2026, 1, 1)
    demand_rows: list[dict[str, Any]] = []
    for offset in range(14):
        day_str = (start_day + timedelta(days=offset)).isoformat()
        for sku, series in patterns.items():
            demand_rows.append({"sku": sku, "date": day_str, "quantity": series[offset]})

    if file_format == "jsonl":
        items_path = target_dir / "items.jsonl"
        demand_path = target_dir / "demand.jsonl"
        with items_path.open("w", encoding="utf-8") as handle:
            for row in sample_items:
                handle.write(json.dumps(row) + "\n")
        with demand_path.open("w", encoding="utf-8") as handle:
            for row in demand_rows:
                handle.write(json.dumps(row) + "\n")
    else:
        items_path = target_dir / "items.csv"
        demand_path = target_dir / "demand.csv"
        with items_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(sample_items[0].keys()))
            writer.writeheader()
            writer.writerows(sample_items)
        with demand_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["sku", "date", "quantity"])
            writer.writeheader()
            writer.writerows(demand_rows)

    return items_path, demand_path
