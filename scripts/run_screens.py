#!/usr/bin/env python3
"""Run report-only value screens locally (not CI). Writes CSV under data/."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config
from modules import screens


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, help="Decision date YYYY-MM-DD")
    parser.add_argument(
        "--out",
        default=None,
        help="Output CSV path (default: data/screens_{as_of}.csv)",
    )
    args = parser.parse_args()

    as_of = args.as_of
    out_path = Path(args.out) if args.out else config.DATA_CACHE_DIR / f"screens_{as_of}.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    frame = screens.run_value_screens(as_of)
    frame.to_csv(out_path, index=False)
    print(frame.to_string(index=False))
    print(f"\nWrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())