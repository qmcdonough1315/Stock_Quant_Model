"""Report-only Marky × Cher × screen × catalyst intersection (Phase 4).

Sorting is display-only (thesis_id, theme, ticker). No weights, ranks that
imply a trade, or buy/sell language.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

import config
from modules import catalyst_calendar, cher_tags, marky_tags, screens

OUTPUT_COLUMNS = (
    "thesis_id",
    "thesis_name",
    "status_ordinal",
    "tag_id",
    "theme",
    "ticker",
    "screen_pass",
    "catalyst_event_ids",
    "reasons",
)

_MISSING_SCREEN_HINTS = (
    "missing_fundamentals",
    "missing_fact:",
    "missing_price",
    "missing_shares",
    "missing_book_equity",
    "missing_market_cap",
    "missing_leverage_inputs",
    "missing_book_to_market",
    "no_cik",
)


def _screen_lookup(screen_df: pd.DataFrame | None) -> dict[str, dict]:
    if screen_df is None or screen_df.empty:
        return {}
    out: dict[str, dict] = {}
    for _, row in screen_df.iterrows():
        ticker = str(row.get("ticker", "") or "").strip().upper()
        if not ticker:
            continue
        reasons = str(row.get("reasons") or "").strip()
        passed = row.get("pass")
        # Missing inputs → null screen_pass (auditable), not a hard fail signal.
        missing = any(h in reasons for h in _MISSING_SCREEN_HINTS)
        if missing or passed is None or (isinstance(passed, float) and pd.isna(passed)):
            screen_pass = None
        else:
            screen_pass = bool(passed)
        out[ticker] = {"screen_pass": screen_pass, "reasons": reasons}
    return out


def _catalyst_index(calendar: pd.DataFrame | None) -> dict[str, list[str]]:
    if calendar is None or calendar.empty:
        return {}
    index: dict[str, list[str]] = {}
    for _, row in calendar.iterrows():
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            continue
        tickers = row.get("tickers") or []
        if isinstance(tickers, str):
            tickers = catalyst_calendar.parse_tickers(tickers)
        for ticker in tickers:
            index.setdefault(str(ticker).upper(), [])
            if event_id not in index[str(ticker).upper()]:
                index[str(ticker).upper()].append(event_id)
    for ticker in index:
        index[ticker] = sorted(index[ticker])
    return index


def _reason_parts(*parts: str) -> str:
    cleaned = [p.strip() for p in parts if p and str(p).strip()]
    # De-dupe while preserving order.
    seen: set[str] = set()
    ordered: list[str] = []
    for part in cleaned:
        for bit in part.split(";"):
            bit = bit.strip()
            if bit and bit not in seen:
                seen.add(bit)
                ordered.append(bit)
    return ";".join(ordered)


def build_thesis_intersection(
    as_of: str | pd.Timestamp | None = None,
    *,
    marky_path: str | Path | None = None,
    cher_path: str | Path | None = None,
    calendar_path: str | Path | None = None,
    marky: pd.DataFrame | None = None,
    cher: pd.DataFrame | None = None,
    calendar: pd.DataFrame | None = None,
    screen_results: pd.DataFrame | None = None,
    run_screens: bool = False,
    screen_kwargs: dict | None = None,
) -> pd.DataFrame:
    """Join latest Marky labels, Cher tags, optional screens, and catalyst links.

    Grain: one row per (thesis_id, tag_id|None, ticker). Marky theses with
    named tickers left-join Cher tags on ticker. Theses without tickers join
    via Cher tag expansion. Marky tickers absent from Cher appear with null
    tag fields.
    """
    as_of_ts = pd.Timestamp(
        as_of if as_of is not None else config.THESIS_INTERSECT_ASOF
    ).normalize()

    if marky is None:
        marky = marky_tags.load_marky_labels(marky_path)
    if cher is None:
        cher = cher_tags.load_cher_tags(cher_path)
    if calendar is None:
        calendar = catalyst_calendar.load_catalyst_calendar(calendar_path)

    marky_latest = marky_tags.latest_marky_asof(marky, as_of_ts)
    cher_eligible = cher_tags.cher_asof(cher, as_of_ts)
    cher_exp = cher_tags.explode_cher_tickers(cher_eligible)
    cat_index = _catalyst_index(calendar)

    if screen_results is None and run_screens:
        kwargs = dict(screen_kwargs or {})
        tickers: list[str] = sorted(
            set(cher_exp["ticker"].tolist() if len(cher_exp) else [])
            | {
                t
                for tickers_list in marky_latest.get("tickers", pd.Series(dtype=object))
                for t in (tickers_list or [])
            }
        )
        if tickers:
            screen_results = screens.run_value_screens(
                as_of_ts,
                tickers=tickers,
                **kwargs,
            )
        else:
            screen_results = pd.DataFrame()

    screen_map = _screen_lookup(screen_results)

    rows: list[dict] = []
    seen: set[tuple[str, str | None, str]] = set()

    if marky_latest.empty:
        return pd.DataFrame(columns=list(OUTPUT_COLUMNS))

    def _emit(
        *,
        thesis_id: str,
        thesis_name: str,
        status_ordinal: int,
        tag_id: str | None,
        theme: str | None,
        ticker: str | None,
        reason_flags: str,
    ) -> None:
        key = (thesis_id, tag_id, ticker or "")
        if key in seen:
            return
        seen.add(key)
        screen_info = screen_map.get(ticker or "", {})
        events = cat_index.get(ticker or "", []) if ticker else []
        rows.append(
            {
                "thesis_id": thesis_id,
                "thesis_name": thesis_name,
                "status_ordinal": status_ordinal,
                "tag_id": tag_id,
                "theme": theme,
                "ticker": ticker,
                "screen_pass": screen_info.get("screen_pass") if ticker else None,
                "catalyst_event_ids": "|".join(events),
                "reasons": _reason_parts(
                    screen_info.get("reasons", "") if ticker else "",
                    reason_flags,
                    "catalyst_overlap" if events else "",
                ),
            }
        )

    for _, thesis in marky_latest.iterrows():
        thesis_id = thesis["thesis_id"]
        thesis_name = thesis["thesis_name"]
        status_ordinal = int(thesis["status_ordinal"])
        marky_tickers = list(thesis.get("tickers") or [])

        if marky_tickers:
            # Named Marky proxies: left-join Cher tags on ticker only.
            cher_by_ticker: dict[str, list[pd.Series]] = {}
            if not cher_exp.empty:
                for _, tag_row in cher_exp.iterrows():
                    cher_by_ticker.setdefault(tag_row["ticker"], []).append(tag_row)

            for ticker in marky_tickers:
                tag_rows = cher_by_ticker.get(ticker, [])
                if tag_rows:
                    for tag_row in tag_rows:
                        _emit(
                            thesis_id=thesis_id,
                            thesis_name=thesis_name,
                            status_ordinal=status_ordinal,
                            tag_id=tag_row["tag_id"],
                            theme=tag_row["theme"],
                            ticker=ticker,
                            reason_flags="marky_and_cher",
                        )
                else:
                    _emit(
                        thesis_id=thesis_id,
                        thesis_name=thesis_name,
                        status_ordinal=status_ordinal,
                        tag_id=None,
                        theme=None,
                        ticker=ticker,
                        reason_flags="marky_ticker_no_cher_tag",
                    )
        elif not cher_exp.empty:
            # No Marky tickers: join to tickers only via Cher tags.
            for _, tag_row in cher_exp.iterrows():
                _emit(
                    thesis_id=thesis_id,
                    thesis_name=thesis_name,
                    status_ordinal=status_ordinal,
                    tag_id=tag_row["tag_id"],
                    theme=tag_row["theme"],
                    ticker=tag_row["ticker"],
                    reason_flags="via_cher_tag",
                )
        else:
            _emit(
                thesis_id=thesis_id,
                thesis_name=thesis_name,
                status_ordinal=status_ordinal,
                tag_id=None,
                theme=None,
                ticker=None,
                reason_flags="no_tickers_or_cher_tags",
            )

    out = pd.DataFrame(rows, columns=list(OUTPUT_COLUMNS))
    if out.empty:
        return out
    # Display-only sort for readability (not a trade ranking).
    out = out.sort_values(
        by=["thesis_id", "theme", "ticker"],
        ascending=[True, True, True],
        na_position="last",
    ).reset_index(drop=True)
    return out


def build_from_paths(
    as_of: str | pd.Timestamp | None = None,
    *,
    marky_path: str | Path | None = None,
    cher_path: str | Path | None = None,
    calendar_path: str | Path | None = None,
    screen_results: pd.DataFrame | None = None,
    run_screens: bool = False,
    screen_kwargs: dict | None = None,
    tickers: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Convenience wrapper used by the local runner."""
    kwargs = dict(screen_kwargs or {})
    if tickers is not None:
        kwargs["tickers"] = list(tickers)
    return build_thesis_intersection(
        as_of,
        marky_path=marky_path,
        cher_path=cher_path,
        calendar_path=calendar_path,
        screen_results=screen_results,
        run_screens=run_screens,
        screen_kwargs=kwargs,
    )
