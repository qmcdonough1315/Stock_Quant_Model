"""Phase 0 book / period config locks."""

from __future__ import annotations

import config


def test_live_labels_frozen_and_starts_2026_11_20():
    live = config.BACKTEST_PERIODS["LIVE_LABELS"]
    assert live["tune"] is False
    assert str(live["start"]).startswith("2026-11-20")


def test_long_only_zero_sleeve_benchmark_voo():
    assert config.LONG_ONLY is True
    assert config.SLEEVE_CAPITAL_USD == 0
    assert config.BENCHMARK_TICKER == "VOO"
