"""Domain models and enumerations for inventory planning."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class DataValidationError(ValueError):
    """Raised when input item-master or demand-history records are invalid."""


class DemandPeriod(str, Enum):
    """Granularity of demand history observations."""

    DAY = "day"
    WEEK = "week"
    MONTH = "month"

    @property
    def days_per_period(self) -> float:
        if self is DemandPeriod.DAY:
            return 1.0
        if self is DemandPeriod.WEEK:
            return 7.0
        return 365.0 / 12.0

    @property
    def periods_per_year(self) -> float:
        if self is DemandPeriod.DAY:
            return 365.0
        if self is DemandPeriod.WEEK:
            return 52.0
        return 12.0


class AlertStatus(str, Enum):
    """Operational replenishment urgency level for a SKU."""

    STOCKOUT = "STOCKOUT"
    CRITICAL = "CRITICAL"
    REORDER = "REORDER"
    WATCH = "WATCH"
    OK = "OK"
    INACTIVE = "INACTIVE"

    @property
    def severity_rank(self) -> int:
        ranks = {
            AlertStatus.STOCKOUT: 0,
            AlertStatus.CRITICAL: 1,
            AlertStatus.REORDER: 2,
            AlertStatus.WATCH: 3,
            AlertStatus.OK: 4,
            AlertStatus.INACTIVE: 5,
        }
        return ranks[self]


@dataclass(frozen=True)
class ItemMaster:
    """Static and current-state attributes for a single SKU."""

    sku: str
    name: str = ""
    unit_cost: float = 0.0
    unit_price: float | None = None
    order_cost: float | None = None
    holding_cost: float | None = None
    holding_cost_rate: float | None = None
    lead_time_days: float = 7.0
    lead_time_std_days: float = 0.0
    on_hand: float = 0.0
    on_order: float = 0.0
    service_level: float | None = None
    moq: float = 0.0
    order_multiple: float = 0.0

    @property
    def effective_unit_price(self) -> float:
        """Unit price used for ABC revenue classification (falls back to unit cost)."""
        return self.unit_price if self.unit_price is not None else self.unit_cost


@dataclass(frozen=True)
class DemandObservation:
    """Single demand history record for a SKU and date/period."""

    sku: str
    period: str
    quantity: float


@dataclass(frozen=True)
class PlanningConfig:
    """Global configuration parameters for an inventory planning run."""

    service_level: float = 0.95
    default_order_cost: float = 50.0
    default_holding_rate: float = 0.25
    demand_period: DemandPeriod = DemandPeriod.DAY
    fill_missing_days: bool = False
    watch_buffer_days: float = 3.0
    abc_a_cutoff: float = 0.80
    abc_b_cutoff: float = 0.95
    xyz_x_cutoff: float = 0.50
    xyz_y_cutoff: float = 1.00

    def validate(self) -> None:
        if not (0.0 < self.service_level < 1.0):
            raise DataValidationError(
                f"service_level must be strictly between 0 and 1, got {self.service_level}"
            )
        if self.default_order_cost < 0.0:
            raise DataValidationError(
                f"default_order_cost must be >= 0, got {self.default_order_cost}"
            )
        if self.default_holding_rate <= 0.0:
            raise DataValidationError(
                f"default_holding_rate must be > 0, got {self.default_holding_rate}"
            )
        if self.watch_buffer_days < 0.0:
            raise DataValidationError(
                f"watch_buffer_days must be >= 0, got {self.watch_buffer_days}"
            )
        if not (0.0 < self.abc_a_cutoff < self.abc_b_cutoff <= 1.0):
            raise DataValidationError(
                "abc cutoffs must satisfy 0 < A < B <= 1, "
                f"got ({self.abc_a_cutoff}, {self.abc_b_cutoff})"
            )
        if not (0.0 < self.xyz_x_cutoff < self.xyz_y_cutoff):
            raise DataValidationError(
                "xyz cutoffs must satisfy 0 < X < Y, "
                f"got ({self.xyz_x_cutoff}, {self.xyz_y_cutoff})"
            )


@dataclass(frozen=True)
class SkuPlan:
    """Computed inventory planning metrics and classification for a single SKU."""

    sku: str
    name: str
    observations: int
    period_mean_demand: float
    period_std_demand: float
    daily_mean_demand: float
    daily_std_demand: float
    annual_demand: float
    annual_revenue: float
    revenue_share: float
    cumulative_revenue_share: float
    demand_cv: float | None
    abc_class: str
    xyz_class: str
    abc_xyz_class: str
    service_level: float
    z_score: float
    lead_time_days: float
    lead_time_std_days: float
    lead_time_demand_mean: float
    lead_time_demand_std: float
    safety_stock: float
    reorder_point: float
    eoq: float
    annual_holding_cost_per_unit: float
    order_cost: float
    annual_ordering_cost: float
    annual_cycle_holding_cost: float
    annual_safety_holding_cost: float
    on_hand: float
    on_order: float
    inventory_position: float
    days_of_supply_on_hand: float | None
    days_of_supply_position: float | None
    status: AlertStatus
    needs_reorder: bool
    recommended_order_qty: float
    estimated_order_cost: float

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data


@dataclass(frozen=True)
class MatrixCell:
    """Summary cell in the 3x3 ABC x XYZ classification matrix."""

    abc_class: str
    xyz_class: str
    code: str
    sku_count: int
    annual_revenue: float
    revenue_share: float
    safety_stock_value: float
    policy_hint: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PlanSummary:
    """Aggregate summary across all planned SKUs."""

    total_skus: int
    active_skus: int
    skus_needing_reorder: int
    stockout_count: int
    critical_count: int
    reorder_count: int
    watch_count: int
    ok_count: int
    inactive_count: int
    total_annual_revenue: float
    total_safety_stock_value: float
    total_recommended_order_spend: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PlanningReport:
    """Complete output of an inventory planning run."""

    config: PlanningConfig
    summary: PlanSummary
    skus: tuple[SkuPlan, ...]
    matrix: tuple[MatrixCell, ...]

    def to_dict(self) -> dict[str, Any]:
        cfg = asdict(self.config)
        cfg["demand_period"] = self.config.demand_period.value
        return {
            "config": cfg,
            "summary": self.summary.to_dict(),
            "matrix": [cell.to_dict() for cell in self.matrix],
            "skus": [sku.to_dict() for sku in self.skus],
        }


@dataclass(frozen=True)
class ServiceLevelPoint:
    """Safety stock, ROP, and holding cost for a single service level."""

    service_level: float
    z_score: float
    safety_stock: float
    reorder_point: float
    annual_safety_holding_cost: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SkuSensitivity:
    """Service-level sensitivity sweep for a single SKU."""

    sku: str
    name: str
    abc_xyz_class: str
    lead_time_demand_mean: float
    lead_time_demand_std: float
    points: tuple[ServiceLevelPoint, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sku": self.sku,
            "name": self.name,
            "abc_xyz_class": self.abc_xyz_class,
            "lead_time_demand_mean": self.lead_time_demand_mean,
            "lead_time_demand_std": self.lead_time_demand_std,
            "points": [p.to_dict() for p in self.points],
        }
