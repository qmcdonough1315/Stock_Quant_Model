"""Offline tests for Phase 5 report-only VOO sleeve backtest."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd
import pytest

import config
from modules import stock_backtest, stock_selector

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "backtests"


@pytest.fixture
def no_network(monkeypatch):
    def guarded(*_a, **_k):
        raise RuntimeError("network disabled in offline test")

    monkeypatch.setattr(socket, "socket", guarded)
    monkeypatch.setattr(socket, "create_connection", guarded)


def _load_common():
    history = pd.read_csv(FIXTURES / "universe_history.csv")
    prices = pd.read_csv(FIXTURES / "prices.csv")
    screens = pd.read_csv(FIXTURES / "screen_results.csv")
    return history, prices, screens


def _selector_kwargs(history, screens, **extra):
    base = {
        "marky_path": FIXTURES / "marky_labels.csv",
        "cher_path": FIXTURES / "cher_tags.csv",
        "calendar_path": FIXTURES / "catalysts.csv",
        "screen_results": screens,
        "screens_requested": True,
        "history": history,
        "warn_survivorship": False,
    }
    base.update(extra)
    return base


def test_equal_weights_sum_to_one(no_network):
    history, _prices, screens = _load_common()
    weights, selected, _audit = stock_selector.select_equal_weight_sleeve(
        "2024-01-02",
        **_selector_kwargs(history, screens),
    )
    assert weights
    assert abs(sum(weights.values()) - 1.0) < 1e-12
    assert abs(selected["weight"].sum() - 1.0) < 1e-12


def test_max_names_cap_and_filters(no_network):
    history, _prices, screens = _load_common()
    weights, selected, audit = stock_selector.select_equal_weight_sleeve(
        "2024-01-02",
        **_selector_kwargs(
            history,
            screens,
            max_names=2,
            min_status_ordinal=0,
            require_screen_pass=True,
        ),
    )
    # DDD fails screen; OUTX not in universe; T_BAD falsified excluded.
    # Remaining AAA, BBB, CCC — cap keeps 2: AAA (ord 1, btm 0.5), CCC (ord 1, btm 0.3)
    # BBB has status 0 at 2024-01-02 so sorts below status 1 names.
    assert set(weights) == {"AAA", "CCC"}
    assert abs(sum(weights.values()) - 1.0) < 1e-12
    assert "beyond_max_names_2" in set(audit["reason"])
    assert "intersection_not_in_tradable_universe" in set(audit["reason"])
    assert "screen_pass_false_or_null" in set(audit["reason"])


def test_no_lookahead_in_labels(no_network):
    history, _prices, screens = _load_common()
    weights_early, selected_early, _ = stock_selector.select_equal_weight_sleeve(
        "2024-01-02",
        **_selector_kwargs(history, screens, max_names=10),
    )
    # At 2024-01-02, T_B is still status 0 (upgrade is dated 2024-06-01).
    bbb = selected_early.loc[selected_early["ticker"] == "BBB"]
    assert not bbb.empty
    assert int(bbb.iloc[0]["status_ordinal"]) == 0

    weights_late, selected_late, _ = stock_selector.select_equal_weight_sleeve(
        "2025-01-02",
        **_selector_kwargs(history, screens, max_names=10),
    )
    bbb_late = selected_late.loc[selected_late["ticker"] == "BBB"]
    assert not bbb_late.empty
    assert int(bbb_late.iloc[0]["status_ordinal"]) == 1
    # Future Cher tag must never appear.
    assert "cher_future" not in set(selected_early["tag_id"].dropna())
    assert "cher_future" not in set(selected_late["tag_id"].dropna())
    assert weights_early and weights_late


def test_empty_selection_flat_sleeve_voo_moves(no_network):
    history, prices, screens = _load_common()
    # Require Cher + impossible status floor → empty book.
    nav, _weights, summary = stock_backtest.run_walkforward_sleeve_backtest(
        "2024-01-02",
        "2024-01-04",
        prices=prices,
        selector_kwargs=_selector_kwargs(
            history,
            screens,
            min_status_ordinal=99,
            require_cher_tag=True,
        ),
        history=history,
        rebalance_months=12,
        warn_survivorship=False,
    )
    assert summary["sleeve_total_return"] == pytest.approx(0.0)
    assert summary["voo_total_return"] == pytest.approx(0.05)
    assert summary["excess_vs_voo"] == pytest.approx(-0.05)
    assert (nav["sleeve_nav"] == 1.0).all()
    assert nav["voo_nav"].iloc[-1] == pytest.approx(1.05)


def test_excess_vs_voo_golden(no_network):
    """Hand-computed golden on the short fixture path.

    Rebalance 2024-01-02 selects AAA+CCC (max_names=2, status/BTM sort).
    Equal weight 0.5/0.5.
    2024-01-03: AAA +10%, CCC 0 → sleeve 0.05; VOO 0 → NAVs 1.05 / 1.00
    2024-01-04: AAA 0, CCC 0 → sleeve 0; VOO +5% → NAVs 1.05 / 1.05
    Excess total = 0.05 - 0.05 = 0.0
    """
    history, prices, screens = _load_common()
    nav, weights, summary = stock_backtest.run_walkforward_sleeve_backtest(
        "2024-01-02",
        "2024-01-04",
        prices=prices,
        selector_kwargs=_selector_kwargs(history, screens, max_names=2),
        history=history,
        rebalance_months=12,
        warn_survivorship=False,
    )
    snap = weights.loc[weights["rebalance_date"] == pd.Timestamp("2024-01-02")]
    assert set(snap["ticker"]) == {"AAA", "CCC"}

    assert nav["sleeve_nav"].iloc[-1] == pytest.approx(1.05)
    assert nav["voo_nav"].iloc[-1] == pytest.approx(1.05)
    assert summary["sleeve_total_return"] == pytest.approx(0.05)
    assert summary["voo_total_return"] == pytest.approx(0.05)
    assert summary["excess_vs_voo"] == pytest.approx(0.0)


def test_missing_name_day_renormalizes(no_network):
    history, _prices, screens = _load_common()
    prices = pd.read_csv(FIXTURES / "prices_missing_bbb_day.csv")

    def force_aaa_bbb(as_of, **_kwargs):
        w = {"AAA": 0.5, "BBB": 0.5}
        selected = pd.DataFrame(
            {
                "ticker": ["AAA", "BBB"],
                "weight": [0.5, 0.5],
                "status_ordinal": [1, 1],
                "thesis_id": ["T_A", "T_B"],
                "tag_id": ["cher_a", "cher_a"],
                "screen_pass": [True, True],
                "book_to_market": [0.5, 0.4],
                "reasons": ["", ""],
            }
        )
        return w, selected, pd.DataFrame(columns=["ticker", "stage", "reason"])

    nav, _w, summary = stock_backtest.run_walkforward_sleeve_backtest(
        "2024-01-02",
        "2024-01-03",
        prices=prices,
        selector=force_aaa_bbb,
        history=history,
        rebalance_months=12,
        warn_survivorship=False,
    )
    # BBB missing on 2024-01-03 → residual weight all on AAA → +10%.
    assert nav["sleeve_return"].iloc[-1] == pytest.approx(0.10)
    assert summary["missing_name_return_count"] >= 1


def test_two_rebalances_on_fixture_calendar(no_network):
    history, prices, screens = _load_common()
    _nav, weights, summary = stock_backtest.run_walkforward_sleeve_backtest(
        "2024-01-02",
        "2025-01-03",
        prices=prices,
        selector_kwargs=_selector_kwargs(history, screens, max_names=3),
        history=history,
        rebalance_months=12,
        warn_survivorship=False,
    )
    assert summary["n_rebalances"] == 2
    dates = sorted(pd.to_datetime(weights["rebalance_date"]).dt.normalize().unique())
    assert dates[0] == pd.Timestamp("2024-01-02")
    assert dates[1] == pd.Timestamp("2025-01-02")


def test_loaders_no_network_with_fixtures(no_network):
    prices = stock_backtest.load_prices_for_backtest(
        ["AAA", "BBB"],
        fixture_path=FIXTURES / "prices.csv",
    )
    assert set(prices["ticker"]) >= {"AAA", "BBB", "VOO"}
    history, _p, screens = _load_common()
    weights, _, _ = stock_selector.select_equal_weight_sleeve(
        "2024-01-02",
        **_selector_kwargs(history, screens),
    )
    assert isinstance(weights, dict)


def test_config_backtest_knobs_and_book_locks():
    assert config.STOCK_BACKTEST_REBALANCE_MONTHS == 12
    assert config.STOCK_BACKTEST_MAX_NAMES == 20
    assert config.STOCK_BACKTEST_REQUIRE_SCREEN_PASS is True
    assert config.STOCK_BACKTEST_REQUIRE_CHER_TAG is False
    assert config.SLEEVE_CAPITAL_USD == 0
    assert config.LONG_ONLY is True
    assert config.BENCHMARK_TICKER == "VOO"
    assert config.BACKTEST_PERIODS["LIVE_LABELS"]["tune"] is False
    assert config.BACKTEST_PERIODS["LIVE_LABELS"]["rebalance_step_months"] == 3


def test_sharpe_rf_source_when_rf_present(no_network):
    history, prices, screens = _load_common()
    raw = pd.read_csv(FIXTURES / "ken_french_with_rf.csv", index_col=0)
    raw.index = pd.to_datetime(raw.index).to_period("M")
    _nav, _w, summary = stock_backtest.run_walkforward_sleeve_backtest(
        "2024-01-02",
        "2024-01-04",
        prices=prices,
        selector_kwargs=_selector_kwargs(history, screens, max_names=2),
        history=history,
        factors=raw,
        rebalance_months=12,
        warn_survivorship=False,
    )
    assert summary["risk_free_source"] == "ken_french_RF"


def test_sharpe_rf_unavailable_fallback(no_network):
    history, prices, screens = _load_common()
    _nav, _w, summary = stock_backtest.run_walkforward_sleeve_backtest(
        "2024-01-02",
        "2024-01-04",
        prices=prices,
        selector_kwargs=_selector_kwargs(history, screens, max_names=2),
        history=history,
        factors=None,
        rebalance_months=12,
        warn_survivorship=False,
    )
    assert summary["risk_free_source"] == "unavailable"
