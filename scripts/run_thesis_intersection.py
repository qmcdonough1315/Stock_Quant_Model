#!/usr/bin/env python3
"""Run report-only Marky/Cher thesis intersection locally (not CI).

Writes CSV under data/labels/out/ (gitignored).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config
from modules import thesis_intersection


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--as-of",
        default=None,
        help=f"As-of date YYYY-MM-DD (default: {config.THESIS_INTERSECT_ASOF})",
    )
    parser.add_argument(
        "--marky",
        default=None,
        help=f"Marky labels CSV (default: {config.MARKY_LABELS_PATH})",
    )
    parser.add_argument(
        "--cher",
        default=None,
        help=f"Cher tags CSV (default: {config.CHER_TAGS_PATH})",
    )
    parser.add_argument(
        "--calendar",
        default=None,
        help=f"Catalyst calendar CSV (default: {config.CATALYST_CALENDAR_PATH})",
    )
    parser.add_argument(
        "--run-screens",
        action="store_true",
        help="Call Phase 2 value screens for tagged tickers (needs local caches/fixtures)",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help=f"Output directory (default: {config.THESIS_INTERSECT_OUTPUT_DIR})",
    )
    args = parser.parse_args()

    as_of = args.as_of or config.THESIS_INTERSECT_ASOF
    frame = thesis_intersection.build_from_paths(
        as_of,
        marky_path=Path(args.marky) if args.marky else None,
        cher_path=Path(args.cher) if args.cher else None,
        calendar_path=Path(args.calendar) if args.calendar else None,
        run_screens=bool(args.run_screens),
    )

    out_dir = Path(args.out_dir) if args.out_dir else config.THESIS_INTERSECT_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"thesis_intersection_{as_of}.csv"
    frame.to_csv(out_path, index=False)

    print(frame.to_string(index=False))
    print(f"\nWrote {out_path} (report-only; not trade signals)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
