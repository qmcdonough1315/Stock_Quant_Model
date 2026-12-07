"""SEC company_tickers.json → ticker↔CIK map with point-in-time snapshots (Phase 2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests

import config

SEC_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_USER_AGENT_FALLBACK = (
    "StockQuantModel/0.1 (+https://github.com/qmcdonough1315/Stock_Quant_Model)"
)


def _edgar_dir() -> Path:
    path = Path(config.EDGAR_CACHE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def company_tickers_cache_path(as_of: str | pd.Timestamp) -> Path:
    day = pd.Timestamp(as_of).normalize().strftime("%Y%m%d")
    return _edgar_dir() / f"company_tickers_{day}.json"


def _sec_headers() -> dict[str, str]:
    agent = getattr(config, "SEC_USER_AGENT", "") or ""
    if not agent or agent == getattr(config, "_SEC_USER_AGENT_PLACEHOLDER", ""):
        return {"User-Agent": _USER_AGENT_FALLBACK}
    return {"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}


def sec_user_agent_ok_for_live() -> bool:
    """Return False when live SEC pulls must be refused (unset or placeholder)."""
    agent = getattr(config, "SEC_USER_AGENT", "").strip()
    placeholder = getattr(config, "_SEC_USER_AGENT_PLACEHOLDER", "").strip()
    return bool(agent) and agent != placeholder


def parse_company_tickers_payload(payload: dict | list) -> pd.DataFrame:
    """Normalize SEC company_tickers.json to ticker, cik, title."""
    rows: list[dict] = []
    if isinstance(payload, dict):
        items = payload.values()
    else:
        items = payload
    for item in items:
        if not isinstance(item, dict):
            continue
        ticker = str(item.get("ticker", "")).strip().upper()
        cik_raw = item.get("cik_str", item.get("cik"))
        if not ticker or cik_raw is None:
            continue
        cik = _format_cik(int(cik_raw))
        rows.append(
            {
                "ticker": ticker,
                "cik": cik,
                "title": str(item.get("title", "")).strip(),
            }
        )
    if not rows:
        return pd.DataFrame(columns=["ticker", "cik", "title"])
    out = pd.DataFrame(rows).drop_duplicates(subset="ticker", keep="first")
    return out.sort_values("ticker").reset_index(drop=True)


def _format_cik(cik_int: int) -> str:
    return f"{int(cik_int):010d}"


def load_company_tickers_snapshot(
    path: str | Path,
    *,
    as_of: str | pd.Timestamp,
) -> pd.DataFrame:
    """Load a dated company_tickers JSON fixture or cache file (no network)."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"company_tickers snapshot not found: {p}")
    payload = json.loads(p.read_text(encoding="utf-8"))
    frame = parse_company_tickers_payload(payload)
    frame["map_as_of"] = pd.Timestamp(as_of).normalize()
    return frame


def list_dated_company_ticker_snapshots(
    cache_dir: str | Path | None = None,
) -> list[tuple[pd.Timestamp, Path]]:
    """Return (as_of, path) for dated cache files map_as_of ≤ decision date."""
    root = Path(cache_dir) if cache_dir is not None else _edgar_dir()
    if not root.exists():
        return []
    pattern = re.compile(r"^company_tickers_(\d{8})\.json$")
    found: list[tuple[pd.Timestamp, Path]] = []
    for path in root.iterdir():
        m = pattern.match(path.name)
        if m:
            found.append((pd.Timestamp(m.group(1)).normalize(), path))
    return sorted(found, key=lambda x: x[0])


