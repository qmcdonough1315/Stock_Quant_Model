#!/usr/bin/env python3
"""Run report-only VOO-benchmarked sleeve backtest locally (not CI).

Unit NAV only (start 1.0). Writes CSVs under data/backtests/ (gitignored).
Does not size SLEEVE_CAPITAL_USD or emit trade recommendations.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config
from modules import data_hooks, stock_backtest
from modules.universe import load_universe_history


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start",
        default=config.STOCK_BACKTEST_DEFAULT_START,
        help=f"Start date YYYY-MM-DD (default: {config.STOCK_BACKTEST_DEFAULT_START})",
    )
    parser.add_argument(
        "--end",
        default=config.STOCK_BACKTEST_DEFAULT_END,
        help=f"End date YYYY-MM-DD (default: {config.STOCK_BACKTEST_DEFAULT_END})",
    )
    parser.add_argument(
        "--prices",
        default=None,
        help="Yahoo OHLCV CSV (fixture/cache). Default: data/yahoo_ohlcv.csv",
    )
    parser.add_argument(
        "--universe-history",
        default=None,
        help="Universe history CSV (default: data/stock_universe_history.csv)",
    )
    parser.add_argument(
        "--marky",
        default=None,
        help=f"Marky labels CSV (default: {config.MARKY_LABELS_PATH})",
    )
    parser.add_argument(
        "--cher",
        default=None,
        help=f"Cher tags CSV (default: {config.CHER_TAGS_PATH})",
    )
    parser.add_argument(
        "--calendar",
        default=None,
        help=f"Catalyst calendar CSV (default: {config.CATALYST_CALENDAR_PATH})",
    )
    parser.add_argument(
        "--ken-french",
        default=None,
        help="Optional Ken French factors CSV (may include RF for Sharpe)",
    )
    parser.add_argument(
        "--run-screens",
        action="store_true",
        help="Request Phase 2 screens inside the selector (needs local caches)",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help=f"Output directory (default: {config.STOCK_BACKTEST_OUTPUT_DIR})",
    )
    args = parser.parse_args()

    prices = data_hooks.load_yahoo_ohlcv(
        fixture_path=Path(args.prices) if args.prices else None,
        cache_path=None if args.prices else data_hooks.yahoo_cache_path(),
    )
    history = load_universe_history(
        Path(args.universe_history) if args.universe_history else None
    )

    factors = None
    if args.ken_french:
        raw = pd_read_factors(Path(args.ken_french))
        factors = raw

    selector_kwargs = {
        "marky_path": Path(args.marky) if args.marky else None,
        "cher_path": Path(args.cher) if args.cher else None,
        "calendar_path": Path(args.calendar) if args.calendar else None,
        "run_screens": bool(args.run_screens),
        "screens_requested": bool(args.run_screens),
        "history": history,
    }

    nav, weights, summary = stock_backtest.run_walkforward_sleeve_backtest(
        args.start,
        args.end,
        prices=prices,
        selector_kwargs=selector_kwargs,
        history=history,
        factors=factors,
    )

    out_dir = Path(args.out_dir) if args.out_dir else config.STOCK_BACKTEST_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    nav_path = out_dir / "sleeve_nav_daily.csv"
    w_path = out_dir / "sleeve_weights.csv"
    s_path = out_dir / "sleeve_summary.json"
    nav.to_csv(nav_path, index=False)
    weights.to_csv(w_path, index=False)
    s_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")

    print("Report-only VOO sleeve backtest (unit NAV; SLEEVE_CAPITAL_USD=0)")
    print(f"  sleeve total return: {summary['sleeve_total_return']:.6f}")
    print(f"  VOO total return:    {summary['voo_total_return']:.6f}")
    print(f"  excess vs VOO:       {summary['excess_vs_voo']:.6f}")
    print(f"  sleeve max drawdown: {summary['sleeve_max_drawdown']:.6f}")
    print(f"  risk_free_source:    {summary['risk_free_source']}")
    print(f"Wrote {nav_path}")
    print(f"Wrote {w_path}")
    print(f"Wrote {s_path}")
    return 0


def pd_read_factors(path: Path):
    """Load factors; keep RF if present (not stripped by TARGET_FACTORS)."""
    import pandas as pd

    raw = pd.read_csv(path, index_col=0)
    if "Date" in raw.columns:
        raw["Date"] = pd.to_datetime(raw["Date"])
        raw = raw.set_index("Date")
    if not isinstance(raw.index, pd.PeriodIndex):
        raw.index = pd.to_datetime(raw.index).to_period("M")
    rename = {"Mkt-RF": "Mkt_RF", "Mom": "WML", "Mom   ": "WML"}
    raw = raw.rename(columns={k: v for k, v in rename.items() if k in raw.columns})
    for col in raw.columns:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    return raw


if __name__ == "__main__":
    raise SystemExit(main())
