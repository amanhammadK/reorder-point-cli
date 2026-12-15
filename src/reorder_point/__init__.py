"""Pure-Python operations-research inventory planning library and CLI."""

from __future__ import annotations

__version__ = "0.1.0"

from reorder_point.classification import build_abc_xyz_matrix, classify_abc, classify_xyz
from reorder_point.engine import (
    apply_order_constraints,
    build_plan,
    build_sensitivity,
    compute_eoq,
    compute_lead_time_demand_std,
    compute_safety_stock,
)
from reorder_point.io import load_demand_history, load_item_master, write_sample_dataset
from reorder_point.models import (
    AlertStatus,
    DataValidationError,
    DemandObservation,
    DemandPeriod,
    ItemMaster,
    MatrixCell,
    PlanningConfig,
    PlanningReport,
    PlanSummary,
    ServiceLevelPoint,
    SkuPlan,
    SkuSensitivity,
)
from reorder_point.stats import coefficient_of_variation, mean, normal_cdf, normal_ppf, sample_std

__all__ = [
    "__version__",
    "AlertStatus",
    "DataValidationError",
    "DemandObservation",
    "DemandPeriod",
    "ItemMaster",
    "MatrixCell",
    "PlanSummary",
    "PlanningConfig",
    "PlanningReport",
    "ServiceLevelPoint",
    "SkuPlan",
    "SkuSensitivity",
    "apply_order_constraints",
    "build_abc_xyz_matrix",
    "build_plan",
    "build_sensitivity",
    "classify_abc",
    "classify_xyz",
    "coefficient_of_variation",
    "compute_eoq",
    "compute_lead_time_demand_std",
    "compute_safety_stock",
    "load_demand_history",
    "load_item_master",
    "mean",
    "normal_cdf",
    "normal_ppf",
    "sample_std",
    "write_sample_dataset",
]
