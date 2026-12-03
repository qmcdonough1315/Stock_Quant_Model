"""Exporter denylist and stock_ table prefix guard."""

from __future__ import annotations

import pytest

from modules.supabase_exporter import (
    ETF_TABLE_DENYLIST,
    assert_stock_table_allowed,
    export_records,
)

# Every ETF table named in README isolation rules.
README_ETF_TABLES = (
    "factor_predictions",
    "paper_portfolio",
    "paper_lots",
    "option_iv_history",
    "option_iv_rank_latest",
    "cash_yield_matrix",
    "cash_engine_summary",
)


def test_denylist_contains_every_readme_etf_table():
    assert set(README_ETF_TABLES) <= set(ETF_TABLE_DENYLIST)


@pytest.mark.parametrize("table", README_ETF_TABLES)
def test_denylisted_tables_refused(table: str):
    with pytest.raises(ValueError, match="denylisted|Refusing"):
        assert_stock_table_allowed(table)


def test_non_stock_prefix_refused():
    with pytest.raises(ValueError, match="stock_"):
        assert_stock_table_allowed("factor_predictions_backup")
    with pytest.raises(ValueError, match="stock_"):
        export_records("research_outputs", [])


def test_stock_prefix_allowed_noop():
    assert_stock_table_allowed("stock_paper_lots")
    assert export_records("stock_signals", [{"ticker": "AAPL"}]) is None
