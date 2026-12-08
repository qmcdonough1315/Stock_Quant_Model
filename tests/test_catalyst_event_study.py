"""Offline tests for catalyst calendar and report-only event study."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd
import pytest

import config
from modules import catalyst_calendar, event_study

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CATALYST_FIXTURES = FIXTURES / "catalysts"


@pytest.fixture
def no_network(monkeypatch):
    def guarded(*_a, **_k):
        raise RuntimeError("network disabled in offline test")

    monkeypatch.setattr(socket, "socket", guarded)
    monkeypatch.setattr(socket, "create_connection", guarded)


def test_calendar_rejects_duplicate_event_id():
    path = CATALYST_FIXTURES / "duplicate_event_id.csv"
    with pytest.raises(ValueError, match="duplicate event_id"):
        catalyst_calendar.load_catalyst_calendar(path)


def test_calendar_rejects_missing_tickers():
    path = CATALYST_FIXTURES / "missing_tickers.csv"
    with pytest.raises(ValueError, match="empty tickers"):
        catalyst_calendar.load_catalyst_calendar(path)


def test_ga_ge_seed_loads_from_repo_seed(no_network):
    cal = catalyst_calendar.load_catalyst_calendar(config.CATALYST_CALENDAR_SEED_PATH)
    row = cal.loc[cal["event_id"] == "china_ga_ge_export_2023"].iloc[0]
    assert "MP" in row["tickers"]
    assert row["event_date"] == pd.Timestamp("2023-07-03")


def test_ga_ge_seed_produces_event_study_series(no_network):
    prices = event_study.load_prices_for_study(
        ["MP"],
        fixture_path=FIXTURES / "yahoo_event_study.csv",
    )
    cal = catalyst_calendar.load_catalyst_calendar(config.CATALYST_CALENDAR_SEED_PATH)
    daily, summary = event_study.run_event_study(
        cal,
        prices=prices,
        event_ids=["china_ga_ge_export_2023"],
        history_path=FIXTURES / "stock_universe_history.csv",
    )
    pair = daily.loc[
        (daily["event_id"] == "china_ga_ge_export_2023") & (daily["ticker"] == "MP")
    ]
    assert not pair.empty
    assert not summary.empty


def test_car_golden_matches_hand_computed(no_network):
    prices = event_study.load_prices_for_study(
        ["SYN1"],
        fixture_path=FIXTURES / "yahoo_event_study.csv",
    )
    cal = catalyst_calendar.load_catalyst_calendar(CATALYST_FIXTURES / "golden_event.csv")
    row = cal.iloc[0]
    daily, summary = event_study.run_event_study_for_pair(
        row,
        "SYN1",
        prices=prices,
        pre_days=0,
        post_days=0,
        history_path=FIXTURES / "stock_universe_history.csv",
    )
    assert len(daily) == 1
    assert daily.iloc[0]["cum_abnormal_return"] == pytest.approx(0.02)
    assert summary["car_at_event"] == pytest.approx(0.02)
    assert summary["car_at_window_end"] == pytest.approx(0.02)


def test_event_study_no_lookahead_on_daily_path(no_network):
    prices = event_study.load_prices_for_study(
        ["SYN1"],
        fixture_path=FIXTURES / "yahoo_event_study.csv",
    )
    altered = prices.copy()
    future = altered["date"].max()
    altered.loc[
        (altered["ticker"] == "SYN1") & (altered["date"] == future),
        "close",
    ] = 999.0

    cal = catalyst_calendar.load_catalyst_calendar(CATALYST_FIXTURES / "golden_event.csv")
    row = cal.iloc[0]
    asof = pd.Timestamp("2020-12-10")
    cut, _ = event_study.run_event_study_for_pair(
        row,
        "SYN1",
        prices=altered,
        pre_days=0,
        post_days=0,
        history_path=FIXTURES / "stock_universe_history.csv",
    )
    truncated = event_study.load_prices_for_study(
        ["SYN1"],
        fixture_path=FIXTURES / "yahoo_event_study.csv",
        asof=asof,
    )
    ref, _ = event_study.run_event_study_for_pair(
        row,
        "SYN1",
        prices=truncated,
        pre_days=0,
        post_days=0,
        history_path=FIXTURES / "stock_universe_history.csv",
    )
    pd.testing.assert_frame_equal(
        cut.reset_index(drop=True),
        ref.reset_index(drop=True),
        check_dtype=False,
    )


def test_loaders_do_not_network_when_fixtures_supplied(no_network):
    catalyst_calendar.load_catalyst_calendar(CATALYST_FIXTURES / "golden_event.csv")
    event_study.load_prices_for_study(
        ["SYN1"],
        fixture_path=FIXTURES / "yahoo_event_study.csv",
    )


def test_parse_tickers_pipe_and_semicolon():
    assert catalyst_calendar.parse_tickers("aa|Bb") == ["AA", "BB"]
    assert catalyst_calendar.parse_tickers("aa;Bb") == ["AA", "BB"]