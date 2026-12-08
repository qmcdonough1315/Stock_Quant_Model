"""Catalyst calendar loader (Phase 3) — dated events linked to US/ADR tickers."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import config

REQUIRED_COLUMNS = ("event_id", "event_date", "title", "tickers", "source")
OPTIONAL_COLUMNS = ("notes", "region", "theme")


def _row_label(row: pd.Series, row_number: int) -> str:
    eid = str(row.get("event_id", "") or "").strip()
    return f"event_id={eid!r}" if eid else f"row={row_number}"


def parse_tickers(raw: str) -> list[str]:
    """Split pipe- or semicolon-separated tickers; normalize to uppercase."""
    text = str(raw or "").strip()
    if not text:
        return []
    if "|" in text:
        parts = text.split("|")
    elif ";" in text:
        parts = text.split(";")
    else:
        parts = [text]
    return [p.strip().upper() for p in parts if p.strip()]


def validate_calendar_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalize a catalyst calendar table; fail loudly on bad rows."""
    if frame is None or frame.empty:
        raise ValueError("catalyst calendar is empty")

    missing_cols = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing_cols:
        raise ValueError(f"catalyst calendar missing columns: {missing_cols}")

    out = frame.copy()
    for col in OPTIONAL_COLUMNS:
        if col not in out.columns:
            out[col] = ""

    rows: list[dict] = []
    for i, row in out.iterrows():
        label = _row_label(row, int(i) + 2)  # +2 ≈ CSV header + 1-based
        event_id = str(row["event_id"] or "").strip()
        if not event_id:
            raise ValueError(f"catalyst calendar {label}: empty event_id")

        event_date = pd.to_datetime(row["event_date"], errors="coerce")
        if pd.isna(event_date):
            raise ValueError(f"catalyst calendar {label}: invalid event_date")

        title = str(row["title"] or "").strip()
        if not title:
            raise ValueError(f"catalyst calendar {label}: empty title")

        raw_tickers = row["tickers"]
        if raw_tickers is None or (isinstance(raw_tickers, float) and pd.isna(raw_tickers)):
            raw_tickers = ""
        tickers = parse_tickers(str(raw_tickers))
        if not tickers:
            raise ValueError(f"catalyst calendar {label}: empty tickers")

        source = str(row["source"] or "").strip()
        if not source:
            raise ValueError(f"catalyst calendar {label}: empty source")

        rows.append(
            {
                "event_id": event_id,
                "event_date": event_date.normalize(),
                "title": title,
                "tickers": tickers,
                "tickers_raw": str(raw_tickers).strip(),
                "source": source,
                "notes": str(row.get("notes") or "").strip(),
                "region": str(row.get("region") or "").strip(),
                "theme": str(row.get("theme") or "").strip(),
            }
        )

    normalized = pd.DataFrame(rows)
    dupes = normalized["event_id"].duplicated(keep=False)
    if dupes.any():
        bad = sorted(normalized.loc[dupes, "event_id"].unique())
        raise ValueError(f"duplicate event_id in catalyst calendar: {bad}")

    return normalized.reset_index(drop=True)


def load_catalyst_calendar(path: str | Path | None = None) -> pd.DataFrame:
    """Load and validate the catalyst calendar CSV (no network)."""
    csv_path = Path(path) if path is not None else Path(config.CATALYST_CALENDAR_PATH)
    if not csv_path.exists():
        seed = Path(config.CATALYST_CALENDAR_SEED_PATH)
        if csv_path != seed and seed.exists():
            csv_path = seed
        else:
            raise FileNotFoundError(f"catalyst calendar not found: {csv_path}")
    raw = pd.read_csv(csv_path)
    return validate_calendar_frame(raw)