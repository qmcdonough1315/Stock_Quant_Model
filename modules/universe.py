"""US common + ADR tradable universe (Phase 1).

Listing source: free Nasdaq Trader symbol directories only. ADR status comes only
from an explicit overlay / fixture column — never inferred from the name.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests

import config
from modules.point_in_time import universe_asof, warn_incomplete_survivorship

HISTORY_COLUMNS = (
    "ticker",
    "inception_date",
    "delist_date",
    "listing_type",
    "source",
)

NASDAQ_LISTED_URL = (
    "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
)
OTHER_LISTED_URL = (
    "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"
)
_USER_AGENT = (
    "StockQuantModel/0.1 (+https://github.com/qmcdonough1315/Stock_Quant_Model)"
)

# Name / symbol heuristics for non-common share classes (Nasdaq dump has ETF and
# test-issue flags; these catch warrants, units, preferreds, ETNs, CEFs).
_EXCLUDED_NAME_RE = re.compile(
    r"("
    r"\bETF\b|\bETN\b|\bETP\b|"
    r"exchange[\s-]?traded\s+note|"
    r"\bwarrant\b|\bunits?\b|"
    r"\bpreferred\b|\bpreference\b|\bpref\b|"
    r"closed[\s-]?end|"
    r"\btest\s+issue\b"
    r")",
    re.IGNORECASE,
)
_EXCLUDED_SYMBOL_RE = re.compile(
    r"(\$|-(P|PR|PRA|PRB|PRC|W|WS|U|UN|R)\b|\.P$|\.PR|\.W$|\.U$)",
    re.IGNORECASE,
)


def _cache_dir() -> Path:
    path = Path(config.DATA_CACHE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_history_path() -> Path:
    return _cache_dir() / "stock_universe_history.csv"


def normalize_history(frame: pd.DataFrame) -> pd.DataFrame:
    """Return history with the Phase 1 column set only."""
    missing = set(HISTORY_COLUMNS) - set(frame.columns)
    if missing:
        raise ValueError(f"universe history missing columns: {sorted(missing)}")
    out = pd.DataFrame(
        {
            "ticker": frame["ticker"].astype(str).str.strip().str.upper(),
            "inception_date": pd.to_datetime(frame["inception_date"], errors="coerce"),
            "delist_date": pd.to_datetime(frame["delist_date"], errors="coerce"),
            "listing_type": frame["listing_type"].astype(str).str.strip().str.upper(),
            "source": frame["source"].astype(str).str.strip(),
        }
    )
    out = out[out["ticker"].ne("") & out["ticker"].ne("NAN")].copy()
    allowed = {str(x).upper() for x in config.TRADABLE_LISTINGS}
    bad_type = sorted(set(out["listing_type"]) - allowed)
    if bad_type:
        raise ValueError(
            f"listing_type must be one of {sorted(allowed)}; got {bad_type}"
        )
    return out.drop_duplicates(subset="ticker", keep="first").reset_index(drop=True)


def load_universe_history(path: str | Path | None = None) -> pd.DataFrame:
    """Load a committed fixture or cached PIT history frame."""
    csv_path = Path(path) if path is not None else default_history_path()
    if not csv_path.exists():
        raise FileNotFoundError(
            f"universe history not found: {csv_path}. "
            "Pass a fixture path or run scripts/refresh_free_data.py."
        )
    return normalize_history(pd.read_csv(csv_path))


def load_adr_overlay(path: str | Path | None) -> set[str]:
    """Tickers flagged ADR by an explicit overlay CSV (column: ticker)."""
    if path is None:
        return set()
    frame = pd.read_csv(path)
    if "ticker" not in frame.columns:
        raise ValueError("ADR overlay must include a ticker column")
    return set(frame["ticker"].astype(str).str.strip().str.upper()) - {"", "NAN"}


def _is_excluded_security(symbol: str, name: str, etf_flag: str, test_flag: str) -> str | None:
    """Return an exclusion reason, or None if the row looks like a common/ADR equity."""
    if str(test_flag).strip().upper() == "Y":
        return "test_issue"
    if str(etf_flag).strip().upper() == "Y":
        return "etf_flag"
    if _EXCLUDED_SYMBOL_RE.search(symbol or ""):
        return "symbol_share_class"
    if _EXCLUDED_NAME_RE.search(name or ""):
        return "name_non_common"
    return None


def parse_nasdaq_trader_directories(
    nasdaq_text: str,
    other_text: str,
    *,
    adr_tickers: Iterable[str] | None = None,
    snapshot_date: str | pd.Timestamp | None = None,
    source: str = "nasdaq_trader",
) -> pd.DataFrame:
    """Parse Nasdaq + otherlisted dumps into a Phase 1 history frame.

    A live dump is a point-in-time *snapshot*. Without prior history, every
    surviving name gets ``inception_date = snapshot_date`` (honest: we only
    know it was listed on that day). Prefer a committed fixture history for
    research membership.
    """
    adr = {str(t).strip().upper() for t in (adr_tickers or []) if str(t).strip()}
    asof = pd.Timestamp(snapshot_date or pd.Timestamp.now("UTC").normalize())
    if asof.tzinfo is not None:
        asof = asof.tz_convert("UTC").tz_localize(None)
    asof = asof.normalize()

    rows: list[dict] = []

    nasdaq = pd.read_csv(io.StringIO(nasdaq_text), sep="|")
    nasdaq = nasdaq.loc[~nasdaq["Symbol"].astype(str).str.startswith("File Creation")].copy()
    for _, row in nasdaq.iterrows():
        symbol = str(row.get("Symbol", "")).strip().upper()
        name = str(row.get("Security Name", ""))
        reason = _is_excluded_security(
            symbol,
            name,
            str(row.get("ETF", "")),
            str(row.get("Test Issue", "")),
        )
        if reason or not symbol:
            continue
        rows.append(
            {
                "ticker": symbol,
                "inception_date": asof,
                "delist_date": pd.NaT,
                "listing_type": "ADR" if symbol in adr else "US",
                "source": source,
            }
        )

    other = pd.read_csv(io.StringIO(other_text), sep="|")
    other = other.loc[~other["ACT Symbol"].astype(str).str.startswith("File Creation")].copy()
    for _, row in other.iterrows():
        symbol = str(row.get("ACT Symbol", "")).strip().upper()
        name = str(row.get("Security Name", ""))
        reason = _is_excluded_security(
            symbol,
            name,
            str(row.get("ETF", "")),
            str(row.get("Test Issue", "")),
        )
        if reason or not symbol:
            continue
        rows.append(
            {
                "ticker": symbol,
                "inception_date": asof,
                "delist_date": pd.NaT,
                "listing_type": "ADR" if symbol in adr else "US",
                "source": source,
            }
        )

    if not rows:
        return pd.DataFrame(columns=list(HISTORY_COLUMNS))
    return normalize_history(pd.DataFrame(rows))


def fetch_nasdaq_trader_directories(
    *,
    session: requests.Session | None = None,
    timeout: int = 60,
) -> tuple[str, str]:
    """Download the free Nasdaq Trader symbol directories (network I/O)."""
    sess = session or requests.Session()
    headers = {"User-Agent": _USER_AGENT}
    nasdaq = sess.get(NASDAQ_LISTED_URL, headers=headers, timeout=timeout)
    nasdaq.raise_for_status()
    other = sess.get(OTHER_LISTED_URL, headers=headers, timeout=timeout)
    other.raise_for_status()
    return nasdaq.text, other.text


def merge_snapshot_into_history(
    prior: pd.DataFrame | None,
    snapshot: pd.DataFrame,
    *,
    snapshot_date: str | pd.Timestamp,
) -> pd.DataFrame:
    """Merge a dated Nasdaq snapshot into prior PIT history.

    - New tickers: inception_date = snapshot_date, delist blank.
    - Returning tickers that were delisted stay delisted (no resurrection).
    - Tickers present in prior as listed but missing from the snapshot get
      delist_date = snapshot_date (best-effort; still not CRSP-complete).
    - Existing inception_date is preserved for continuing names.
    """
    asof = pd.Timestamp(snapshot_date).normalize()
    snap = normalize_history(snapshot)
    if prior is None or len(prior) == 0:
        out = snap.copy()
        out["inception_date"] = asof
        return normalize_history(out)

    prev = normalize_history(prior)
    snap_tickers = set(snap["ticker"])
    prev_map = prev.set_index("ticker")
    rows: list[dict] = []

    for _, row in snap.iterrows():
        ticker = row["ticker"]
        if ticker in prev_map.index:
            old = prev_map.loc[ticker]
            if isinstance(old, pd.DataFrame):
                old = old.iloc[0]
            if pd.notna(old["delist_date"]):
                # Keep the closed record; do not resurrect from a later dump.
                rows.append(
                    {
                        "ticker": ticker,
                        "inception_date": old["inception_date"],
                        "delist_date": old["delist_date"],
                        "listing_type": row["listing_type"],
                        "source": row["source"],
                    }
                )
            else:
                rows.append(
                    {
                        "ticker": ticker,
                        "inception_date": old["inception_date"],
                        "delist_date": pd.NaT,
                        "listing_type": row["listing_type"],
                        "source": row["source"],
                    }
                )
        else:
            rows.append(
                {
                    "ticker": ticker,
                    "inception_date": asof,
                    "delist_date": pd.NaT,
                    "listing_type": row["listing_type"],
                    "source": row["source"],
                }
            )

    for ticker, old in prev_map.iterrows():
        if ticker in snap_tickers:
            continue
        delist = old["delist_date"]
        if pd.isna(delist):
            delist = asof
        rows.append(
            {
                "ticker": ticker,
                "inception_date": old["inception_date"],
                "delist_date": delist,
                "listing_type": old["listing_type"],
                "source": old["source"],
            }
        )

    return normalize_history(pd.DataFrame(rows))


def refresh_universe_from_nasdaq(
    *,
    history_path: str | Path | None = None,
    adr_overlay_path: str | Path | None = None,
    snapshot_date: str | pd.Timestamp | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Live refresh path: download Nasdaq dumps, merge, write cache.

    Intended for ``scripts/refresh_free_data.py`` only — not CI.
    """
    asof = pd.Timestamp(snapshot_date or pd.Timestamp.now("UTC").normalize())
    if asof.tzinfo is not None:
        asof = asof.tz_convert("UTC").tz_localize(None)
    asof = asof.normalize()

    nasdaq_text, other_text = fetch_nasdaq_trader_directories(session=session)
    adr = load_adr_overlay(adr_overlay_path)
    snap = parse_nasdaq_trader_directories(
        nasdaq_text,
        other_text,
        adr_tickers=adr,
        snapshot_date=asof,
    )

    path = Path(history_path) if history_path is not None else default_history_path()
    prior = None
    if path.exists():
        prior = load_universe_history(path)
    merged = merge_snapshot_into_history(prior, snap, snapshot_date=asof)

    path.parent.mkdir(parents=True, exist_ok=True)
    # Write ISO dates; blank delist stays blank for still-listed names.
    to_write = merged.copy()
    to_write["inception_date"] = pd.to_datetime(to_write["inception_date"]).dt.strftime(
        "%Y-%m-%d"
    )
    to_write["delist_date"] = pd.to_datetime(to_write["delist_date"]).dt.strftime("%Y-%m-%d")
    to_write["delist_date"] = to_write["delist_date"].fillna("")
    to_write.to_csv(path, index=False)

    snap_dir = _cache_dir() / "universe_snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    snap_path = snap_dir / f"nasdaq_{asof.strftime('%Y%m%d')}.csv"
    snap_write = snap.copy()
    snap_write["inception_date"] = asof.strftime("%Y-%m-%d")
    snap_write["delist_date"] = ""
    snap_write.to_csv(snap_path, index=False)
    return merged


