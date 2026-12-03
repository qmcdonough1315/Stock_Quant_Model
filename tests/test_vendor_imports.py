"""Vendored modules must import cleanly against stock-local config stand-ins."""

from __future__ import annotations

import config
import modules.dynamic_beta_estimator as dbe
import modules.point_in_time as pit


def test_vendored_modules_import_against_stock_config():
    """Any missing placeholder symbol fails CI at import / attribute use."""
    assert pit.ken_french_asof is not None
    assert dbe.run_kalman_filter_regressions is not None
    # Import-time path in dynamic_beta_estimator builds state columns from
    # TARGET_FACTORS + FACTOR_STATE_COLUMNS.
    assert list(config.TARGET_FACTORS)
    for factor in config.TARGET_FACTORS:
        assert factor in config.FACTOR_STATE_COLUMNS
    # Stand-ins the PIT helpers read must exist (even if empty).
    assert isinstance(config.ETF_POPULATION, list)
    assert isinstance(config.ETF_CATEGORY_BY_TICKER, dict)
    assert isinstance(config.MACRO_FRED_SERIES, dict)
    assert isinstance(config.MACRO_PCT_CHANGE_COLS, list)
    assert isinstance(config.MACRO_VINTAGE_SERIES, tuple)
    assert config.KEN_FRENCH_PUBLICATION_LAG_MONTHS == 1
