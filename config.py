"""Stock sleeve research configuration.

Does not import from ETF_Quant_Model. Vendored modules still `import config`;
ETF-shaped symbols below are stock-local stand-ins so those copies stay
byte-identical (see docs/VENDOR.md).
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Book / sleeve (Phase 0)
# ---------------------------------------------------------------------------

BENCHMARK_TICKER = "VOO"
LONG_ONLY = True
SLEEVE_CAPITAL_USD = 0  # paper sleeve sized at $0 until OOS beats VOO
TRADABLE_LISTINGS = ("US", "ADR")  # non-US listings research-only
FORECAST_HORIZON_MONTHS = 3
# Empty placeholder — universe curation is a later phase (no ETF list).
STOCK_UNIVERSE: list[str] = []

# Ken French monthly factor files for calendar month T are typically published
# early in T+1. At a month-end T decision, only factors through T-1 are known.
KEN_FRENCH_PUBLICATION_LAG_MONTHS = 1

# ---------------------------------------------------------------------------
# Kalman knobs (used by vendored dynamic_beta_estimator via getattr)
# Single-name stock defaults may differ from the ETF book; revisit later.
# ---------------------------------------------------------------------------

KALMAN_TRANSITION_VARIANCE = 1e-5
KALMAN_OBS_VARIANCE_MODE = "ridge_residual"
KALMAN_OBS_VARIANCE_FIXED = 5.0
KALMAN_OBS_VARIANCE_FLOOR = 1e-6
KALMAN_SEED_MONTHS = 24

# ---------------------------------------------------------------------------
# Walk-forward periods
# ---------------------------------------------------------------------------

BACKTEST_PERIODS = {
    "LIVE_LABELS": {
        "start": "2026-11-20",
        "end": None,
        "rebalance_step_months": 3,
        "tune": False,
        "label": "Live / locked labels window — knobs frozen; do not tune",
    },
}

# ---------------------------------------------------------------------------
# Stand-ins for symbols vendored ETF modules read from config
# (placeholder values; which module needs each symbol is noted)
# ---------------------------------------------------------------------------

# Placeholder: empty ETF population. Needed by modules.point_in_time
# (backtest_tickers / category helpers). Prefer STOCK_UNIVERSE in this repo.
ETF_POPULATION: list[str] = []

# Placeholder: no ETF category map. Needed by modules.point_in_time
# (category_for_ticker) and modules.dynamic_beta_estimator (factors_for_ticker
# when FIXED_INCOME_FACTORS is on).
ETF_CATEGORY_BY_TICKER: dict[str, str] = {}

# Placeholder: equity factor set for Ridge+Kalman. Needed by
# modules.dynamic_beta_estimator (import-time state columns + regressions).
TARGET_FACTORS = ["Mkt_RF", "SMB", "HML", "RMW", "CMA", "WML"]

# Placeholder: Kalman state column names per factor. Needed by
# modules.dynamic_beta_estimator (state_columns_for_factors).
FACTOR_STATE_COLUMNS = {
    "Mkt_RF": "beta_mkt",
    "SMB": "beta_smb",
    "HML": "beta_hml",
    "RMW": "beta_rmw",
    "CMA": "beta_cma",
    "WML": "beta_wml",
    "TERM": "beta_term",
    "DEF": "beta_def",
}

# Placeholder: factor stale threshold (months). Needed by
# modules.point_in_time (warn_stale_factors / data_staleness_records).
FACTOR_STALE_AFTER_MONTHS = 2

# Placeholder: macro stale threshold (months). Needed by
# modules.point_in_time (data_staleness_records).
MACRO_STALE_AFTER_MONTHS = 1

# Placeholder: empty FRED id → column map. Needed by modules.point_in_time
# (macro vintage / feature helpers). Populate in a later data phase.
MACRO_FRED_SERIES: dict[str, str] = {}

# Placeholder: empty pct-change column list. Needed by modules.point_in_time
# (_vintage_feature_frame).
MACRO_PCT_CHANGE_COLS: list[str] = []

# Placeholder: empty vintage series ids. Needed by modules.point_in_time
# (macro_asof callers).
MACRO_VINTAGE_SERIES: tuple[str, ...] = ()

# Placeholder: keep fixed-income factor path off for stocks. Needed by
# modules.dynamic_beta_estimator (factors_for_ticker via getattr).
FIXED_INCOME_FACTORS = False

# Placeholder: category label unused while FIXED_INCOME_FACTORS is False.
# Needed by modules.dynamic_beta_estimator (factors_for_ticker via getattr).
FIXED_INCOME_CATEGORY = "Fixed Income & Credit"

# Placeholder: bond factor names unused while FIXED_INCOME_FACTORS is False.
# Needed by modules.dynamic_beta_estimator (factors_for_ticker via getattr).
BOND_FACTORS = ["Mkt_RF", "TERM", "DEF"]
