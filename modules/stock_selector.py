"""Report-only equal-weight candidate builder for the Phase 5 sleeve backtest.

Weights are research fractions for the backtest engine only — not orders.
Sorting for the max-names cap is deterministic display/research order, not a
trade recommendation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

import config
from modules import thesis_intersection
from modules.universe import tradable_universe_asof

WEIGHT_COLUMNS = (
    "ticker",
    "weight",
    "status_ordinal",
    "thesis_id",
    "tag_id",
    "screen_pass",
    "book_to_market",
    "reasons",
)


def _as_bool_null(value: Any) -> bool | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (bool,)):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in {"", "nan", "none", "null"}:
        return None
    return bool(value)


def _dedupe_by_ticker(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per ticker: highest status_ordinal, then thesis_id, then tag_id."""
    if frame.empty:
        return frame.copy()
    work = frame.copy()
    work["tag_id_sort"] = work["tag_id"].fillna("").astype(str)
    work = work.sort_values(
        by=["ticker", "status_ordinal", "thesis_id", "tag_id_sort"],
        ascending=[True, False, True, True],
        na_position="last",
    )
    keep = work.drop_duplicates(subset=["ticker"], keep="first").drop(
        columns=["tag_id_sort"]
    )
    return keep.reset_index(drop=True)


def _research_sort(frame: pd.DataFrame) -> pd.DataFrame:
    """Cap sort: higher status_ordinal, then cheaper BTM (higher), then ticker."""
    if frame.empty:
        return frame.copy()
    work = frame.copy()
    if "book_to_market" not in work.columns:
        work["book_to_market"] = pd.NA
    work["book_to_market"] = pd.to_numeric(work["book_to_market"], errors="coerce")
    # NaN BTM sorts last when ascending=False via na_position.
    work = work.sort_values(
        by=["status_ordinal", "book_to_market", "ticker"],
        ascending=[False, False, True],
        na_position="last",
    )
    return work.reset_index(drop=True)


