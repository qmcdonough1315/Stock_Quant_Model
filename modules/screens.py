"""Report-only value-leaning screens over Phase 1 universe + EDGAR fundamentals (Phase 2)."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

import config
from modules import cik_map, data_hooks, fundamentals, universe


def _last_close(prices: pd.DataFrame, ticker: str, as_of: pd.Timestamp) -> float | None:
    frame = prices.loc[prices["ticker"].astype(str).str.upper() == ticker.upper()].copy()
    if frame.empty:
        return None
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.loc[frame["date"] <= as_of].sort_values("date")
    if frame.empty:
        return None
    val = frame["close"].iloc[-1]
    return float(val) if pd.notna(val) else None


def _append_reason(reasons: list[str], code: str) -> None:
    if code not in reasons:
        reasons.append(code)


def run_value_screens(
    as_of: str | pd.Timestamp,
    *,
    history: pd.DataFrame | None = None,
    history_path: str | Path | None = None,
    prices: pd.DataFrame | None = None,
    prices_fixture: str | Path | None = None,
    map_path: str | Path | None = None,
    map_cache_dir: str | Path | None = None,
    facts_dir: str | Path | None = None,
    tickers: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Report-only screen table: pass/fail, reasons, metric columns. No weights or trades."""
    as_of_ts = pd.Timestamp(as_of).normalize()

    if history is None:
        history = universe.load_universe_history(history_path)
    if prices is None:
        prices = data_hooks.load_yahoo_ohlcv(
            fixture_path=prices_fixture,
            asof=as_of_ts,
        )

    if tickers is None:
        eligible, universe_audit = universe.tradable_universe_asof(
            as_of_ts,
            history=history,
            prices=prices,
            warn_survivorship=False,
        )
    else:
        eligible = [str(t).strip().upper() for t in tickers if str(t).strip()]
        universe_audit = pd.DataFrame(columns=["ticker", "reason"])

    cik_frame, cik_audit = cik_map.lookup_cik(
        eligible,
        decision_date=as_of_ts,
        history=history,
        map_path=map_path,
        cache_dir=map_cache_dir,
    )

    excluded = set(cik_audit["ticker"]) if len(cik_audit) else set()
    screen_tickers = [t for t in eligible if t not in excluded]

    fundamentals_df = fundamentals.load_fundamentals_for_tickers(
        cik_frame,
        as_of=as_of_ts,
        facts_dir=facts_dir,
    )
    fund_by_ticker = (
        fundamentals_df.set_index("ticker") if len(fundamentals_df) else pd.DataFrame()
    )

    rows: list[dict] = []
    uni_reasons = (
        universe_audit.drop_duplicates("ticker", keep="last").set_index("ticker")["reason"].to_dict()
        if len(universe_audit)
        else {}
    )
    cik_reasons = (
        cik_audit.set_index("ticker")["reason"].to_dict() if len(cik_audit) else {}
    )

    for ticker in eligible:
        reasons: list[str] = []
        if ticker in cik_reasons:
            _append_reason(reasons, cik_reasons[ticker])
        elif ticker in uni_reasons and uni_reasons[ticker] != "eligible":
            _append_reason(reasons, uni_reasons[ticker])

        if ticker in cik_reasons:
            rows.append(
                {
                    "ticker": ticker,
                    "as_of": as_of_ts,
                    "pass": False,
                    "reasons": ";".join(reasons),
                    "close_usd": _last_close(prices, ticker, as_of_ts),
                    "shares_outstanding": None,
                    "market_cap_usd": None,
                    "book_equity_usd": None,
                    "book_to_market": None,
                    "liabilities_to_equity": None,
                }
            )
            continue

        close = _last_close(prices, ticker, as_of_ts)
        book_equity = None
        shares = None
        liabilities = None
        liab_to_eq = None
        market_cap = None
        book_to_market = None

        if ticker in fund_by_ticker.index:
            frow = fund_by_ticker.loc[ticker]
            if isinstance(frow, pd.DataFrame):
                frow = frow.iloc[0]
            book_equity = frow.get("book_equity_usd")
            shares = frow.get("shares_outstanding")
            liabilities = frow.get("liabilities_usd")
            liab_to_eq = frow.get("liabilities_to_equity")
            missing = str(frow.get("missing_fact_tags") or "")
            if missing:
                for tag in missing.split(";"):
                    if tag:
                        _append_reason(reasons, f"missing_fact:{tag}")
        elif ticker in screen_tickers:
            _append_reason(reasons, "missing_fundamentals")

        if close is None:
            _append_reason(reasons, "missing_price")
        if shares is None or pd.isna(shares) or float(shares) <= 0:
            _append_reason(reasons, "missing_shares")
        elif close is not None:
            market_cap = float(close) * float(shares)

        if book_equity is None or pd.isna(book_equity):
            _append_reason(reasons, "missing_book_equity")
        elif config.SCREEN_REQUIRE_POSITIVE_EQUITY and float(book_equity) <= 0:
            _append_reason(reasons, "non_positive_equity")

        if market_cap is not None and book_equity is not None and float(market_cap) > 0:
            book_to_market = float(book_equity) / float(market_cap)

        if market_cap is None:
            _append_reason(reasons, "missing_market_cap")
        elif market_cap < float(config.SCREEN_MIN_MARKET_CAP_USD):
            _append_reason(reasons, "below_min_market_cap")

        if liabilities is None or pd.isna(liabilities) or book_equity is None or pd.isna(book_equity):
            _append_reason(reasons, "missing_leverage_inputs")
        elif float(book_equity) <= 0:
            pass  # already flagged
        else:
            liab_to_eq = float(liabilities) / float(book_equity)
            if liab_to_eq > float(config.SCREEN_MAX_LIABILITIES_TO_EQUITY):
                _append_reason(reasons, "leverage_too_high")

        if book_to_market is None:
            _append_reason(reasons, "missing_book_to_market")
        elif book_to_market < float(config.SCREEN_MIN_BOOK_TO_MARKET):
            _append_reason(reasons, "below_min_book_to_market")

        passed = len(reasons) == 0
        rows.append(
            {
                "ticker": ticker,
                "as_of": as_of_ts,
                "pass": passed,
                "reasons": ";".join(reasons),
                "close_usd": close,
                "shares_outstanding": shares,
                "market_cap_usd": market_cap,
                "book_equity_usd": book_equity,
                "book_to_market": book_to_market,
                "liabilities_to_equity": liab_to_eq,
            }
        )

    out = pd.DataFrame(rows)
    if out.empty:
        return out

    # Value lean: among passing names, rank by higher book-to-market (cheaper book).
    out["_sort_value"] = out["book_to_market"].where(out["pass"], -1.0)
    out = out.sort_values(["pass", "_sort_value"], ascending=[False, False]).drop(
        columns=["_sort_value"]
    )
    return out.reset_index(drop=True)