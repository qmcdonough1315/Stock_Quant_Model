"""Report-only daily event study vs VOO (Phase 3).

Cumulative abnormal return (CAR) vs ``config.BENCHMARK_TICKER``:
    CAR_t = CumRet_ticker(t) - CumRet_VOO(t)
where each cumulative return is the chained simple return from the first
trading day in the study window through day t (inclusive).

Missing price days are skipped (not forward-filled); ``missing_price_days``
in the summary counts dates dropped for lack of paired ticker/VOO returns.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

import config
from modules import data_hooks
from modules.catalyst_calendar import load_catalyst_calendar, parse_tickers
from modules.universe import load_universe_history, tradable_universe_asof

DAILY_COLUMNS = [
    "event_id",
    "ticker",
    "date",
    "window_day_offset",
    "return_ticker",
    "return_voo",
    "cum_return_ticker",
    "cum_return_voo",
    "cum_abnormal_return",
    "in_universe",
]

SUMMARY_COLUMNS = [
    "event_id",
    "ticker",
    "event_date",
    "event_trading_day",
    "window_start",
    "window_end",
    "car_at_event",
    "car_at_window_end",
    "missing_price_days",
    "in_universe_at_event",
]


def _benchmark_ticker() -> str:
    return str(config.BENCHMARK_TICKER).strip().upper()


def trading_calendar_from_prices(prices: pd.DataFrame, benchmark: str | None = None) -> pd.DatetimeIndex:
    """Ordered unique trading dates from benchmark bars."""
    bench = benchmark or _benchmark_ticker()
    sub = prices.loc[prices["ticker"].eq(bench)].sort_values("date")
    if sub.empty:
        raise ValueError(f"no price history for benchmark {bench}")
    return pd.DatetimeIndex(sub["date"].dt.normalize().unique()).sort_values()


def event_trading_day(event_date, calendar: pd.DatetimeIndex) -> pd.Timestamp:
    """Last benchmark trading day on or before ``event_date`` (announcement PIT)."""
    ed = pd.Timestamp(event_date).normalize()
    on_or_before = calendar[calendar <= ed]
    if len(on_or_before) == 0:
        raise ValueError(f"no trading day on or before event_date {ed.date()}")
    return pd.Timestamp(on_or_before[-1]).normalize()


def window_trading_days(
    calendar: pd.DatetimeIndex,
    event_day: pd.Timestamp,
    *,
    pre_days: int | None = None,
    post_days: int | None = None,
) -> pd.DatetimeIndex:
    pre = int(config.EVENT_STUDY_PRE_DAYS if pre_days is None else pre_days)
    post = int(config.EVENT_STUDY_POST_DAYS if post_days is None else post_days)
    if pre < 0 or post < 0:
        raise ValueError("event-study pre/post days must be non-negative")
    pos = calendar.get_indexer([event_day], method=None)
    if pos[0] < 0:
        raise ValueError(f"event trading day {event_day.date()} not in benchmark calendar")
    idx = int(pos[0])
    start = idx - pre
    end = idx + post
    if start < 0:
        raise ValueError(
            f"insufficient pre-event history for {event_day.date()} "
            f"(need {pre} trading days before)"
        )
    if end >= len(calendar):
        raise ValueError(
            f"insufficient post-event history for {event_day.date()} "
            f"(need {post} trading days after)"
        )
    return calendar[start : end + 1]


def _close_series(prices: pd.DataFrame, ticker: str) -> pd.Series:
    sub = prices.loc[prices["ticker"].eq(ticker.upper())].sort_values("date")
    if sub.empty:
        return pd.Series(dtype=float)
    s = sub.set_index("date")["close"].astype(float)
    s.index = pd.to_datetime(s.index).normalize()
    return s[~s.index.duplicated(keep="last")]


def daily_simple_returns(closes: pd.Series) -> pd.Series:
    """Simple returns; first observation has no prior close and is omitted."""
    return closes.sort_index().pct_change()


def _membership_lookup(
    dates: Iterable[pd.Timestamp],
    ticker: str,
    *,
    history: pd.DataFrame | None,
    history_path: str | Path | None,
) -> dict[pd.Timestamp, bool]:
    out: dict[pd.Timestamp, bool] = {}
    for d in dates:
        members, _ = tradable_universe_asof(
            d,
            history=history,
            history_path=history_path,
            prices=None,
            warn_survivorship=False,
        )
        out[pd.Timestamp(d).normalize()] = ticker.upper() in set(members)
    return out


def run_event_study_for_pair(
    event_row: pd.Series | dict,
    ticker: str,
    *,
    prices: pd.DataFrame,
    pre_days: int | None = None,
    post_days: int | None = None,
    history: pd.DataFrame | None = None,
    history_path: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.Series]:
    """Build daily report + summary for one (event_id, ticker) pair."""
    if isinstance(event_row, dict):
        event_row = pd.Series(event_row)
    event_id = str(event_row["event_id"])
    event_date = pd.Timestamp(event_row["event_date"]).normalize()
    ticker = ticker.strip().upper()
    bench = _benchmark_ticker()

    calendar = trading_calendar_from_prices(prices, bench)
    evt_day = event_trading_day(event_date, calendar)
    window = window_trading_days(
        calendar, evt_day, pre_days=pre_days, post_days=post_days
    )

    ticker_closes = _close_series(prices, ticker)
    voo_closes = _close_series(prices, bench)
    ticker_ret = daily_simple_returns(ticker_closes)
    voo_ret = daily_simple_returns(voo_closes)

    membership = _membership_lookup(window, ticker, history=history, history_path=history_path)

    evt_idx = int(window.get_indexer([evt_day], method=None)[0])
    daily_rows: list[dict] = []
    missing = 0
    cum_t = 0.0
    cum_v = 0.0
    car_at_event = float("nan")
    car_at_end = float("nan")

    for i, day in enumerate(window):
        day = pd.Timestamp(day).normalize()
        rt = ticker_ret.get(day, float("nan"))
        rv = voo_ret.get(day, float("nan"))
        if pd.isna(rt) or pd.isna(rv):
            missing += 1
            continue
        cum_t = (1.0 + cum_t) * (1.0 + float(rt)) - 1.0
        cum_v = (1.0 + cum_v) * (1.0 + float(rv)) - 1.0
        car = cum_t - cum_v
        offset = i - evt_idx
        if offset == 0:
            car_at_event = car
        if i == len(window) - 1:
            car_at_end = car
        daily_rows.append(
            {
                "event_id": event_id,
                "ticker": ticker,
                "date": day,
                "window_day_offset": offset,
                "return_ticker": float(rt),
                "return_voo": float(rv),
                "cum_return_ticker": cum_t,
                "cum_return_voo": cum_v,
                "cum_abnormal_return": car,
                "in_universe": bool(membership.get(day, False)),
            }
        )

    daily = pd.DataFrame(daily_rows, columns=DAILY_COLUMNS)
    summary = pd.Series(
        {
            "event_id": event_id,
            "ticker": ticker,
            "event_date": event_date,
            "event_trading_day": evt_day,
            "window_start": window[0],
            "window_end": window[-1],
            "car_at_event": car_at_event,
            "car_at_window_end": car_at_end,
            "missing_price_days": missing,
            "in_universe_at_event": bool(membership.get(evt_day, False)),
        }
    )
    return daily, summary


def run_event_study(
    calendar: pd.DataFrame,
    *,
    prices: pd.DataFrame,
    event_ids: Iterable[str] | None = None,
    pre_days: int | None = None,
    post_days: int | None = None,
    history: pd.DataFrame | None = None,
    history_path: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run studies for all (event, ticker) pairs; returns (daily, summary)."""
    want = None if event_ids is None else {str(e).strip() for e in event_ids if str(e).strip()}
    daily_parts: list[pd.DataFrame] = []
    summary_parts: list[pd.Series] = []
    for _, row in calendar.iterrows():
        if want is not None and row["event_id"] not in want:
            continue
        tickers = row["tickers"]
        if isinstance(tickers, str):
            tickers = parse_tickers(tickers)
        for ticker in tickers:
            daily, summary = run_event_study_for_pair(
                row,
                ticker,
                prices=prices,
                pre_days=pre_days,
                post_days=post_days,
                history=history,
                history_path=history_path,
            )
            daily_parts.append(daily)
            summary_parts.append(summary)
    if not daily_parts:
        return (
            pd.DataFrame(columns=DAILY_COLUMNS),
            pd.DataFrame(columns=SUMMARY_COLUMNS),
        )
    daily_all = pd.concat(daily_parts, ignore_index=True)
    summary_all = pd.DataFrame(summary_parts).reset_index(drop=True)
    return daily_all, summary_all[list(SUMMARY_COLUMNS)]


