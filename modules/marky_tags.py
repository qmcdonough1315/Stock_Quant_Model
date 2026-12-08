"""Marky thesis / scorecard label loader (Phase 4) — fixtures and local CSVs only."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import config

REQUIRED_COLUMNS = ("thesis_id", "thesis_name", "as_of", "status_ordinal")
OPTIONAL_COLUMNS = ("note", "tickers")

# Align with ETF ``scripts/marky_labels.py`` status_ordinal mapping:
# working = 1, too early / open = 0, not working = -1, falsified = -2
STATUS_ORDINAL_MEANING = {
    1: "working / confirmed positive",
    0: "open / too early",
    -1: "not working",
    -2: "falsified",
}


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


def validate_marky_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalize a Marky label table; fail loudly on bad rows."""
    if frame is None or frame.empty:
        raise ValueError("marky labels table is empty")

    missing_cols = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing_cols:
        raise ValueError(f"marky labels missing columns: {missing_cols}")

    out = frame.copy()
    for col in OPTIONAL_COLUMNS:
        if col not in out.columns:
            out[col] = ""

    rows: list[dict] = []
    for i, row in out.iterrows():
        row_number = int(i) + 2  # CSV header + 1-based
        raw_id = row["thesis_id"]
        if raw_id is None or (isinstance(raw_id, float) and pd.isna(raw_id)):
            thesis_id = ""
        else:
            thesis_id = str(raw_id).strip()
        if not thesis_id:
            raise ValueError(f"marky labels row={row_number}: empty thesis_id")

        raw_name = row["thesis_name"]
        if raw_name is None or (isinstance(raw_name, float) and pd.isna(raw_name)):
            thesis_name = ""
        else:
            thesis_name = str(raw_name).strip()
        if not thesis_name:
            raise ValueError(f"marky labels thesis_id={thesis_id!r}: empty thesis_name")

        as_of = pd.to_datetime(row["as_of"], errors="coerce")
        if pd.isna(as_of):
            raise ValueError(f"marky labels thesis_id={thesis_id!r}: invalid as_of")

        try:
            status_ordinal = int(row["status_ordinal"])
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"marky labels thesis_id={thesis_id!r}: status_ordinal must be int"
            ) from exc

        raw_tickers = row.get("tickers", "")
        if raw_tickers is None or (isinstance(raw_tickers, float) and pd.isna(raw_tickers)):
            raw_tickers = ""
        tickers = parse_tickers(str(raw_tickers))

        note_raw = row.get("note", "")
        if note_raw is None or (isinstance(note_raw, float) and pd.isna(note_raw)):
            note = ""
        else:
            note = str(note_raw).strip()

        rows.append(
            {
                "thesis_id": thesis_id,
                "thesis_name": thesis_name,
                "as_of": as_of.normalize(),
                "status_ordinal": status_ordinal,
                "note": note,
                "tickers": tickers,
                "tickers_raw": str(raw_tickers).strip(),
            }
        )

    return pd.DataFrame(rows).reset_index(drop=True)


def load_marky_labels(path: str | Path | None = None) -> pd.DataFrame:
    """Load and validate Marky labels CSV (no network)."""
    csv_path = Path(path) if path is not None else Path(config.MARKY_LABELS_PATH)
    if not csv_path.exists():
        seed = Path(config.MARKY_LABELS_SEED_PATH)
        if csv_path != seed and seed.exists():
            csv_path = seed
        else:
            raise FileNotFoundError(f"marky labels not found: {csv_path}")
    raw = pd.read_csv(csv_path)
    return validate_marky_frame(raw)


def latest_marky_asof(
    frame: pd.DataFrame,
    as_of: str | pd.Timestamp,
) -> pd.DataFrame:
    """Keep the latest ``as_of <= t`` row per ``thesis_id``."""
    if frame is None or frame.empty:
        return pd.DataFrame(
            columns=[
                "thesis_id",
                "thesis_name",
                "as_of",
                "status_ordinal",
                "note",
                "tickers",
                "tickers_raw",
            ]
        )
    cutoff = pd.Timestamp(as_of).normalize()
    eligible = frame.loc[frame["as_of"] <= cutoff].copy()
    if eligible.empty:
        return eligible.reset_index(drop=True)
    eligible = eligible.sort_values(["thesis_id", "as_of"])
    latest = eligible.groupby("thesis_id", as_index=False).tail(1)
    return latest.reset_index(drop=True)
