"""Report-only walk-forward VOO-benchmarked sleeve backtest (Phase 5).

Unit capital only: NAV starts at 1.0. Do not multiply by SLEEVE_CAPITAL_USD.

Missing-name day rule
---------------------
Between rebalances, weights are fixed. On day ``d``, if a held name has no
simple return, exclude it from that day's portfolio return and **renormalize**
the remaining weights to sum to 1.0 among names with prices (residual
equal-weight among available). If no held name has a return, sleeve daily
return is 0.0. Each skipped (ticker, day) increments ``missing_name_return_count``.
Do not invent prices.

Empty book
----------
If the selector returns no names, the sleeve stays uninvested (daily return 0;
NAV flat). Do **not** substitute VOO inside the sleeve. Benchmark VOO still
compounds on the same calendar.

Sharpe / risk-free
------------------
When a Ken French factor frame with an ``RF`` column is supplied, monthly RF is
sliced via vendored ``ken_french_asof`` and converted to a per-day rate for the
Sharpe excess return. Otherwise ``risk_free_source='unavailable'`` and RF=0
(do not invent a series).

Survivorship
------------
Calls ``warn_incomplete_survivorship`` when membership history is incomplete
(``STOCK_SURVIVORSHIP_COMPLETE`` remains False).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

import config
from modules import data_hooks
from modules.point_in_time import ken_french_asof, warn_incomplete_survivorship
from modules.stock_selector import select_equal_weight_sleeve
from modules.universe import load_universe_history, normalize_history

NAV_COLUMNS = [
    "date",
    "sleeve_nav",
    "voo_nav",
    "sleeve_return",
    "voo_return",
    "n_names",
    "missing_name_returns",
]

WEIGHT_SNAP_COLUMNS = [
    "rebalance_date",
    "ticker",
    "weight",
    "status_ordinal",
    "thesis_id",
    "tag_id",
    "screen_pass",
    "book_to_market",
    "reasons",
]


def _benchmark() -> str:
    return str(config.BENCHMARK_TICKER).strip().upper()


def rebalance_dates(
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
    *,
    step_months: int | None = None,
    calendar: pd.DatetimeIndex | None = None,
) -> list[pd.Timestamp]:
    """Trading-day rebalance schedule: start, then +step_months, while <= end."""
    step = int(
        config.STOCK_BACKTEST_REBALANCE_MONTHS if step_months is None else step_months
    )
    if step < 1:
        raise ValueError("rebalance step_months must be >= 1")
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    if end_ts < start_ts:
        raise ValueError("end must be on or after start")

    raw: list[pd.Timestamp] = []
    cursor = start_ts
    while cursor <= end_ts:
        raw.append(cursor)
        cursor = (cursor + pd.DateOffset(months=step)).normalize()

    if calendar is None or len(calendar) == 0:
        return raw

    cal = pd.DatetimeIndex(pd.to_datetime(calendar)).normalize().unique().sort_values()
    out: list[pd.Timestamp] = []
    for target in raw:
        on_or_before = cal[cal <= target]
        if len(on_or_before) == 0:
            on_or_after = cal[cal >= target]
            if len(on_or_after) == 0:
                continue
            chosen = pd.Timestamp(on_or_after[0]).normalize()
        else:
            chosen = pd.Timestamp(on_or_before[-1]).normalize()
        if chosen > end_ts:
            continue
        if not out or out[-1] != chosen:
            out.append(chosen)
    return out


def _close_panel(prices: pd.DataFrame) -> pd.DataFrame:
    """Wide close panel indexed by normalized date."""
    frame = prices.copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    frame["ticker"] = frame["ticker"].astype(str).str.strip().str.upper()
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    wide = (
        frame.dropna(subset=["date", "ticker", "close"])
        .pivot_table(index="date", columns="ticker", values="close", aggfunc="last")
        .sort_index()
    )
    return wide


def daily_simple_return_panel(prices: pd.DataFrame) -> pd.DataFrame:
    """Wide daily simple returns; first observation per ticker is NaN."""
    closes = _close_panel(prices)
    return closes.pct_change()


def _trading_calendar(prices: pd.DataFrame, benchmark: str | None = None) -> pd.DatetimeIndex:
    bench = benchmark or _benchmark()
    sub = prices.loc[prices["ticker"].astype(str).str.upper().eq(bench)]
    if sub.empty:
        raise ValueError(f"no price history for benchmark {bench}")
    return pd.DatetimeIndex(pd.to_datetime(sub["date"]).dt.normalize().unique()).sort_values()


def _monthly_rf_to_daily(
    factors: pd.DataFrame,
    dates: pd.DatetimeIndex,
) -> tuple[pd.Series, str]:
    """Map Ken French monthly RF onto daily dates; RF is a decimal monthly rate."""
    if factors is None or factors.empty or "RF" not in factors.columns:
        return pd.Series(0.0, index=dates), "unavailable"

    rf = factors["RF"].copy()
    if not isinstance(rf.index, pd.PeriodIndex):
        rf.index = pd.to_datetime(rf.index).to_period("M")

    daily = []
    for d in dates:
        period = pd.Period(d, freq="M")
        # Use last known RF through ken_french_asof cutoff already applied.
        known = rf.loc[:period]
        if known.empty or pd.isna(known.iloc[-1]):
            daily.append(0.0)
        else:
            # Approximate daily RF from monthly rate using ~21 trading days.
            monthly = float(known.iloc[-1])
            daily.append((1.0 + monthly) ** (1.0 / 21.0) - 1.0)
    return pd.Series(daily, index=dates), "ken_french_RF"


def max_drawdown(nav: pd.Series) -> float:
    if nav is None or len(nav) == 0:
        return float("nan")
    peak = nav.cummax()
    dd = nav / peak - 1.0
    return float(dd.min())


def summarize_nav(
    nav_frame: pd.DataFrame,
    *,
    rf_daily: pd.Series | None = None,
    risk_free_source: str = "unavailable",
) -> dict:
    """Pre-tax summary metrics on unit NAV series."""
    if nav_frame.empty:
        return {
            "sleeve_total_return": float("nan"),
            "voo_total_return": float("nan"),
            "excess_vs_voo": float("nan"),
            "sleeve_max_drawdown": float("nan"),
            "voo_max_drawdown": float("nan"),
            "sleeve_ann_vol": float("nan"),
            "sleeve_sharpe": float("nan"),
            "n_days": 0,
            "risk_free_source": risk_free_source,
            "missing_name_return_count": 0,
        }

    sleeve_nav = nav_frame["sleeve_nav"].astype(float)
    voo_nav = nav_frame["voo_nav"].astype(float)
    sleeve_ret = nav_frame["sleeve_return"].astype(float)
    n_days = int(len(nav_frame))

    sleeve_total = float(sleeve_nav.iloc[-1] / sleeve_nav.iloc[0] - 1.0)
    voo_total = float(voo_nav.iloc[-1] / voo_nav.iloc[0] - 1.0)

    ann_vol = float("nan")
    sharpe = float("nan")
    if n_days >= 2 and sleeve_ret.std(ddof=1) > 0:
        ann_vol = float(sleeve_ret.std(ddof=1) * np.sqrt(252))
        if rf_daily is None:
            excess = sleeve_ret
        else:
            rf = rf_daily.reindex(
                pd.DatetimeIndex(pd.to_datetime(nav_frame["date"]).dt.normalize())
            ).fillna(0.0)
            excess = sleeve_ret.reset_index(drop=True) - rf.reset_index(drop=True)
        ex_std = float(excess.std(ddof=1))
        if ex_std > 0:
            sharpe = float(excess.mean() / ex_std * np.sqrt(252))

    return {
        "sleeve_total_return": sleeve_total,
        "voo_total_return": voo_total,
        "excess_vs_voo": sleeve_total - voo_total,
        "sleeve_max_drawdown": max_drawdown(sleeve_nav),
        "voo_max_drawdown": max_drawdown(voo_nav),
        "sleeve_ann_vol": ann_vol,
        "sleeve_sharpe": sharpe,
        "n_days": n_days,
        "risk_free_source": risk_free_source,
        "missing_name_return_count": int(nav_frame["missing_name_returns"].sum()),
    }


def run_walkforward_sleeve_backtest(
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
    *,
    prices: pd.DataFrame,
    selector: Callable[..., tuple[dict[str, float], pd.DataFrame, pd.DataFrame]]
    | None = None,
    selector_kwargs: dict | None = None,
    rebalance_months: int | None = None,
    history: pd.DataFrame | None = None,
    history_path: str | Path | None = None,
    factors: pd.DataFrame | None = None,
    warn_survivorship: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Walk-forward long-only report-only backtest vs VOO on unit NAV.

    Returns ``(nav_daily, weight_snapshots, summary)``.
    """
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    bench = _benchmark()
    sel = selector or select_equal_weight_sleeve
    sel_kwargs = dict(selector_kwargs or {})

    hist = None
    if history is not None:
        hist = normalize_history(history)
    elif history_path is not None:
        hist = load_universe_history(history_path)

    if warn_survivorship and hist is not None:
        warn_incomplete_survivorship(
            hist[["ticker", "inception_date", "delist_date"]].copy()
        )
    elif warn_survivorship and not config.STOCK_SURVIVORSHIP_COMPLETE:
        # Still warn even without a frame (vendored path may print ETF-shaped text).
        print(
            "WARNING: STOCK_SURVIVORSHIP_COMPLETE=False. Membership history is not "
            "CRSP-quality; dead-name coverage is incomplete and results may be "
            "biased toward survivors."
        )

    calendar = _trading_calendar(prices, bench)
    calendar = calendar[(calendar >= start_ts) & (calendar <= end_ts)]
    if len(calendar) == 0:
        raise ValueError("no benchmark trading days in [start, end]")

    rebals = rebalance_dates(
        start_ts,
        end_ts,
        step_months=rebalance_months,
        calendar=calendar,
    )
    if not rebals:
        raise ValueError("no rebalance dates in range")

    returns = daily_simple_return_panel(prices)
    # Restrict to evaluation window (returns on day d use prior close).
    returns = returns.loc[(returns.index >= start_ts) & (returns.index <= end_ts)]

    # Risk-free slice (optional RF column).
    rf_daily = pd.Series(0.0, index=calendar)
    risk_free_source = "unavailable"
    if factors is not None and not factors.empty and "RF" in factors.columns:
        # Point-in-time: only RF known at end of window via ken_french_asof.
        asof_factors = ken_french_asof(factors, end_ts)
        rf_daily, risk_free_source = _monthly_rf_to_daily(asof_factors, calendar)

    sleeve_nav = 1.0
    voo_nav = 1.0
    nav_rows: list[dict] = []
    weight_rows: list[dict] = []

    # Map each calendar day to active weights from latest rebalance on or before it.
    rebal_set = {pd.Timestamp(d).normalize() for d in rebals}
    current_weights: dict[str, float] = {}
    current_n = 0

    # Seed NAV row on first rebalance date (before applying that day's return).
    first = rebals[0]
    # Build weights at each rebalance using only info at t_i.
    weights_by_rebal: dict[pd.Timestamp, dict[str, float]] = {}
    for t_i in rebals:
        kw = dict(sel_kwargs)
        kw.setdefault("history", hist)
        kw.setdefault("warn_survivorship", False)
        # Optional liquidity filter: if caller supplied prices for the selector,
        # clip to as-of t_i so screens/liquidity cannot look ahead.
        if "prices" in kw and kw["prices"] is not None:
            px = kw["prices"].copy()
            px["date"] = pd.to_datetime(px["date"]).dt.normalize()
            kw["prices"] = px.loc[px["date"] <= t_i]
        weights, selected, _audit = sel(t_i, **kw)
        weights_by_rebal[t_i] = dict(weights)
        if selected is not None and not selected.empty:
            for _, row in selected.iterrows():
                weight_rows.append(
                    {
                        "rebalance_date": t_i,
                        "ticker": row.get("ticker"),
                        "weight": float(row.get("weight", 0.0)),
                        "status_ordinal": row.get("status_ordinal"),
                        "thesis_id": row.get("thesis_id"),
                        "tag_id": row.get("tag_id"),
                        "screen_pass": row.get("screen_pass"),
                        "book_to_market": row.get("book_to_market"),
                        "reasons": row.get("reasons"),
                    }
                )
        elif not weights:
            # Explicit empty snapshot for auditability.
            weight_rows.append(
                {
                    "rebalance_date": t_i,
                    "ticker": None,
                    "weight": 0.0,
                    "status_ordinal": None,
                    "thesis_id": None,
                    "tag_id": None,
                    "screen_pass": None,
                    "book_to_market": None,
                    "reasons": "empty_selection",
                }
            )

    # Record starting NAV at first rebalance close (unit capital).
    current_weights = weights_by_rebal.get(first, {})
    current_n = len(current_weights)
    nav_rows.append(
        {
            "date": first,
            "sleeve_nav": sleeve_nav,
            "voo_nav": voo_nav,
            "sleeve_return": 0.0,
            "voo_return": 0.0,
            "n_names": current_n,
            "missing_name_returns": 0,
        }
    )

    for day in calendar:
        day = pd.Timestamp(day).normalize()
        if day in rebal_set:
            current_weights = weights_by_rebal.get(day, {})
            current_n = len(current_weights)
        if day <= first:
            # Starting mark already recorded; no return on the first rebalance day.
            continue

        # Sleeve daily return with missing-name renormalization.
        missing = 0
        if not current_weights:
            sleeve_r = 0.0
        else:
            available: dict[str, float] = {}
            day_ret = returns.loc[day] if day in returns.index else None
            for ticker, w in current_weights.items():
                r = float("nan")
                if day_ret is not None and ticker in day_ret.index:
                    r = day_ret[ticker]
                if pd.isna(r):
                    missing += 1
                    continue
                available[ticker] = float(r)
            if not available:
                sleeve_r = 0.0
            else:
                # Residual equal-weight among names with prices that day,
                # preserving relative fixed weights among available names.
                avail_w = {t: current_weights[t] for t in available}
                w_sum = sum(avail_w.values())
                if w_sum <= 0:
                    sleeve_r = 0.0
                else:
                    sleeve_r = sum(
                        (avail_w[t] / w_sum) * available[t] for t in available
                    )

        voo_r = float("nan")
        if day in returns.index and bench in returns.columns:
            voo_r = returns.loc[day, bench]
        if pd.isna(voo_r):
            voo_r = 0.0

        sleeve_nav = sleeve_nav * (1.0 + float(sleeve_r))
        voo_nav = voo_nav * (1.0 + float(voo_r))
        nav_rows.append(
            {
                "date": day,
                "sleeve_nav": sleeve_nav,
                "voo_nav": voo_nav,
                "sleeve_return": float(sleeve_r),
                "voo_return": float(voo_r),
                "n_names": current_n,
                "missing_name_returns": int(missing),
            }
        )

    nav_daily = pd.DataFrame(nav_rows, columns=NAV_COLUMNS)
    weight_snapshots = pd.DataFrame(weight_rows, columns=WEIGHT_SNAP_COLUMNS)
    summary = summarize_nav(
        nav_daily,
        rf_daily=rf_daily,
        risk_free_source=risk_free_source,
    )
    summary["start"] = str(start_ts.date())
    summary["end"] = str(end_ts.date())
    summary["rebalance_months"] = int(
        config.STOCK_BACKTEST_REBALANCE_MONTHS
        if rebalance_months is None
        else rebalance_months
    )
    summary["n_rebalances"] = len(rebals)
    summary["benchmark"] = bench
    summary["unit_nav_start"] = 1.0
    summary["sleeve_capital_usd"] = int(config.SLEEVE_CAPITAL_USD)
    return nav_daily, weight_snapshots, summary


def load_prices_for_backtest(
    tickers: list[str] | None = None,
    *,
    fixture_path: str | Path | None = None,
    cache_path: str | Path | None = None,
) -> pd.DataFrame:
    """Fixture/cache-first Yahoo panel (no network). Always includes VOO."""
    want = set(tickers or [])
    want.add(_benchmark())
    return data_hooks.load_yahoo_ohlcv(
        sorted(want),
        fixture_path=fixture_path,
        cache_path=cache_path,
    )
