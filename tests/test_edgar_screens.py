"""Offline tests for EDGAR CIK map, fundamentals, and report-only screens."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd
import pytest

import config
from modules import cik_map, fundamentals, screens, universe

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EDGAR = FIXTURES / "edgar"
FACTS = EDGAR / "companyfacts"
HISTORY = FIXTURES / "stock_universe_history.csv"
PRICES = FIXTURES / "yahoo_ohlcv.csv"
MAP_OLD = EDGAR / "company_tickers_20200601.json"
MAP_NEW = EDGAR / "company_tickers_20210101.json"

ASOF = "2020-12-31"


@pytest.fixture
def no_network(monkeypatch):
    def guarded(*_a, **_k):
        raise RuntimeError("network disabled in offline test")

    monkeypatch.setattr(socket, "socket", guarded)
    monkeypatch.setattr(socket, "create_connection", guarded)


def test_loaders_no_network_when_fixtures_supplied(no_network):
    frame = cik_map.load_company_tickers_snapshot(MAP_OLD, as_of="2020-06-01")
    assert "AAA" in set(frame["ticker"])
    payload = fundamentals.load_companyfacts(
        "0000000001", fixture_path=FACTS / "AAA_CIK0000000001.json"
    )
    long_facts = fundamentals.facts_long_from_companyfacts(payload)
    assert not long_facts.empty


def test_cik_map_uses_latest_snapshot_on_or_before_decision(no_network):
    history = universe.load_universe_history(HISTORY)
    # MAPTEST only has CIK in the 2021 dump; decision in 2020 must not see it.
    resolved, audit = cik_map.lookup_cik(
        ["MAPTEST"],
        decision_date=ASOF,
        history=history,
        cache_dir=EDGAR,
    )
    assert resolved.empty
    assert audit.loc[0, "reason"] == "no_cik"

    resolved_new, _ = cik_map.lookup_cik(
        ["MAPTEST"],
        decision_date="2021-06-01",
        history=history,
        cache_dir=EDGAR,
    )
    assert resolved_new.loc[0, "cik"] == "0000000999"


def test_fundamentals_asof_rejects_fact_filed_after_t(no_network):
    payload = fundamentals.load_companyfacts(
        "1", fixture_path=FACTS / "AAA_pit_future_equity_CIK0000000001.json"
    )
    long_facts = fundamentals.facts_long_from_companyfacts(payload)
    row = fundamentals.fundamentals_row_from_facts(
        "AAA", cik="0000000001", long_facts=long_facts, as_of="2020-12-31"
    )
    assert row["book_equity_usd"] == 50_000_000
    late = fundamentals.fundamentals_row_from_facts(
        "AAA", cik="0000000001", long_facts=long_facts, as_of="2021-06-01"
    )
    assert late["book_equity_usd"] == 999_000_000


def test_screen_fail_closed_on_non_positive_equity(no_network):
    history = universe.load_universe_history(HISTORY)
    prices = pd.read_csv(PRICES)
    out = screens.run_value_screens(
        ASOF,
        history=history,
        prices_fixture=PRICES,
        map_path=MAP_OLD,
        facts_dir=FACTS,
        tickers=["NEGEQ"],
    )
    row = out.loc[out["ticker"] == "NEGEQ"].iloc[0]
    assert not bool(row["pass"])
    assert "non_positive_equity" in row["reasons"]


def test_adr_without_cik_audited_not_crash(no_network):
    history = universe.load_universe_history(HISTORY)
    out = screens.run_value_screens(
        ASOF,
        history=history,
        prices_fixture=PRICES,
        map_path=MAP_OLD,
        facts_dir=FACTS,
        tickers=["ADRNOCIK"],
    )
    row = out.loc[out["ticker"] == "ADRNOCIK"].iloc[0]
    assert not bool(row["pass"])
    assert row["reasons"] == "adr_no_cik"


def test_value_screen_ranks_cheaper_book_first(no_network):
    history = universe.load_universe_history(HISTORY)
    out = screens.run_value_screens(
        ASOF,
        history=history,
        prices_fixture=PRICES,
        map_path=MAP_OLD,
        facts_dir=FACTS,
        tickers=["VALU", "EXPN"],
    )
    passing = out.loc[out["pass"]].reset_index(drop=True)
    assert list(passing["ticker"]) == ["VALU", "EXPN"]
    assert float(passing.loc[0, "book_to_market"]) > float(passing.loc[1, "book_to_market"])


def test_sec_user_agent_refuses_placeholder_for_live_fetch(no_network):
    import config as cfg

    assert cik_map.sec_user_agent_ok_for_live() is False
    with pytest.raises(RuntimeError, match="SEC_USER_AGENT"):
        cik_map.fetch_company_tickers()