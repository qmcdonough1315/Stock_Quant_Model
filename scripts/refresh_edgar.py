#!/usr/bin/env python3
"""Refresh SEC company_tickers and companyfacts caches (local only — not CI)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from modules import cik_map, fundamentals  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tickers",
        default="",
        help="Comma-separated tickers to refresh companyfacts for (after map download)",
    )
    parser.add_argument(
        "--as-of",
        default=None,
        help="Snapshot date for company_tickers cache filename (default: today UTC)",
    )
    args = parser.parse_args()

    if not cik_map.sec_user_agent_ok_for_live():
        raise SystemExit(
            "Set SEC_USER_AGENT to a fair-access string (see .env.example) before live SEC pulls."
        )

    import config

    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    frame = cik_map.fetch_company_tickers(as_of=args.as_of)
    out = cik_map.save_company_tickers_snapshot(frame)
    print(f"Wrote {out}")

    if not tickers:
        return 0

    resolved, audit = cik_map.lookup_cik(
        tickers,
        decision_date=args.as_of or frame["map_as_of"].iloc[0],
        map_frame=frame,
    )
    if len(audit):
        print(audit.to_string(index=False), file=sys.stderr)
    for _, row in resolved.iterrows():
        payload = fundamentals.fetch_companyfacts(row["cik"])
        path = fundamentals.save_companyfacts(payload, cik=row["cik"])
        print(f"{row['ticker']} → {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())