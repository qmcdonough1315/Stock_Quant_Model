"""Stock sleeve research configuration.

Does not import from ETF_Quant_Model. Vendored modules still `import config`;
ETF-shaped symbols below are stock-local stand-ins so those copies stay
byte-identical (see docs/VENDOR.md).
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Book / sleeve (Phase 0 locks — do not change)
# ---------------------------------------------------------------------------

BENCHMARK_TICKER = "VOO"
LONG_ONLY = True
SLEEVE_CAPITAL_USD = 0  # paper sleeve sized at $0 until OOS beats VOO
TRADABLE_LISTINGS = ("US", "ADR")  # non-US listings research-only
FORECAST_HORIZON_MONTHS = 3
# Optional explicit overlay; empty = derive membership from universe history.
STOCK_UNIVERSE: list[str] = []

# Ken French monthly factor files for calendar month T are typically published
# early in T+1. At a month-end T decision, only factors through T-1 are known.
KEN_FRENCH_PUBLICATION_LAG_MONTHS = 1

# ---------------------------------------------------------------------------
# Universe filters (Phase 1) — starting floors; revisit with liquidity research
# ---------------------------------------------------------------------------

# Starting floor: keep names above typical penny-stock territory.
MIN_PRICE_USD = 5.0
# Starting floor: 20-trading-day average dollar volume (close * volume).
MIN_DOLLAR_ADV_USD = 1_000_000.0
# Seasoning for stock membership; pass into universe_asof (do not edit vendored
# MIN_LISTED_MONTHS).
STOCK_MIN_LISTED_MONTHS = 12
# Lookback window (trading days) for price / ADV filters ending on the as-of date.
STOCK_LIQUIDITY_LOOKBACK_DAYS = 20

# On-disk cache root (gitignored via data/ and *.parquet). Never commit caches.
DATA_CACHE_DIR = Path(__file__).resolve().parent / "data"

# Free Nasdaq Trader dumps are current snapshots, not a CRSP-quality dead-name
# list. Keep this False until a survivorship-complete history exists.
STOCK_SURVIVORSHIP_COMPLETE = False

# FRED / ALFRED API key (optional; refresh script needs it for live pulls).
FRED_API_KEY = os.environ.get("FRED_API_KEY", "")

# ---------------------------------------------------------------------------
# SEC EDGAR (Phase 2) — fair-access User-Agent; required for live refresh only
# ---------------------------------------------------------------------------

_SEC_USER_AGENT_PLACEHOLDER = "QuirkMacro research quirkmacro@example.com"
SEC_USER_AGENT = os.environ.get("SEC_USER_AGENT", _SEC_USER_AGENT_PLACEHOLDER).strip()

# On-disk EDGAR cache (gitignored via data/). Never commit SEC pulls or secrets.
EDGAR_CACHE_DIR = DATA_CACHE_DIR / "edgar"

# ---------------------------------------------------------------------------
# Report-only value screens (Phase 2) — starting values; revisit in research
# ---------------------------------------------------------------------------

# Market cap = last close × shares outstanding (companyfacts); missing → fail closed.
SCREEN_MIN_MARKET_CAP_USD = 50_000_000.0
# Value tilt uses book-to-market (book equity / market cap); higher is cheaper.
SCREEN_MIN_BOOK_TO_MARKET = 0.15
# Leverage proxy: total liabilities / book equity (EBITDA sparse in EDGAR).
SCREEN_MAX_LIABILITIES_TO_EQUITY = 3.0
# Quality floor: require book equity strictly positive.
SCREEN_REQUIRE_POSITIVE_EQUITY = True

# Minimal companyfacts tag allowlist (us-gaap names); used by modules/fundamentals.py.
EDGAR_FACT_TAGS: tuple[str, ...] = (
    "Assets",
    "Liabilities",
    "StockholdersEquity",
    "NetIncomeLoss",
    "OperatingIncomeLoss",
    "EntityCommonStockSharesOutstanding",
)

# ---------------------------------------------------------------------------
# Catalyst calendar + report-only event study (Phase 3)
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent
# Committed seed; override locally via CATALYST_CALENDAR_PATH (gitignored paths OK).
CATALYST_CALENDAR_SEED_PATH = _REPO_ROOT / "data" / "catalysts" / "catalyst_calendar.seed.csv"
CATALYST_CALENDAR_PATH = Path(
    os.environ.get("CATALYST_CALENDAR_PATH", str(CATALYST_CALENDAR_SEED_PATH))
)

# Research knobs: trading-day window around the event trading day (see modules/event_study.py).
# PRE = count of trading days strictly before the event day; event day is day 0; POST after.
EVENT_STUDY_PRE_DAYS = 5
EVENT_STUDY_POST_DAYS = 10

# Local research outputs (gitignored via data/).
EVENT_STUDY_OUTPUT_DIR = DATA_CACHE_DIR / "event_studies"

# ---------------------------------------------------------------------------
# Marky / Cher thesis tags + report-only intersection (Phase 4)
# ---------------------------------------------------------------------------

# Committed seeds; override locally via env or CLI (gitignored paths OK).
MARKY_LABELS_SEED_PATH = _REPO_ROOT / "data" / "labels" / "marky_labels.seed.csv"
MARKY_LABELS_PATH = Path(
    os.environ.get("MARKY_LABELS_PATH", str(MARKY_LABELS_SEED_PATH))
)
CHER_TAGS_SEED_PATH = _REPO_ROOT / "data" / "labels" / "cher_tags.seed.csv"
CHER_TAGS_PATH = Path(os.environ.get("CHER_TAGS_PATH", str(CHER_TAGS_SEED_PATH)))

# Default as-of for the local intersection runner (override with --as-of).
THESIS_INTERSECT_ASOF = os.environ.get("THESIS_INTERSECT_ASOF", "2026-12-06")

# Local research outputs (gitignored via data/labels/* except seeds).
THESIS_INTERSECT_OUTPUT_DIR = DATA_CACHE_DIR / "labels" / "out"

# ---------------------------------------------------------------------------
# Report-only VOO sleeve backtest (Phase 5) — starting research knobs
# (not LIVE_LABELS-tuned; do not edit BACKTEST_PERIODS["LIVE_LABELS"] step)
# ---------------------------------------------------------------------------

# ~1-year hold preference (north star); research starting value, not a hard rule.
STOCK_BACKTEST_REBALANCE_MONTHS = 12
# Hard cap on equal-weight names per rebalance (display/research sort, then cut).
STOCK_BACKTEST_MAX_NAMES = 20
# Keep working/open (ordinal >= 0); drop not working / falsified.
STOCK_BACKTEST_MIN_STATUS_ORDINAL = 0
# When screens were requested: exclude screen_pass false or null.
STOCK_BACKTEST_REQUIRE_SCREEN_PASS = True
# Optional tighter filter: require a non-null Cher tag_id (default off).
STOCK_BACKTEST_REQUIRE_CHER_TAG = False
# Local research outputs (gitignored via data/).
STOCK_BACKTEST_OUTPUT_DIR = DATA_CACHE_DIR / "backtests"
# Optional Quinn-local research window (CLI can still override --start/--end).
STOCK_BACKTEST_DEFAULT_START = os.environ.get("STOCK_BACKTEST_DEFAULT_START", "2020-01-02")
STOCK_BACKTEST_DEFAULT_END = os.environ.get("STOCK_BACKTEST_DEFAULT_END", "2024-12-31")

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

# Phase 1 v1 FRED / ALFRED map only (six series). Needed by
# modules.point_in_time (macro_asof / vintage feature helpers).
MACRO_FRED_SERIES: dict[str, str] = {
    # Unrevised credit / regime series (ordinary FRED observations).
    "BAA10Y": "credit_spread",
    "BAMLC0A0CM": "ig_oas",
    "BAMLH0A0HYM2": "hy_oas",
    # ALFRED vintage series (join only through macro_asof).
    "CPIAUCSL": "cpi_inflation",
    "M2SL": "money_supply_m2",
    "INDPRO": "industrial_prod",
}

# Revised national-accounts series. Needed by modules.point_in_time
# (_coerce_vintages / macro_asof).
MACRO_VINTAGE_SERIES: tuple[str, ...] = ("CPIAUCSL", "M2SL", "INDPRO")

# Growth-rate columns derived from ALFRED levels. Needed by
# modules.point_in_time (_vintage_feature_frame).
MACRO_PCT_CHANGE_COLS: list[str] = [
    "cpi_inflation",
    "money_supply_m2",
    "industrial_prod",
]

# Placeholder: keep fixed-income factor path off for stocks. Needed by
# modules.dynamic_beta_estimator (factors_for_ticker via getattr).
FIXED_INCOME_FACTORS = False

# Placeholder: category label unused while FIXED_INCOME_FACTORS is False.
# Needed by modules.dynamic_beta_estimator (factors_for_ticker via getattr).
FIXED_INCOME_CATEGORY = "Fixed Income & Credit"

# Placeholder: bond factor names unused while FIXED_INCOME_FACTORS is False.
# Needed by modules.dynamic_beta_estimator (factors_for_ticker via getattr).
BOND_FACTORS = ["Mkt_RF", "TERM", "DEF"]