def load_prices_for_study(
    tickers: Iterable[str],
    *,
    fixture_path: str | Path | None = None,
    cache_path: str | Path | None = None,
    asof: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Fixture/cache-first Yahoo loader including benchmark."""
    symbols = {str(t).strip().upper() for t in tickers if str(t).strip()}
    symbols.add(_benchmark_ticker())
    return data_hooks.load_yahoo_ohlcv(
        sorted(symbols),
        fixture_path=fixture_path,
        cache_path=cache_path,
        asof=asof,
    )


def run_from_calendar_path(
    calendar_path: str | Path | None = None,
    *,
    prices: pd.DataFrame | None = None,
    price_fixture: str | Path | None = None,
    event_ids: Iterable[str] | None = None,
    history_path: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Convenience: load calendar + prices and run the study."""
    calendar = load_catalyst_calendar(calendar_path)
    if prices is None:
        all_tickers: list[str] = []
        for _, row in calendar.iterrows():
            tlist = row["tickers"]
            if isinstance(tlist, list):
                all_tickers.extend(tlist)
            else:
                all_tickers.extend(parse_tickers(str(tlist)))
        prices = load_prices_for_study(all_tickers, fixture_path=price_fixture)
    history = None
    if history_path is not None:
        history = load_universe_history(history_path)
    return run_event_study(
        calendar,
        prices=prices,
        event_ids=event_ids,
        history_path=history_path if history is None else None,
        history=history,
    )