def _liquidity_window(
    prices: pd.DataFrame,
    ticker: str,
    asof: pd.Timestamp,
    lookback: int,
) -> pd.DataFrame:
    """OHLCV rows for ``ticker`` with date <= asof, last ``lookback`` sessions."""
    if prices is None or prices.empty:
        return pd.DataFrame()
    frame = prices.copy()
    if "ticker" in frame.columns:
        frame = frame.loc[frame["ticker"].astype(str).str.upper() == ticker]
    if "date" in frame.columns:
        frame = frame.set_index("date")
    frame.index = pd.to_datetime(frame.index)
    if getattr(frame.index, "tz", None) is not None:
        frame.index = frame.index.tz_convert("UTC").tz_localize(None)
    frame = frame.sort_index()
    frame = frame.loc[frame.index <= asof]
    if frame.empty:
        return frame
    return frame.tail(int(lookback))


def apply_price_adv_filters(
    candidates: list[str],
    prices: pd.DataFrame,
    *,
    asof: str | pd.Timestamp,
    min_price: float | None = None,
    min_dollar_adv: float | None = None,
    lookback_days: int | None = None,
) -> tuple[list[str], pd.DataFrame]:
    """Filter candidates by last close and 20-day dollar ADV (no lookahead)."""
    asof_ts = pd.Timestamp(asof).normalize()
    min_px = float(config.MIN_PRICE_USD if min_price is None else min_price)
    min_adv = float(
        config.MIN_DOLLAR_ADV_USD if min_dollar_adv is None else min_dollar_adv
    )
    lookback = int(
        config.STOCK_LIQUIDITY_LOOKBACK_DAYS
        if lookback_days is None
        else lookback_days
    )

    eligible: list[str] = []
    audit_rows: list[dict] = []

    for ticker in candidates:
        window = _liquidity_window(prices, ticker, asof_ts, lookback)
        if len(window) < lookback:
            audit_rows.append(
                {"ticker": ticker, "reason": "missing_lookback_prices"}
            )
            continue
        if "close" not in window.columns or "volume" not in window.columns:
            audit_rows.append({"ticker": ticker, "reason": "missing_ohlcv_columns"})
            continue
        if window["close"].isna().any() or window["volume"].isna().any():
            audit_rows.append(
                {"ticker": ticker, "reason": "missing_lookback_prices"}
            )
            continue
        last_close = float(window["close"].iloc[-1])
        if last_close < min_px:
            audit_rows.append({"ticker": ticker, "reason": "below_min_price"})
            continue
        dollar_vol = (window["close"].astype(float) * window["volume"].astype(float)).mean()
        if float(dollar_vol) < min_adv:
            audit_rows.append({"ticker": ticker, "reason": "below_min_adv"})
            continue
        eligible.append(ticker)
        audit_rows.append({"ticker": ticker, "reason": "eligible"})

    audit = pd.DataFrame(audit_rows, columns=["ticker", "reason"])
    return eligible, audit