def select_equal_weight_sleeve(
    as_of: str | pd.Timestamp,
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
    screens_requested: bool | None = None,
    history: pd.DataFrame | None = None,
    history_path: str | Path | None = None,
    prices: pd.DataFrame | None = None,
    max_names: int | None = None,
    min_status_ordinal: int | None = None,
    require_screen_pass: bool | None = None,
    require_cher_tag: bool | None = None,
    warn_survivorship: bool = False,
) -> tuple[dict[str, float], pd.DataFrame, pd.DataFrame]:
    """Build equal-weight map at decision date ``as_of`` (no lookahead).

    Returns ``(weights, selected_rows, audit)``.
    Empty selection → empty weight map (caller leaves sleeve uninvested).
    """
    as_of_ts = pd.Timestamp(as_of).normalize()
    max_n = int(
        config.STOCK_BACKTEST_MAX_NAMES if max_names is None else max_names
    )
    min_ord = int(
        config.STOCK_BACKTEST_MIN_STATUS_ORDINAL
        if min_status_ordinal is None
        else min_status_ordinal
    )
    req_screen = (
        config.STOCK_BACKTEST_REQUIRE_SCREEN_PASS
        if require_screen_pass is None
        else bool(require_screen_pass)
    )
    req_cher = (
        config.STOCK_BACKTEST_REQUIRE_CHER_TAG
        if require_cher_tag is None
        else bool(require_cher_tag)
    )
    screens_were_requested = (
        bool(screens_requested)
        if screens_requested is not None
        else bool(run_screens or screen_results is not None)
    )

    intersection = thesis_intersection.build_thesis_intersection(
        as_of_ts,
        marky_path=marky_path,
        cher_path=cher_path,
        calendar_path=calendar_path,
        marky=marky,
        cher=cher,
        calendar=calendar,
        screen_results=screen_results,
        run_screens=run_screens,
        screen_kwargs=screen_kwargs,
    )

    audit_rows: list[dict] = []
    members, membership_audit = tradable_universe_asof(
        as_of_ts,
        history=history,
        history_path=history_path,
        prices=prices,
        warn_survivorship=warn_survivorship,
    )
    member_set = set(members)
    for _, row in membership_audit.iterrows():
        audit_rows.append(
            {
                "ticker": row.get("ticker"),
                "stage": "universe",
                "reason": row.get("reason"),
            }
        )

    if intersection.empty:
        audit = pd.DataFrame(audit_rows, columns=["ticker", "stage", "reason"])
        return {}, pd.DataFrame(columns=list(WEIGHT_COLUMNS)), audit

    work = intersection.copy()
    work["ticker"] = work["ticker"].astype(str).str.strip().str.upper()
    work = work.loc[work["ticker"].ne("") & work["ticker"].ne("NAN")].copy()

    # Attach optional BTM from screen_results for research sort.
    btm_map: dict[str, float] = {}
    if screen_results is not None and not screen_results.empty:
        scr = screen_results.copy()
        if "ticker" in scr.columns and "book_to_market" in scr.columns:
            for _, srow in scr.iterrows():
                t = str(srow.get("ticker", "") or "").strip().upper()
                if not t:
                    continue
                btm = pd.to_numeric(srow.get("book_to_market"), errors="coerce")
                if pd.notna(btm):
                    btm_map[t] = float(btm)
    work["book_to_market"] = work["ticker"].map(btm_map)

    in_universe = work["ticker"].isin(member_set)
    for _, row in work.loc[~in_universe].iterrows():
        audit_rows.append(
            {
                "ticker": row["ticker"],
                "stage": "universe_filter",
                "reason": "intersection_not_in_tradable_universe",
            }
        )
    work = work.loc[in_universe].copy()

    # Status floor.
    work["status_ordinal"] = pd.to_numeric(work["status_ordinal"], errors="coerce")
    below = work.loc[work["status_ordinal"].isna() | (work["status_ordinal"] < min_ord)]
    for _, row in below.iterrows():
        audit_rows.append(
            {
                "ticker": row["ticker"],
                "stage": "status_filter",
                "reason": f"status_ordinal_below_{min_ord}",
            }
        )
    work = work.loc[work["status_ordinal"].notna() & (work["status_ordinal"] >= min_ord)].copy()

    if screens_were_requested and req_screen:
        screen_ok = []
        for _, row in work.iterrows():
            sp = _as_bool_null(row.get("screen_pass"))
            if sp is True:
                screen_ok.append(True)
            else:
                screen_ok.append(False)
                audit_rows.append(
                    {
                        "ticker": row["ticker"],
                        "stage": "screen_filter",
                        "reason": "screen_pass_false_or_null",
                    }
                )
        work = work.loc[screen_ok].copy()

    if req_cher:
        has_tag = work["tag_id"].notna() & work["tag_id"].astype(str).str.strip().ne("")
        for _, row in work.loc[~has_tag].iterrows():
            audit_rows.append(
                {
                    "ticker": row["ticker"],
                    "stage": "cher_filter",
                    "reason": "missing_cher_tag",
                }
            )
        work = work.loc[has_tag].copy()

    work = _dedupe_by_ticker(work)
    work = _research_sort(work)

    if max_n > 0 and len(work) > max_n:
        dropped = work.iloc[max_n:]
        for _, row in dropped.iterrows():
            audit_rows.append(
                {
                    "ticker": row["ticker"],
                    "stage": "max_names_cap",
                    "reason": f"beyond_max_names_{max_n}",
                }
            )
        work = work.iloc[:max_n].copy()

    if work.empty:
        audit = pd.DataFrame(audit_rows, columns=["ticker", "stage", "reason"])
        return {}, pd.DataFrame(columns=list(WEIGHT_COLUMNS)), audit

    n = len(work)
    weight = 1.0 / float(n)
    weights = {str(t): weight for t in work["ticker"].tolist()}
    selected = pd.DataFrame(
        {
            "ticker": work["ticker"].tolist(),
            "weight": [weight] * n,
            "status_ordinal": work["status_ordinal"].astype(int).tolist(),
            "thesis_id": work["thesis_id"].tolist(),
            "tag_id": work["tag_id"].tolist(),
            "screen_pass": work["screen_pass"].tolist(),
            "book_to_market": work["book_to_market"].tolist(),
            "reasons": work.get("reasons", pd.Series([""] * n)).tolist(),
        }
    )
    audit = pd.DataFrame(audit_rows, columns=["ticker", "stage", "reason"])
    return weights, selected, audit
