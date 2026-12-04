"""Offline tests for free v1 data hooks and PIT joins."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd
import pytest

import config
from modules import data_hooks
from modules.point_in_time import ken_french_asof, macro_asof

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def no_network(monkeypatch):
    """Disable socket connections for the duration of a test."""

    def guarded(*_a, **_k):
        raise RuntimeError("network disabled in offline test")

    monkeypatch.setattr(socket, "socket", guarded)
    monkeypatch.setattr(socket, "create_connection", guarded)


def test_loaders_do_not_network_when_fixtures_supplied(no_network):
    prices = data_hooks.load_yahoo_ohlcv(fixture_path=FIXTURES / "yahoo_ohlcv.csv")
    assert not prices.empty
    assert set(prices["ticker"]) >= {"AAA", "VOO"}

    factors = data_hooks.load_ken_french_factors(
        fixture_path=FIXTURES / "ken_french_factors.csv"
    )
    assert list(factors.columns) == list(config.TARGET_FACTORS)

    obs = data_hooks.load_fred_observations(
        fixture_path=FIXTURES / "fred_observations.csv"
    )
    vintages = data_hooks.load_alfred_vintages(
        fixture_path=FIXTURES / "macro_vintages.csv"
    )
    assert not obs.empty and not vintages.empty


def test_ken_french_lag_hides_month_t_at_month_end_t_decision(no_network):
    factors = data_hooks.load_ken_french_factors(
        fixture_path=FIXTURES / "ken_french_factors.csv"
    )
    # Month-end December decision may only see factors through November (lag=1).
    sliced = ken_french_asof(factors, "2020-12-31")
    assert sliced.index.max() == pd.Period("2020-11", freq="M")
    assert pd.Period("2020-12", freq="M") not in sliced.index
    # Thin wrapper matches the vendored helper.
    wrapped = data_hooks.ken_french_asof_decision(factors, "2020-12-31")
    pd.testing.assert_frame_equal(sliced, wrapped)


def test_macro_asof_rejects_future_realtime_keeps_unrevised_credit(no_network):
    vintages = data_hooks.load_alfred_vintages(
        fixture_path=FIXTURES / "macro_vintages.csv"
    )
    obs = data_hooks.load_fred_observations(
        fixture_path=FIXTURES / "fred_observations.csv"
    )
    market = data_hooks.macro_market_frame(obs)
    # Decision before the Jan 2021 CPI revision print.
    decision = "2020-12-31"
    joined = macro_asof(vintages, decision, market=market)

    # Unrevised credit series through current_date stay on the market slice.
    assert "credit_spread" in joined.columns
    assert "ig_oas" in joined.columns
    assert "hy_oas" in joined.columns
    last = joined.loc[: pd.Timestamp(decision)].iloc[-1]
    assert float(last["credit_spread"]) == pytest.approx(2.10)
    assert float(last["ig_oas"]) == pytest.approx(1.02)
    assert float(last["hy_oas"]) == pytest.approx(4.10)

    # Vintage CPI for 2020-11: realtime_start 2021-01-13 must not be used yet;
    # the earlier 2020-12-10 print (261.0) is the one known at decision.
    vintage_only = macro_asof(vintages, decision, market=None)
    # Feature frame is pct_change of levels for MACRO_PCT_CHANGE_COLS.
    assert "cpi_inflation" in vintage_only.columns

    # Direct check: prints known at deadline exclude the Jan revision.
    from modules.point_in_time import _decision_deadline, _prints_known_at

    known = _prints_known_at(vintages, _decision_deadline(decision))
    cpi_nov = known.loc[
        (known["series_id"] == "CPIAUCSL")
        & (known["date"] == pd.Timestamp("2020-11-01"))
    ]
    assert not cpi_nov.empty
    assert cpi_nov["realtime_start"].max() == pd.Timestamp("2020-12-10")
    assert float(cpi_nov.loc[cpi_nov["realtime_start"].idxmax(), "value"]) == 261.0
    assert pd.Timestamp("2021-01-13") not in set(cpi_nov["realtime_start"])

    wrapped = data_hooks.macro_asof_decision(
        vintages=vintages, current_date=decision, observations=obs
    )
    assert "credit_spread" in wrapped.columns


def test_yahoo_asof_cuts_bars_after_decision(no_network):
    prices = data_hooks.load_yahoo_ohlcv(
        ["AAA"],
        fixture_path=FIXTURES / "yahoo_ohlcv.csv",
        asof="2020-12-15",
    )
    assert prices["date"].max() <= pd.Timestamp("2020-12-15")
