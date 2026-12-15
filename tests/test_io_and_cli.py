"""Tests for CSV/JSONL I/O validation and end-to-end CLI subcommands."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from reorder_point.cli import EXIT_ALERT_GATE, EXIT_ERROR, EXIT_OK, main
from reorder_point.io import load_demand_history, load_item_master, write_sample_dataset
from reorder_point.models import DataValidationError


def test_load_csv_and_jsonl_roundtrip(tmp_path: Path) -> None:
    csv_items, csv_demand = write_sample_dataset(tmp_path / "csv_data", file_format="csv")
    jsonl_items, jsonl_demand = write_sample_dataset(tmp_path / "jsonl_data", file_format="jsonl")

    items_a = load_item_master(csv_items)
    items_b = load_item_master(jsonl_items)
    assert items_a == items_b
    assert len(items_a) == 6

    demand_a = load_demand_history(csv_demand)
    demand_b = load_demand_history(jsonl_demand)
    assert demand_a == demand_b
    assert len(demand_a) == 6 * 14


def test_malformed_inputs_raise_validation_error(tmp_path: Path) -> None:
    # Missing file
    with pytest.raises(DataValidationError, match="File not found"):
        load_item_master(tmp_path / "missing.csv")

    # Duplicate SKU
    dup_csv = tmp_path / "dup.csv"
    dup_csv.write_text("sku,unit_cost\nA,10\nA,12\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="Duplicate SKU"):
        load_item_master(dup_csv)

    # Negative demand quantity
    neg_csv = tmp_path / "neg.csv"
    neg_csv.write_text("sku,date,quantity\nA,2026-01-01,-5\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="must be >= 0.0"):
        load_demand_history(neg_csv)

    # Malformed JSONL
    bad_jsonl = tmp_path / "bad.jsonl"
    bad_jsonl.write_text('{"sku": "A"}\n{not valid json}\n', encoding="utf-8")
    with pytest.raises(DataValidationError, match="Malformed JSONL"):
        load_item_master(bad_jsonl)

    # Invalid per-SKU service level
    bad_sl = tmp_path / "bad_sl.csv"
    bad_sl.write_text("sku,service_level\nA,1.2\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="must be < 1.0"):
        load_item_master(bad_sl)


def test_cli_init_sample_and_plan_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample_dir = tmp_path / "sample"
    rc = main(["init-sample", "--dir", str(sample_dir), "--format", "csv"])
    assert rc == EXIT_OK
    out = capsys.readouterr().out
    assert "items.csv" in out

    items_path = sample_dir / "items.csv"
    demand_path = sample_dir / "demand.csv"

    # Markdown plan
    rc = main(["plan", "--items", str(items_path), "--demand", str(demand_path)])
    assert rc == EXIT_OK
    md_out = capsys.readouterr().out
    assert "# Inventory Reorder Plan" in md_out
    assert "SKU-101" in md_out
    assert "STOCKOUT" in md_out

    # JSON plan with --only-reorder and --fail-on-stockout
    rc = main(
        [
            "plan",
            "--items",
            str(items_path),
            "--demand",
            str(demand_path),
            "--format",
            "json",
            "--only-reorder",
            "--fail-on-stockout",
        ]
    )
    assert rc == EXIT_ALERT_GATE
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["total_skus"] == 6
    assert payload["summary"]["stockout_count"] >= 1
    assert all(sku["needs_reorder"] is True for sku in payload["skus"])

    # CSV plan written to file
    out_csv = tmp_path / "reorder_sheet.csv"
    rc = main(
        [
            "plan",
            "--items",
            str(items_path),
            "--demand",
            str(demand_path),
            "--format",
            "csv",
            "--output",
            str(out_csv),
        ]
    )
    assert rc == EXIT_OK
    rows = list(csv.DictReader(io.StringIO(out_csv.read_text(encoding="utf-8"))))
    assert len(rows) == 6
    assert {"sku", "eoq", "safety_stock", "reorder_point", "abc_xyz"} <= set(rows[0].keys())


def test_cli_alerts_abc_xyz_and_sensitivity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    items_path, demand_path = write_sample_dataset(tmp_path / "data", file_format="jsonl")

    # alerts with --fail-on-alerts
    rc = main(
        [
            "alerts",
            "--items",
            str(items_path),
            "--demand",
            str(demand_path),
            "--min-severity",
            "critical",
            "--format",
            "json",
            "--fail-on-alerts",
        ]
    )
    assert rc == EXIT_ALERT_GATE
    alert_payload = json.loads(capsys.readouterr().out)
    assert alert_payload["alert_count"] >= 1
    assert all(a["status"] in {"STOCKOUT", "CRITICAL"} for a in alert_payload["alerts"])

    # abc-xyz CSV
    rc = main(
        [
            "abc-xyz",
            "--items",
            str(items_path),
            "--demand",
            str(demand_path),
            "--format",
            "csv",
        ]
    )
    assert rc == EXIT_OK
    matrix_rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(matrix_rows) == 9
    assert [r["cell"] for r in matrix_rows] == [
        "AX",
        "AY",
        "AZ",
        "BX",
        "BY",
        "BZ",
        "CX",
        "CY",
        "CZ",
    ]

    # sensitivity JSON
    rc = main(
        [
            "sensitivity",
            "--items",
            str(items_path),
            "--demand",
            str(demand_path),
            "--levels",
            "0.90,0.95,0.99",
            "--format",
            "json",
        ]
    )
    assert rc == EXIT_OK
    sens_payload = json.loads(capsys.readouterr().out)
    assert len(sens_payload["skus"]) == 6
    assert len(sens_payload["skus"][0]["points"]) == 3


def test_cli_error_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(
        [
            "plan",
            "--items",
            str(tmp_path / "does_not_exist.csv"),
            "--demand",
            str(tmp_path / "also_missing.csv"),
        ]
    )
    assert rc == EXIT_ERROR
    err = capsys.readouterr().err
    assert "error:" in err

    items_path, demand_path = write_sample_dataset(tmp_path / "valid", file_format="csv")
    rc = main(
        [
            "plan",
            "--items",
            str(items_path),
            "--demand",
            str(demand_path),
            "--service-level",
            "1.5",
        ]
    )
    assert rc == EXIT_ERROR
    assert "service_level" in capsys.readouterr().err
