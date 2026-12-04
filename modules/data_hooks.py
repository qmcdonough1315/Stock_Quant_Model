"""Free v1 data hooks with on-disk cache and PIT as-of joins (Phase 1).

Yahoo daily prices are the core hook. FRED/ALFRED and Ken French are thin
wrappers around vendored ``modules.point_in_time`` helpers — lag, vintage, and
as-of logic are not reimplemented here.

Network I/O lives only in ``fetch_*`` functions.
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode

import pandas as pd
import requests

import config
from modules.point_in_time import ken_french_asof, macro_asof

_USER_AGENT = (
    "StockQuantModel/0.1 (+https://github.com/qmcdonough1315/Stock_Quant_Model)"
)

FRED_SERIES_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"
KEN_FRENCH_FF5_ZIP = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
    "F-F_Research_Data_5_Factors_2x3_CSV.zip"
)
KEN_FRENCH_MOM_ZIP = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
    "F-F_Momentum_Factor_CSV.zip"
)

UNREVISED_FRED_SERIES = ("BAA10Y", "BAMLC0A0CM", "BAMLH0A0HYM2")
VINTAGE_COLUMNS = ["series_id", "date", "realtime_start", "value"]


def _cache_dir() -> Path:
    path = Path(config.DATA_CACHE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def yahoo_cache_path() -> Path:
    # CSV keeps runtime deps to yfinance + requests only (no pyarrow).
    return _cache_dir() / "yahoo_ohlcv.csv"


def fred_observations_cache_path() -> Path:
    return _cache_dir() / "fred_observations.csv"


def alfred_vintages_cache_path() -> Path:
    return _cache_dir() / "macro_vintages.csv"


def ken_french_cache_path() -> Path:
    return _cache_dir() / "fama_french_factors.csv"


def _session(session: requests.Session | None = None) -> requests.Session:
    return session or requests.Session()


# ---------------------------------------------------------------------------
# Yahoo daily OHLCV
# ---------------------------------------------------------------------------


def _normalize_yahoo_ohlcv(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame(
            columns=["date", "ticker", "open", "high", "low", "close", "volume"]
        )
    out = frame.copy()
    rename = {c: str(c).strip().lower() for c in out.columns}
    out = out.rename(columns=rename)
    if "date" not in out.columns:
        out = out.reset_index()
        if "date" not in out.columns and "index" in out.columns:
            out = out.rename(columns={"index": "date"})
        if "date" not in out.columns:
            # yfinance sometimes uses DatetimeIndex name Adj Close etc.
            out = out.rename(columns={out.columns[0]: "date"})
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    if getattr(out["date"].dt, "tz", None) is not None:
        out["date"] = out["date"].dt.tz_convert("UTC").dt.tz_localize(None)
    out["ticker"] = out["ticker"].astype(str).str.strip().str.upper()
    for col in ("open", "high", "low", "close", "volume"):
        if col not in out.columns:
            raise ValueError(f"Yahoo OHLCV missing column: {col}")
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["date", "ticker"])
    return out.sort_values(["ticker", "date"]).reset_index(drop=True)


def fetch_yahoo_ohlcv(
    tickers: Iterable[str],
    *,
    start: str = "1996-01-01",
    end: str | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Download Yahoo daily OHLCV via yfinance (network I/O)."""
    del session  # yfinance manages its own HTTP; kept for API symmetry.
    import yfinance as yf

    symbols = [str(t).strip().upper() for t in tickers if str(t).strip()]
    if not symbols:
        return _normalize_yahoo_ohlcv(pd.DataFrame())

    raw = yf.download(
        symbols,
        start=start,
        end=end,
        interval="1d",
        auto_adjust=True,
        progress=False,
        threads=False,
        group_by="ticker",
    )
    if raw is None or raw.empty:
        return _normalize_yahoo_ohlcv(pd.DataFrame())

    frames: list[pd.DataFrame] = []
    if isinstance(raw.columns, pd.MultiIndex):
        # group_by=ticker → level 0 is ticker when multiple; single ticker may differ.
        level0 = raw.columns.get_level_values(0)
        if set(symbols).intersection(set(level0)):
            for ticker in symbols:
                if ticker not in level0:
                    continue
                piece = raw[ticker].copy()
                piece["ticker"] = ticker
                frames.append(piece.reset_index())
        else:
            # Columns are field × ticker.
            for ticker in symbols:
                cols = [c for c in raw.columns if c[1] == ticker]
                if not cols:
                    continue
                piece = raw.loc[:, cols].copy()
                piece.columns = [c[0] for c in piece.columns]
                piece["ticker"] = ticker
                frames.append(piece.reset_index())
    else:
        piece = raw.copy()
        piece["ticker"] = symbols[0]
        frames.append(piece.reset_index())

    if not frames:
        return _normalize_yahoo_ohlcv(pd.DataFrame())
    return _normalize_yahoo_ohlcv(pd.concat(frames, ignore_index=True))


