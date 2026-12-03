"""Stock-book Supabase export guard.

Phase 0: no Supabase client import or network calls. Any future writer must
go through ``assert_stock_table_allowed`` so ETF-book tables stay unreachable.
"""

from __future__ import annotations

# ETF-book tables this repo must NEVER write. Keep in sync with README.
ETF_TABLE_DENYLIST: frozenset[str] = frozenset(
    {
        "factor_predictions",
        "paper_portfolio",
        "paper_lots",
        "option_iv_history",
        "option_iv_rank_latest",
        "cash_yield_matrix",
        "cash_engine_summary",
    }
)


def assert_stock_table_allowed(table_name: str) -> None:
    """Refuse non-``stock_`` tables and every ETF denylist name."""
    name = str(table_name)
    if name in ETF_TABLE_DENYLIST:
        raise ValueError(
            f"Refusing write to denylisted ETF table {name!r}; "
            "Stock_Quant_Model must not touch the ETF book."
        )
    if not name.startswith("stock_"):
        raise ValueError(
            f"Refusing table {name!r}: stock sleeve may only write "
            "tables whose names start with 'stock_'."
        )


def export_records(table_name: str, records: list[dict] | None = None) -> None:
    """Stub exporter: validates the table name, then no-ops.

    Does not import or call a Supabase client.
    """
    assert_stock_table_allowed(table_name)
    _ = records  # Phase 0: structure only; no live writes.
    return None
