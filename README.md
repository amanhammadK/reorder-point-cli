# reorder-point-cli

Pure-Python operations-research CLI (`reorder-point`) and library (`reorder_point`) for supply-chain inventory planning over SKU item-master and demand-history CSV/JSONL files.

Computes sample demand statistics, Economic Order Quantity (EOQ), stochastic lead-time demand variability, exact normal-quantile safety stock for arbitrary cycle service levels (90%, 95%, 99%, or custom), reorder points (ROP), days-of-supply stockout alerts, and full ABC (annual revenue) x XYZ (demand volatility) 9-box SKU classification with Markdown, CSV, and JSON reorder sheets. Zero third-party runtime dependencies.

## Architecture and Dataflow

```text
  items.{csv,jsonl}   demand.{csv,jsonl}
         |                    |
         v                    v
   +-------------------------------+
   |      reorder_point.io         |  Schema validation, CSV/JSONL parsing,
   |                               |  optional ISO calendar zero-filling
   +---------------+---------------+
                   |
                   v
   +-------------------------------+
   |    reorder_point.stats        |  Welford sample std, CV, exact normal
   |  & reorder_point.engine       |  quantile (Acklam + Halley erfc), EOQ,
   |                               |  stochastic LT variance, SS, ROP, DOS
   +---------------+---------------+
                   |
                   v
   +-------------------------------+
   | reorder_point.classification  |  Pareto ABC revenue tiers x XYZ CV tiers
   |                               |  9-box matrix aggregation & policy hints
   +---------------+---------------+
                   |
                   v
   +-------------------------------+
   |   reorder_point.formatters    |  Markdown / CSV / JSON reorder sheets,
   |      & reorder_point.cli      |  alerts, ABC-XYZ matrix, sensitivity
   +-------------------------------+
```

## Installation

Requires Python 3.10 or newer. No external runtime packages are installed.

```bash
pip install git+https://github.com/amanhammadK/reorder-point-cli.git
```

For local development:

```bash
git clone https://github.com/amanhammadK/reorder-point-cli.git
cd reorder-point-cli
pip install -e ".[dev]"
```

## Quick Start

Generate a sample dataset and run the planner:

```bash
reorder-point init-sample --dir ./sample_inventory
reorder-point plan --items ./sample_inventory/items.csv --demand ./sample_inventory/demand.csv
```

Sample Markdown output:

```markdown
# Inventory Reorder Plan

- **SKUs Evaluated:** 6 (6 active, 0 inactive)
- **Alerts:** 1 STOCKOUT, 1 CRITICAL, 2 REORDER, 0 WATCH, 2 OK
- **Default Service Level:** 95.0%
- **Total Annual Revenue:** $2,610,010.71
- **Safety Stock Inventory Value:** $10,557.99
- **Recommended Reorder Spend (4 SKUs):** $51,630.00

## Reorder Sheet

| SKU     | Class | Status   | Mean/d | Std/d | LT(d) |   SS |   ROP |   EOQ | OnHand | Pos | DOS(d) | OrderQty |   EstSpend |
| ------- | ----- | -------- | -----: | ----: | ----: | ---: | ----: | ----: | -----: | --: | -----: | -------: | ---------: |
| SKU-102 | AX    | STOCKOUT |  11.00 |  4.64 |   7.0 | 27.1 | 104.1 | 197.3 |      0 |  40 |    0.0 |      200 | $15,000.00 |
| SKU-101 | AX    | CRITICAL |  12.00 |  1.04 |  10.0 | 30.1 | 150.1 | 152.8 |     65 |  65 |    5.4 |      160 | $28,800.00 |
| SKU-201 | BZ    | REORDER  |   5.29 |  9.81 |  12.0 | 58.5 | 122.0 | 148.5 |    110 | 110 |   20.8 |      150 |  $6,300.00 |
| SKU-302 | CZ    | REORDER  |   2.50 |  5.16 |  14.0 | 34.0 |  69.0 | 168.5 |     35 |  35 |   14.0 |      170 |  $1,530.00 |
| SKU-202 | AX    | OK       |  20.00 |  1.71 |   5.0 | 17.6 | 117.6 | 382.1 |    210 | 210 |   10.5 |        0 |      $0.00 |
| SKU-301 | BX    | OK       |  35.00 |  1.71 |   4.0 |  5.6 | 145.6 | 753.5 |    420 | 420 |   12.0 |        0 |      $0.00 |
```

Export only SKUs requiring replenishment as CSV, inspect the 9-box ABC-XYZ matrix, or run a 90%/95%/99% service-level sensitivity sweep:

```bash
reorder-point plan --items items.csv --demand demand.csv --only-reorder --format csv --output po_sheet.csv
reorder-point alerts --items items.csv --demand demand.csv --min-severity critical --fail-on-alerts
reorder-point abc-xyz --items items.csv --demand demand.csv --format markdown
reorder-point sensitivity --items items.csv --demand demand.csv --levels 0.90,0.95,0.99 --format json
```

## Operations-Research Formulas