def load_yahoo_ohlcv(
    tickers: Iterable[str] | None = None,
    *,
    cache_path: str | Path | None = None,
    fixture_path: str | Path | None = None,
    asof: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Fixture- or cache-first Yahoo OHLCV loader (no network)."""
    path = None
    if fixture_path is not None and Path(fixture_path).exists():
        path = Path(fixture_path)
    else:
        path = Path(cache_path) if cache_path is not None else yahoo_cache_path()
        if not path.exists():
            raise FileNotFoundError(
                f"Yahoo OHLCV cache/fixture not found: {path}. "
                "Supply fixture_path or run scripts/refresh_free_data.py."
            )

    if path.suffix.lower() == ".parquet":
        # Optional local cache format; fixtures and default cache use CSV so
        # pyarrow is not a runtime requirement.
        frame = pd.read_parquet(path)
    else:
        frame = pd.read_csv(path)
    out = _normalize_yahoo_ohlcv(frame)
    if tickers is not None:
        want = {str(t).strip().upper() for t in tickers if str(t).strip()}
        out = out.loc[out["ticker"].isin(want)].copy()
    if asof is not None:
        cutoff = pd.Timestamp(asof).normalize()
        out = out.loc[out["date"] <= cutoff].copy()
    return out.reset_index(drop=True)


def save_yahoo_ohlcv(frame: pd.DataFrame, path: str | Path | None = None) -> Path:
    out_path = Path(path) if path is not None else yahoo_cache_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_yahoo_ohlcv(frame)
    if out_path.suffix.lower() == ".parquet":
        normalized.to_parquet(out_path, index=False)
    else:
        normalized.to_csv(out_path, index=False)
    return out_path


# ---------------------------------------------------------------------------
# FRED observations + ALFRED vintages
# ---------------------------------------------------------------------------


def _resolve_fred_api_key(api_key: str | None = None) -> str:
    key = api_key if api_key is not None else getattr(config, "FRED_API_KEY", "")
    if not key:
        key = os.environ.get("FRED_API_KEY", "")
    return str(key or "").strip()


def fetch_fred_observations(
    series_ids: Iterable[str] | None = None,
    *,
    start: str = "1996-01-01",
    api_key: str | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Download unrevised FRED observations (network I/O). Needs FRED_API_KEY."""
    key = _resolve_fred_api_key(api_key)
    if not key:
        raise RuntimeError("FRED_API_KEY is not set")
    ids = [str(s).strip().upper() for s in (series_ids or UNREVISED_FRED_SERIES)]
    sess = _session(session)
    rows: list[dict] = []
    for series_id in ids:
        params = {
            "series_id": series_id,
            "api_key": key,
            "file_type": "json",
            "observation_start": start,
            "sort_order": "asc",
        }
        url = f"{FRED_SERIES_OBSERVATIONS_URL}?{urlencode(params)}"
        resp = sess.get(url, headers={"User-Agent": _USER_AGENT}, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
        for obs in payload.get("observations", []):
            value = pd.to_numeric(obs.get("value"), errors="coerce")
            if pd.isna(value):
                continue
            rows.append(
                {
                    "series_id": series_id,
                    "date": obs.get("date"),
                    "realtime_start": obs.get("realtime_start") or obs.get("date"),
                    "value": float(value),
                }
            )
    return _normalize_vintages(pd.DataFrame(rows))


def fetch_alfred_vintages(
    series_ids: Iterable[str] | None = None,
    *,
    start: str = "1996-01-01",
    api_key: str | None = None,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Download ALFRED vintages with realtime_start (network I/O)."""
    key = _resolve_fred_api_key(api_key)
    if not key:
        raise RuntimeError("FRED_API_KEY is not set")
    ids = [
        str(s).strip().upper()
        for s in (series_ids or config.MACRO_VINTAGE_SERIES)
    ]
    sess = _session(session)
    rows: list[dict] = []
    # Yearly realtime windows keep payloads under FRED limits.
    start_year = pd.Timestamp(start).year
    end_year = pd.Timestamp.now("UTC").year
    for series_id in ids:
        for year in range(start_year, end_year + 1):
            rt_start = f"{year}-01-01"
            rt_end = f"{year}-12-31"
            params = {
                "series_id": series_id,
                "api_key": key,
                "file_type": "json",
                "observation_start": start,
                "realtime_start": rt_start,
                "realtime_end": rt_end,
                "output_type": 1,
                "units": "lin",
                "sort_order": "asc",
                "limit": 100000,
            }
            url = f"{FRED_SERIES_OBSERVATIONS_URL}?{urlencode(params)}"
            resp = sess.get(url, headers={"User-Agent": _USER_AGENT}, timeout=120)
            resp.raise_for_status()
            for obs in resp.json().get("observations", []):
                value = pd.to_numeric(obs.get("value"), errors="coerce")
                if pd.isna(value):
                    continue
                rows.append(
                    {
                        "series_id": series_id,
                        "date": obs.get("date"),
                        "realtime_start": obs.get("realtime_start"),
                        "value": float(value),
                    }
                )
    return _normalize_vintages(pd.DataFrame(rows))


def _normalize_vintages(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or len(frame) == 0:
        return pd.DataFrame(columns=VINTAGE_COLUMNS)
    out = frame.copy()
    for col in VINTAGE_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA
    out = out[list(VINTAGE_COLUMNS)]
    out["series_id"] = out["series_id"].astype(str).str.strip().str.upper()
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out["realtime_start"] = pd.to_datetime(out["realtime_start"], errors="coerce")
    out["value"] = pd.to_numeric(out["value"], errors="coerce")
    out = out.dropna(subset=["series_id", "date", "realtime_start", "value"])
    return out.sort_values(["series_id", "date", "realtime_start"]).reset_index(drop=True)


def load_fred_observations(
    *,
    cache_path: str | Path | None = None,
    fixture_path: str | Path | None = None,
) -> pd.DataFrame:
    """Fixture- or cache-first unrevised FRED loader (no network)."""
    if fixture_path is not None and Path(fixture_path).exists():
        path = Path(fixture_path)
    else:
        path = (
            Path(cache_path)
            if cache_path is not None
            else fred_observations_cache_path()
        )
        if not path.exists():
            raise FileNotFoundError(f"FRED observations not found: {path}")
    return _normalize_vintages(pd.read_csv(path))


def load_alfred_vintages(
    *,
    cache_path: str | Path | None = None,
    fixture_path: str | Path | None = None,
) -> pd.DataFrame:
    """Fixture- or cache-first ALFRED vintage loader (no network)."""
    if fixture_path is not None and Path(fixture_path).exists():
        path = Path(fixture_path)
    else:
        path = (
            Path(cache_path)
            if cache_path is not None
            else alfred_vintages_cache_path()
        )
        if not path.exists():
            raise FileNotFoundError(f"ALFRED vintages not found: {path}")
    return _normalize_vintages(pd.read_csv(path))


def save_fred_observations(
    frame: pd.DataFrame, path: str | Path | None = None
) -> Path:
    out_path = Path(path) if path is not None else fred_observations_cache_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _normalize_vintages(frame).to_csv(out_path, index=False)
    return out_path


def save_alfred_vintages(frame: pd.DataFrame, path: str | Path | None = None) -> Path:
    out_path = Path(path) if path is not None else alfred_vintages_cache_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _normalize_vintages(frame).to_csv(out_path, index=False)
    return out_path


def macro_market_frame(observations: pd.DataFrame) -> pd.DataFrame:
    """Wide unrevised FRED market frame keyed by observation date.

    Column names follow ``config.MACRO_FRED_SERIES`` for the three credit series.
    """
    frame = _normalize_vintages(observations)
    unrevised = set(UNREVISED_FRED_SERIES)
    frame = frame.loc[frame["series_id"].isin(unrevised)].copy()
    if frame.empty:
        return pd.DataFrame()
    frame["column"] = frame["series_id"].map(config.MACRO_FRED_SERIES)
    wide = (
        frame.dropna(subset=["column"])
        .pivot_table(index="date", columns="column", values="value", aggfunc="last")
        .sort_index()
    )
    return wide


def macro_asof_decision(
    *,
    vintages: pd.DataFrame,
    current_date,
    observations: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Join macro through vendored ``macro_asof`` only."""
    market = None if observations is None else macro_market_frame(observations)
    return macro_asof(vintages, current_date, market=market)


# ---------------------------------------------------------------------------
# Ken French FF5 + momentum
# ---------------------------------------------------------------------------


def _parse_ken_french_monthly_csv(csv_bytes: bytes) -> pd.DataFrame:
    text = csv_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith(","):
            continue
        cols = [c.strip() for c in stripped.split(",")[1:]]
        joined = "|".join(cols).lower()
        if "mkt-rf" in joined or joined.startswith("mom"):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("Could not locate Ken French monthly header row")

    header = [c.strip() for c in lines[header_idx].split(",")]
    rows: list[list[str]] = []
    for line in lines[header_idx + 1 :]:
        if not line.strip():
            break
        rows.append([c.strip() for c in line.split(",")])

    df = pd.DataFrame(rows, columns=header)
    date_col = df.columns[0]
    df[date_col] = pd.to_datetime(df[date_col], format="%Y%m")
    df = df.set_index(date_col)
    for col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(how="all")


def _factors_from_zip_bytes(ff5_zip: bytes, mom_zip: bytes) -> pd.DataFrame:
    def _first_csv(zbytes: bytes) -> bytes:
        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not names:
                raise ValueError("Ken French zip contained no CSV")
            return zf.read(names[0])

    ff5 = _parse_ken_french_monthly_csv(_first_csv(ff5_zip))
    mom = _parse_ken_french_monthly_csv(_first_csv(mom_zip))
    factors = ff5.join(mom, how="inner").rename(
        columns={"Mkt-RF": "Mkt_RF", "Mom   ": "WML", "Mom": "WML"}
    )
    rename_mom = {
        c: "WML" for c in factors.columns if c.strip().lower().startswith("mom")
    }
    if rename_mom:
        factors = factors.rename(columns=rename_mom)
    factors = factors / 100.0
    factors.index = pd.to_datetime(factors.index).to_period("M")
    keep = [c for c in config.TARGET_FACTORS if c in factors.columns]
    return factors[keep].sort_index()


def fetch_ken_french_factors(
    *,
    session: requests.Session | None = None,
) -> pd.DataFrame:
    """Download Ken French FF5 + momentum zips (network I/O)."""
    sess = _session(session)
    headers = {"User-Agent": _USER_AGENT}
    ff5 = sess.get(KEN_FRENCH_FF5_ZIP, headers=headers, timeout=120)
    ff5.raise_for_status()
    mom = sess.get(KEN_FRENCH_MOM_ZIP, headers=headers, timeout=120)
    mom.raise_for_status()
    return _factors_from_zip_bytes(ff5.content, mom.content)


def _normalize_ken_french(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if "Date" in out.columns:
        out["Date"] = pd.to_datetime(out["Date"])
        out = out.set_index("Date")
    if not isinstance(out.index, pd.PeriodIndex):
        out.index = pd.to_datetime(out.index).to_period("M")
    legacy = {
        "Mkt-RF": "Mkt_RF",
        "Mom": "WML",
        "Mom   ": "WML",
        "Beta_Mkt": "Mkt_RF",
        "Beta_SMB": "SMB",
        "Beta_HML": "HML",
        "Beta_RMW": "RMW",
        "Beta_CMA": "CMA",
        "Beta_WML": "WML",
    }
    out = out.rename(columns={k: v for k, v in legacy.items() if k in out.columns})
    keep = [c for c in config.TARGET_FACTORS if c in out.columns]
    return out[keep].sort_index()


def load_ken_french_factors(
    *,
    cache_path: str | Path | None = None,
    fixture_path: str | Path | None = None,
) -> pd.DataFrame:
    """Fixture- or cache-first Ken French loader (no network)."""
    if fixture_path is not None and Path(fixture_path).exists():
        path = Path(fixture_path)
    else:
        path = Path(cache_path) if cache_path is not None else ken_french_cache_path()
        if not path.exists():
            raise FileNotFoundError(f"Ken French cache/fixture not found: {path}")
    raw = pd.read_csv(path, index_col=0)
    return _normalize_ken_french(raw)


def save_ken_french_factors(
    frame: pd.DataFrame, path: str | Path | None = None
) -> Path:
    out_path = Path(path) if path is not None else ken_french_cache_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_ken_french(frame)
    to_write = normalized.copy()
    to_write.index = to_write.index.astype(str)
    to_write.to_csv(out_path)
    return out_path


def ken_french_asof_decision(factors: pd.DataFrame, asof) -> pd.DataFrame:
    """Slice factors through vendored ``ken_french_asof`` only."""
    return ken_french_asof(factors, asof)
