"""Cher supply-chain theme ↔ ticker tags (Phase 4) — fixtures and local CSVs only."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import config
from modules.marky_tags import parse_tickers

REQUIRED_COLUMNS = ("tag_id", "theme", "tickers", "as_of", "source")
OPTIONAL_COLUMNS = ("notes",)


def validate_cher_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalize a Cher tag table; fail loudly on bad rows."""
    if frame is None or frame.empty:
        raise ValueError("cher tags table is empty")

    missing_cols = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing_cols:
        raise ValueError(f"cher tags missing columns: {missing_cols}")

    out = frame.copy()
    for col in OPTIONAL_COLUMNS:
        if col not in out.columns:
            out[col] = ""

    rows: list[dict] = []
    for i, row in out.iterrows():
        row_number = int(i) + 2
        tag_id = str(row["tag_id"] or "").strip()
        if not tag_id:
            raise ValueError(f"cher tags row={row_number}: empty tag_id")

        theme = str(row["theme"] or "").strip()
        if not theme:
            raise ValueError(f"cher tags tag_id={tag_id!r}: empty theme")

        as_of = pd.to_datetime(row["as_of"], errors="coerce")
        if pd.isna(as_of):
            raise ValueError(f"cher tags tag_id={tag_id!r}: invalid as_of")

        raw_tickers = row["tickers"]
        if raw_tickers is None or (isinstance(raw_tickers, float) and pd.isna(raw_tickers)):
            raw_tickers = ""
        tickers = parse_tickers(str(raw_tickers))
        if not tickers:
            raise ValueError(f"cher tags tag_id={tag_id!r}: empty tickers")

        source = str(row["source"] or "").strip()
        if not source:
            raise ValueError(f"cher tags tag_id={tag_id!r}: empty source")

        rows.append(
            {
                "tag_id": tag_id,
                "theme": theme,
                "tickers": tickers,
                "tickers_raw": str(raw_tickers).strip(),
                "as_of": as_of.normalize(),
                "source": source,
                "notes": str(row.get("notes") or "").strip(),
            }
        )

    return pd.DataFrame(rows).reset_index(drop=True)


def load_cher_tags(path: str | Path | None = None) -> pd.DataFrame:
    """Load and validate Cher tags CSV (no network)."""
    csv_path = Path(path) if path is not None else Path(config.CHER_TAGS_PATH)
    if not csv_path.exists():
        seed = Path(config.CHER_TAGS_SEED_PATH)
        if csv_path != seed and seed.exists():
            csv_path = seed
        else:
            raise FileNotFoundError(f"cher tags not found: {csv_path}")
    raw = pd.read_csv(csv_path)
    return validate_cher_frame(raw)


def cher_asof(frame: pd.DataFrame, as_of: str | pd.Timestamp) -> pd.DataFrame:
    """Keep Cher tag rows with ``as_of <= t``."""
    if frame is None or frame.empty:
        return pd.DataFrame(
            columns=[
                "tag_id",
                "theme",
                "tickers",
                "tickers_raw",
                "as_of",
                "source",
                "notes",
            ]
        )
    cutoff = pd.Timestamp(as_of).normalize()
    return frame.loc[frame["as_of"] <= cutoff].copy().reset_index(drop=True)


def explode_cher_tickers(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per (tag_id, ticker) from Cher tag lists."""
    if frame is None or frame.empty:
        return pd.DataFrame(
            columns=[
                "tag_id",
                "theme",
                "ticker",
                "as_of",
                "source",
                "notes",
            ]
        )
    rows: list[dict] = []
    for _, row in frame.iterrows():
        for ticker in row["tickers"]:
            rows.append(
                {
                    "tag_id": row["tag_id"],
                    "theme": row["theme"],
                    "ticker": ticker,
                    "as_of": row["as_of"],
                    "source": row["source"],
                    "notes": row.get("notes", ""),
                }
            )
    return pd.DataFrame(rows).reset_index(drop=True)
