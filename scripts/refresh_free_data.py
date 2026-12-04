#!/usr/bin/env python3
"""Refresh free v1 caches (Yahoo, Nasdaq Trader, FRED/ALFRED, Ken French).

Run locally when you want fresh on-disk caches under data/. Not invoked by CI
and not part of opening a PR.

Requires:
  FRED_API_KEY  — for FRED observations and ALFRED vintages

Optional:
  --adr-overlay PATH  — CSV with a ticker column listing ADR symbols
  --tickers A,B,C     — Yahoo symbols to pull (default: VOO + STOCK_UNIVERSE)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from modules import data_hooks, universe


def _default_tickers(extra: list[str]) -> list[str]:
    tickers = [config.BENCHMARK_TICKER, *config.STOCK_UNIVERSE, *extra]
    seen: set[str] = set()
    out: list[str] = []
    for t in tickers:
        key = str(t).strip().upper()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Refresh free v1 data caches into data/ (local use only)."
    )
    parser.add_argument(
        "--tickers",
        default="",
        help="Comma-separated Yahoo tickers (adds to VOO / STOCK_UNIVERSE).",
    )
    parser.add_argument(
        "--adr-overlay",
        default="",
        help="CSV path with a ticker column of ADR symbols.",
    )
    parser.add_argument(
        "--skip-yahoo",
        action="store_true",
        help="Skip Yahoo price download.",
    )
    parser.add_argument(
        "--skip-universe",
        action="store_true",
        help="Skip Nasdaq Trader universe refresh.",
    )
    parser.add_argument(
        "--skip-fred",
        action="store_true",
        help="Skip FRED / ALFRED downloads.",
    )
    parser.add_argument(
        "--skip-ken-french",
        action="store_true",
        help="Skip Ken French zip download.",
    )
    args = parser.parse_args(argv)

    extras = [t for t in args.tickers.split(",") if t.strip()]
    cache = Path(config.DATA_CACHE_DIR)
    cache.mkdir(parents=True, exist_ok=True)
    print(f"Cache directory: {cache}")

    if not args.skip_universe:
        adr = args.adr_overlay.strip() or None
        print("Refreshing Nasdaq Trader universe snapshot...")
        hist = universe.refresh_universe_from_nasdaq(adr_overlay_path=adr)
        print(f"  • {len(hist)} history rows → {universe.default_history_path()}")

    if not args.skip_yahoo:
        tickers = _default_tickers(extras)
        if not tickers:
            print("No Yahoo tickers requested; pass --tickers or set STOCK_UNIVERSE.")
        else:
            print(f"Fetching Yahoo OHLCV for {tickers}...")
            prices = data_hooks.fetch_yahoo_ohlcv(tickers)
            path = data_hooks.save_yahoo_ohlcv(prices)
            print(f"  • {len(prices)} rows → {path}")

    if not args.skip_fred:
        if not data_hooks._resolve_fred_api_key():
            print(
                "WARNING: FRED_API_KEY is not set; skipping FRED/ALFRED. "
                "Export FRED_API_KEY and re-run to populate macro caches."
            )
        else:
            print("Fetching unrevised FRED observations...")
            obs = data_hooks.fetch_fred_observations()
            path = data_hooks.save_fred_observations(obs)
            print(f"  • {len(obs)} rows → {path}")
            print("Fetching ALFRED vintages...")
            vintages = data_hooks.fetch_alfred_vintages()
            path = data_hooks.save_alfred_vintages(vintages)
            print(f"  • {len(vintages)} rows → {path}")

    if not args.skip_ken_french:
        print("Fetching Ken French FF5 + momentum...")
        factors = data_hooks.fetch_ken_french_factors()
        path = data_hooks.save_ken_french_factors(factors)
        print(f"  • {len(factors)} months → {path}")

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
