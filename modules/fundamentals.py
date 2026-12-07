"""SEC EDGAR companyfacts (XBRL) loaders with point-in-time as-of joins (Phase 2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests

import config
from modules import cik_map

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"


def companyfacts_cache_path(cik: str) -> Path:
    cik_norm = cik_map._format_cik(int(str(cik).lstrip("0") or "0"))
    return Path(config.EDGAR_CACHE_DIR) / "companyfacts" / f"CIK{cik_norm}.json"


def _allowed_tags() -> set[str]:
    return {str(t) for t in getattr(config, "EDGAR_FACT_TAGS", ())}


def facts_long_from_companyfacts(payload: dict) -> pd.DataFrame:
    """Explode companyfacts JSON to long rows for the configured tag allowlist."""
    tags = _allowed_tags()
    facts = payload.get("facts", {}).get("us-gaap", {})
    rows: list[dict] = []
    for tag, body in facts.items():
        if tag not in tags:
            continue
        units = body.get("units", {})
        for unit, entries in units.items():
            for entry in entries or []:
                val = entry.get("val")
                if val is None:
                    continue
                rows.append(
                    {
                        "tag": tag,
                        "unit": str(unit),
                        "end": entry.get("end"),
                        "filed": entry.get("filed"),
                        "val": float(val),
                        "fy": entry.get("fy"),
                        "fp": entry.get("fp"),
                        "form": entry.get("form"),
                    }
                )
    if not rows:
        return pd.DataFrame(
            columns=["tag", "unit", "end", "filed", "val", "fy", "fp", "form"]
        )
    out = pd.DataFrame(rows)
    out["end"] = pd.to_datetime(out["end"], errors="coerce")
    out["filed"] = pd.to_datetime(out["filed"], errors="coerce")
    out["val"] = pd.to_numeric(out["val"], errors="coerce")
    out = out.dropna(subset=["tag", "filed", "val"])
    return out.sort_values(["tag", "filed", "end"]).reset_index(drop=True)


def latest_facts_asof(long_facts: pd.DataFrame, as_of: str | pd.Timestamp) -> pd.DataFrame:
    """Pick the latest filing per tag known on or before as_of.

    Point-in-time rule: use filing date ``filed`` only (not period ``end``) so a
    decision at *t* never sees facts filed after *t*, even if the fiscal period
    ended earlier.
    """
    if long_facts is None or long_facts.empty:
        return pd.DataFrame(columns=["tag", "unit", "end", "filed", "val"])
    cutoff = pd.Timestamp(as_of).normalize()
    frame = long_facts.loc[long_facts["filed"] <= cutoff].copy()
    if frame.empty:
        return pd.DataFrame(columns=["tag", "unit", "end", "filed", "val"])
    frame = frame.sort_values(["tag", "filed", "end"])
    latest = frame.groupby("tag", as_index=False).tail(1)
    return latest.reset_index(drop=True)


def load_companyfacts(
    cik: str,
    *,
    cache_path: str | Path | None = None,
    fixture_path: str | Path | None = None,
) -> dict:
    """Fixture- or cache-first companyfacts JSON loader (no network)."""
    if fixture_path is not None and Path(fixture_path).exists():
        path = Path(fixture_path)
    else:
        path = Path(cache_path) if cache_path is not None else companyfacts_cache_path(cik)
        if not path.exists():
            raise FileNotFoundError(f"companyfacts not found for CIK {cik}: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_companyfacts(
    cik: str,
    *,
    session: requests.Session | None = None,
) -> dict:
    """Download companyfacts for one CIK (network). Refuses without SEC_USER_AGENT."""
    if not cik_map.sec_user_agent_ok_for_live():
        raise RuntimeError(
            "SEC_USER_AGENT is unset or still the placeholder; set a fair-access "
            "contact string before live SEC fetches."
        )
    cik_norm = cik_map._format_cik(int(str(cik).lstrip("0") or "0"))
    url = COMPANYFACTS_URL.format(cik=cik_norm)
    sess = session or requests.Session()
    resp = sess.get(url, headers=cik_map._sec_headers(), timeout=120)
    resp.raise_for_status()
    return resp.json()


def save_companyfacts(payload: dict, path: str | Path | None = None, *, cik: str | None = None) -> Path:
    out_path = Path(path) if path is not None else companyfacts_cache_path(
        cik or str(payload.get("cik", "0"))
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload), encoding="utf-8")
    return out_path


def _tag_value(latest: pd.DataFrame, tag: str) -> float | None:
    rows = latest.loc[latest["tag"] == tag, "val"]
    if rows.empty:
        return None
    return float(rows.iloc[-1])


def fundamentals_row_from_facts(
    ticker: str,
    *,
    cik: str,
    long_facts: pd.DataFrame,
    as_of: str | pd.Timestamp,
) -> dict:
    """Build one fundamentals row for (ticker, as_of) with audit metadata."""
    latest = latest_facts_asof(long_facts, as_of)
    want = _allowed_tags()
    have = set(latest["tag"].tolist()) if not latest.empty else set()
    missing = sorted(want - have)

    equity = _tag_value(latest, "StockholdersEquity")
    assets = _tag_value(latest, "Assets")
    liabilities = _tag_value(latest, "Liabilities")
    shares = _tag_value(latest, "EntityCommonStockSharesOutstanding")
    operating = _tag_value(latest, "OperatingIncomeLoss")
    net_income = _tag_value(latest, "NetIncomeLoss")

    liabilities_to_equity = None
    if equity is not None and equity != 0 and liabilities is not None:
        liabilities_to_equity = float(liabilities) / float(equity)

    return {
        "ticker": str(ticker).upper(),
        "cik": cik,
        "as_of": pd.Timestamp(as_of).normalize(),
        "book_equity_usd": equity,
        "assets_usd": assets,
        "liabilities_usd": liabilities,
        "shares_outstanding": shares,
        "operating_income_usd": operating,
        "net_income_usd": net_income,
        "liabilities_to_equity": liabilities_to_equity,
        "missing_fact_tags": ";".join(missing) if missing else "",
    }


def load_fundamentals_for_tickers(
    ticker_cik: pd.DataFrame,
    *,
    as_of: str | pd.Timestamp,
    facts_dir: str | Path | None = None,
) -> pd.DataFrame:
    """Load as-of fundamentals for resolved (ticker, cik) pairs from fixtures/cache."""
    root = Path(facts_dir) if facts_dir is not None else Path(config.EDGAR_CACHE_DIR) / "companyfacts"
    rows: list[dict] = []
    for _, pair in ticker_cik.iterrows():
        ticker = pair["ticker"]
        cik = pair["cik"]
        cik_norm = cik_map._format_cik(int(str(cik).lstrip("0") or "0"))
        candidates = [
            root / f"{ticker}_CIK{cik_norm}.json",
            root / f"CIK{cik_norm}.json",
        ]
        path = next((p for p in candidates if p.exists()), None)
        if path is None:
            long_facts = pd.DataFrame(
                columns=["tag", "unit", "end", "filed", "val", "fy", "fp", "form"]
            )
        else:
            payload = load_companyfacts(cik, fixture_path=path)
            long_facts = facts_long_from_companyfacts(payload)
        rows.append(
            fundamentals_row_from_facts(ticker, cik=str(cik), long_facts=long_facts, as_of=as_of)
        )
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)