- **Economic Order Quantity (EOQ):** `EOQ = sqrt((2 * D * S) / H)`, where `D` is annualized demand, `S` is fixed ordering cost per PO, and `H` is annual holding cost per unit (`holding_cost` if provided, otherwise `unit_cost * holding_cost_rate`).
- **Lead-Time Demand Mean and Variability:** `mu_LT = mu_d * mu_L` and `sigma_LT = sqrt(mu_L * sigma_d^2 + mu_d^2 * sigma_L^2)`, combining both daily demand variance and supplier lead-time variance under independence. When `sigma_L = 0`, this reduces to `sigma_d * sqrt(mu_L)`.
- **Safety Stock and Reorder Point:** `SS = max(0, Phi^-1(alpha) * sigma_LT)` and `ROP = mu_LT + SS`, where `Phi^-1(alpha)` is computed via Acklam's rational approximation refined with a Halley iteration against `math.erfc` (full IEEE-754 double precision).
- **Order Quantity and Constraints:** When inventory position (`on_hand + on_order`) is at or below `ROP`, raw order quantity is `max(EOQ, ROP - inventory_position)`, raised to at least `moq` and rounded up to `order_multiple` (or integer ceiling if no multiple is configured).
- **ABC x XYZ Classification:** ABC tiers partition cumulative annual revenue (`annual_demand * unit_price`, falling back to `unit_cost`) using configurable cutoffs (default `A <= 80%`, `B <= 95%`, `C > 95%`). XYZ tiers partition demand coefficient of variation `CV = std / mean` (default `X <= 0.50`, `Y <= 1.00`, `Z > 1.00`).
- **Stockout and Replenishment Alerts:**
  - `STOCKOUT`: `on_hand <= 0` for an active SKU.
  - `CRITICAL`: `inventory_position <= safety_stock`, or no open PO (`on_order == 0`) with on-hand days of supply below `lead_time_days`.
  - `REORDER`: `inventory_position <= reorder_point`.
  - `WATCH`: `inventory_position <= reorder_point + watch_buffer_days * daily_mean`.
  - `OK`: inventory position comfortably above the watch threshold.
  - `INACTIVE`: zero observed demand.

## Input File Schemas

Both `--items` and `--demand` accept `.csv` and `.jsonl`/`.ndjson` files (auto-detected).

**Item Master (`--items`):**

| Column / Key | Required | Default | Description |
| --- | --- | --- | --- |
| `sku` (aliases: `item_id`, `id`) | Yes | - | Unique SKU identifier |
| `name` (alias: `description`) | No | `""` | Human-readable item name |
| `unit_cost` (alias: `cost`) | No | `0.0` | Unit purchase cost |
| `unit_price` (alias: `price`) | No | `unit_cost` | Selling price used for ABC revenue |
| `order_cost` (aliases: `ordering_cost`, `setup_cost`) | No | `--order-cost` | Fixed cost per purchase order |
| `holding_cost` (alias: `annual_holding_cost`) | No | `unit_cost * rate` | Explicit annual holding cost per unit |
| `holding_cost_rate` (aliases: `holding_rate`, `carrying_rate`) | No | `--holding-rate` | Annual carrying cost fraction of unit cost |
| `lead_time_days` (alias: `lead_time`) | No | `7.0` | Mean replenishment lead time in days |
| `lead_time_std_days` (alias: `lead_time_std`) | No | `0.0` | Lead-time standard deviation in days |
| `on_hand` (aliases: `stock_on_hand`, `inventory`) | No | `0.0` | Current physical inventory on hand |
| `on_order` (aliases: `in_transit`, `open_po`) | No | `0.0` | Open purchase-order quantity in transit |
| `service_level` (alias: `target_service_level`) | No | `--service-level` | Per-SKU cycle service level override in `(0, 1)` |
| `moq` (alias: `min_order_qty`) | No | `0.0` | Minimum order quantity |
| `order_multiple` (aliases: `pack_size`, `case_pack`) | No | `0.0` | Case-pack rounding increment |

**Demand History (`--demand`):**

| Column / Key | Required | Description |
| --- | --- | --- |
| `sku` (aliases: `item_id`, `id`) | Yes | SKU identifier matching item master |
| `date` (aliases: `period`, `day`) | Yes | Period label or ISO `YYYY-MM-DD` date (duplicate `(sku, period)` rows are summed) |
| `quantity` (aliases: `demand`, `units`, `qty`) | Yes | Non-negative units demanded in that period |

## CLI Reference

| Subcommand | Description | Key Flags |
| --- | --- | --- |
| `plan` | Compute full EOQ, safety stock, ROP, ABC-XYZ, and reorder sheet | `--items`, `--demand`, `--service-level`, `--order-cost`, `--holding-rate`, `--demand-period {day,week,month}`, `--fill-missing-days`, `--only-reorder`, `--fail-on-stockout`, `--format {markdown,csv,json}`, `--output` |
| `alerts` | Filter and rank stockout and reorder alerts by urgency | `--items`, `--demand`, `--min-severity {watch,reorder,critical,stockout}`, `--fail-on-alerts`, `--format`, `--output` |
| `abc-xyz` | Render the 9-box ABC x XYZ matrix and sorted SKU breakdown | `--items`, `--demand`, `--abc-thresholds A,B`, `--xyz-thresholds X,Y`, `--format`, `--output` |
| `sensitivity` | Compare safety stock, ROP, and holding cost across service levels | `--items`, `--demand`, `--levels 0.90,0.95,0.99`, `--format`, `--output` |
| `init-sample` | Write a sample item-master and demand-history dataset | `--dir PATH`, `--format {csv,jsonl}` |

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Command succeeded |
| `1` | Input validation or file I/O error |
| `2` | Invalid CLI arguments |
| `3` | Operational alert gate triggered (`--fail-on-stockout` or `--fail-on-alerts`) |

## Development and Testing

```bash
ruff format --check src tests
ruff check src tests
pytest -q
python -m reorder_point --help
```

## License

MIT License. See [LICENSE](LICENSE).