def select_company_tickers_asof(
    decision_date: str | pd.Timestamp,
    *,
    cache_dir: str | Path | None = None,
    explicit_path: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.Timestamp | None]:
    """Pick the newest ticker map snapshot with map_as_of ≤ decision_date."""
    if explicit_path is not None:
        p = Path(explicit_path)
        day_match = re.search(r"(\d{8})", p.name)
        as_of = pd.Timestamp(day_match.group(1)) if day_match else pd.Timestamp(decision_date)
        return load_company_tickers_snapshot(p, as_of=as_of), pd.Timestamp(as_of).normalize()

    decision = pd.Timestamp(decision_date).normalize()
    candidates = [
        (day, path)
        for day, path in list_dated_company_ticker_snapshots(cache_dir)
        if day <= decision
    ]
    if not candidates:
        raise FileNotFoundError(
            f"No company_tickers snapshot on or before {decision.date()} under "
            f"{cache_dir or _edgar_dir()}"
        )
    snap_day, snap_path = candidates[-1]
    return load_company_tickers_snapshot(snap_path, as_of=snap_day), snap_day


def fetch_company_tickers(
    *,
    session: requests.Session | None = None,
    as_of: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Download SEC company_tickers.json (network). Refuses without a real User-Agent."""
    if not sec_user_agent_ok_for_live():
        raise RuntimeError(
            "SEC_USER_AGENT is unset or still the placeholder; set a fair-access "
            "contact string before live SEC fetches."
        )
    sess = session or requests.Session()
    resp = sess.get(SEC_COMPANY_TICKERS_URL, headers=_sec_headers(), timeout=60)
    resp.raise_for_status()
    frame = parse_company_tickers_payload(resp.json())
    snap_date = pd.Timestamp(as_of or pd.Timestamp.now("UTC")).normalize()
    frame["map_as_of"] = snap_date
    return frame


def save_company_tickers_snapshot(frame: pd.DataFrame, path: str | Path | None = None) -> Path:
    out_path = Path(path) if path is not None else company_tickers_cache_path(
        frame["map_as_of"].iloc[0] if len(frame) else pd.Timestamp.now()
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = frame.drop(columns=["map_as_of"], errors="ignore")
    payload = {
        str(i): {"cik_str": int(r.cik), "ticker": r.ticker, "title": r.title}
        for i, r in rows.iterrows()
    }
    out_path.write_text(json.dumps(payload), encoding="utf-8")
    return out_path


def lookup_cik(
    tickers: Iterable[str],
    *,
    decision_date: str | pd.Timestamp,
    history: pd.DataFrame | None = None,
    map_frame: pd.DataFrame | None = None,
    map_path: str | Path | None = None,
    cache_dir: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Resolve CIK per ticker at decision_date with ADR gating.

    Returns (resolved ticker,cik), (audit ticker,reason) for misses.
    """
    decision = pd.Timestamp(decision_date).normalize()
    if map_frame is None:
        map_frame, _ = select_company_tickers_asof(
            decision, cache_dir=cache_dir, explicit_path=map_path
        )
    m = map_frame.drop(columns=["map_as_of"], errors="ignore").set_index("ticker")

    listing_by_ticker: dict[str, str] = {}
    if history is not None and len(history) > 0:
        hist = history.copy()
        hist["ticker"] = hist["ticker"].astype(str).str.upper()
        listing_by_ticker = hist.set_index("ticker")["listing_type"].astype(str).str.upper().to_dict()

    resolved: list[dict] = []
    audit: list[dict] = []

    for raw in tickers:
        ticker = str(raw).strip().upper()
        if not ticker:
            continue
        listing = listing_by_ticker.get(ticker, "US")
        if listing == "ADR":
            # ADR names only resolve when explicitly ADR in universe and SEC has CIK.
            if ticker not in m.index:
                audit.append({"ticker": ticker, "reason": "adr_no_cik"})
                continue
        if ticker not in m.index:
            audit.append({"ticker": ticker, "reason": "no_cik"})
            continue
        row = m.loc[ticker]
        cik = row["cik"] if not isinstance(row, pd.DataFrame) else row.iloc[0]["cik"]
        resolved.append({"ticker": ticker, "cik": str(cik)})

    return (
        pd.DataFrame(resolved, columns=["ticker", "cik"]),
        pd.DataFrame(audit, columns=["ticker", "reason"]),
    )