def tradable_universe_asof(
    date,
    *,
    history: pd.DataFrame | None = None,
    history_path: str | Path | None = None,
    prices: pd.DataFrame | None = None,
    warn_survivorship: bool = True,
) -> tuple[list[str], pd.DataFrame]:
    """Point-in-time tradable membership + liquidity filters.

    Always passes an explicit stock history into ``universe_asof`` so PIT never
    falls through to the missing ETF default CSV. Does not use
    ``backtest_tickers`` / ``category_for_ticker``.
    """
    if history is None:
        hist = load_universe_history(history_path)
    else:
        hist = normalize_history(history)

    if warn_survivorship:
        warn_incomplete_survivorship(
            hist[["ticker", "inception_date", "delist_date"]].copy()
        )

    allowed = {str(x).upper() for x in config.TRADABLE_LISTINGS}
    tradable = hist.loc[hist["listing_type"].isin(allowed)].copy()

    members = universe_asof(
        date,
        history=tradable[["ticker", "inception_date", "delist_date"]],
        min_listed_months=int(config.STOCK_MIN_LISTED_MONTHS),
    )

    # Optional explicit overlay: intersect when STOCK_UNIVERSE is non-empty.
    overlay = [str(t).strip().upper() for t in config.STOCK_UNIVERSE if str(t).strip()]
    if overlay:
        allowed_set = set(overlay)
        members = [t for t in members if t in allowed_set]

    # Names that failed listing_type / seasoning / delist before liquidity.
    pit_set = set(members)
    audit_pre = []
    for _, row in hist.iterrows():
        ticker = row["ticker"]
        if row["listing_type"] not in allowed:
            audit_pre.append({"ticker": ticker, "reason": "non_tradable_listing"})
        elif ticker not in pit_set and ticker not in {
            r["ticker"] for r in audit_pre
        }:
            # Seasoning / delist / not-yet-listed — detail left to PIT; tag generally.
            asof = pd.Timestamp(date).normalize()
            if pd.isna(row["inception_date"]):
                reason = "missing_inception"
            elif row["inception_date"] > (
                asof - pd.DateOffset(months=int(config.STOCK_MIN_LISTED_MONTHS))
            ):
                reason = "not_yet_seasoned"
            elif pd.notna(row["delist_date"]) and row["delist_date"] <= asof:
                reason = "delisted"
            elif overlay and ticker not in set(overlay):
                reason = "outside_stock_universe_overlay"
            else:
                reason = "not_in_asof_membership"
            audit_pre.append({"ticker": ticker, "reason": reason})

    if prices is None:
        audit = pd.DataFrame(audit_pre, columns=["ticker", "reason"])
        for ticker in members:
            audit = pd.concat(
                [audit, pd.DataFrame([{"ticker": ticker, "reason": "eligible_pending_prices"}])],
                ignore_index=True,
            )
        return members, audit

    eligible, liq_audit = apply_price_adv_filters(members, prices, asof=date)
    audit = pd.concat(
        [pd.DataFrame(audit_pre, columns=["ticker", "reason"]), liq_audit],
        ignore_index=True,
    )
    return eligible, audit
