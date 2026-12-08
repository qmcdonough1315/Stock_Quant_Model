#!/usr/bin/env python3
"""Run report-only catalyst event studies locally (not CI). Writes CSV under data/."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config
from modules import event_study
from modules.catalyst_calendar import load_catalyst_calendar


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--calendar",
        default=None,
        help=f"Calendar CSV (default: {config.CATALYST_CALENDAR_PATH})",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--event-id", help="Single event_id to study")
    group.add_argument("--all", action="store_true", help="Study every calendar row")
    parser.add_argument(
        "--out-dir",
        default=None,
        help=f"Output directory (default: {config.EVENT_STUDY_OUTPUT_DIR})",
    )
    args = parser.parse_args()

    cal_path = Path(args.calendar) if args.calendar else None
    calendar = load_catalyst_calendar(cal_path)
    event_ids = None if args.all else [args.event_id]

    daily, summary = event_study.run_from_calendar_path(cal_path, event_ids=event_ids)

    out_dir = Path(args.out_dir) if args.out_dir else config.EVENT_STUDY_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    daily_path = out_dir / "event_study_daily.csv"
    summary_path = out_dir / "event_study_summary.csv"
    daily.to_csv(daily_path, index=False)
    summary.to_csv(summary_path, index=False)

    print(summary.to_string(index=False))
    print(f"\nWrote {daily_path} and {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())