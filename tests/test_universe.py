"""Offline tests for US+ADR universe construction."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import config
from modules import data_hooks, universe

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HISTORY = FIXTURES / "stock_universe_history.csv"
PRICES = FIXTURES / "yahoo_ohlcv.csv"
NASDAQ = FIXTURES / "nasdaqlisted_sample.txt"
OTHER = FIXTURES / "otherlisted_sample.txt"
ADR_OVERLAY = FIXTURES / "adr_overlay.csv"

ASOF = "2020-12-31"


def _history() -> pd.DataFrame:
    return universe.load_universe_history(HISTORY)


def _prices() -> pd.DataFrame:
    return data_hooks.load_yahoo_ohlcv(fixture_path=PRICES)


def test_parse_nasdaq_excludes_etf_test_warrant_preferred_cef_etn_unit():
    adr = universe.load_adr_overlay(ADR_OVERLAY)
    frame = universe.parse_nasdaq_trader_directories(
        NASDAQ.read_text(),
        OTHER.read_text(),
        adr_tickers=adr,
        snapshot_date="2020-12-01",
    )
    tickers = set(frame["ticker"])
    assert "AAA" in tickers
    assert "ADR1" in tickers
    assert frame.loc[frame["ticker"] == "ADR1", "listing_type"].iloc[0] == "ADR"
    assert frame.loc[frame["ticker"] == "AAA", "listing_type"].iloc[0] == "US"
    for bad in ("ZZETF", "TESTX", "AAA-W", "AAA-P", "CEFX", "ETN1", "UNITU"):
        assert bad not in tickers


def test_adr_status_comes_only_from_overlay_not_name():
    # Without overlay, ADR1 stays US even though the name says ADR.
    frame = universe.parse_nasdaq_trader_directories(
        NASDAQ.read_text(),
        OTHER.read_text(),
        adr_tickers=[],
        snapshot_date="2020-12-01",
    )
    assert frame.loc[frame["ticker"] == "ADR1", "listing_type"].iloc[0] == "US"


def test_tradable_asof_includes_seasoned_us_and_adr(capsys):
    eligible, audit = universe.tradable_universe_asof(
        ASOF, history=_history(), prices=_prices()
    )
    assert "AAA" in eligible
    assert "ADR1" in eligible
    reasons = audit.set_index("ticker")["reason"].to_dict()
    assert reasons["AAA"] == "eligible"
    assert reasons["ADR1"] == "eligible"
    captured = capsys.readouterr().out
    assert "WARNING: survivorship_complete=False" in captured


def test_tradable_asof_excludes_unseasoned_delisted_and_liquidity_fails():
    eligible, audit = universe.tradable_universe_asof(
        ASOF, history=_history(), prices=_prices(), warn_survivorship=False
    )
    reasons = (
        audit.drop_duplicates("ticker", keep="last").set_index("ticker")["reason"].to_dict()
    )
    assert "NEW" not in eligible
    assert reasons["NEW"] == "not_yet_seasoned"
    assert "DEAD" not in eligible
    assert reasons["DEAD"] == "delisted"
    assert "CHEAP" not in eligible
    assert reasons["CHEAP"] == "below_min_price"
    assert "ILLIQ" not in eligible
    assert reasons["ILLIQ"] == "below_min_adv"
    assert "MISS" not in eligible
    assert reasons["MISS"] == "missing_lookback_prices"


def test_universe_asof_always_gets_explicit_history(monkeypatch):
    """Never fall through to vendored ETF default CSV."""

    def boom(*_a, **_k):
        raise AssertionError("must not load ETF default universe history")

    monkeypatch.setattr(
        "modules.point_in_time.load_etf_universe_history", boom
    )
    members, _ = universe.tradable_universe_asof(
        ASOF, history=_history(), prices=_prices(), warn_survivorship=False
    )
    assert "AAA" in members


def test_history_columns_are_exactly_phase1_set():
    hist = _history()
    assert list(hist.columns) == list(universe.HISTORY_COLUMNS)


def test_book_locks_unchanged():
    assert config.LONG_ONLY is True
    assert config.SLEEVE_CAPITAL_USD == 0
    assert config.BENCHMARK_TICKER == "VOO"
    assert config.TRADABLE_LISTINGS == ("US", "ADR")
    assert config.STOCK_SURVIVORSHIP_COMPLETE is False
