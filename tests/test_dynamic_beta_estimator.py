"""Tiny synthetic Ridge+Kalman check adapted from ETF_Quant_Model tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import config
from modules.dynamic_beta_estimator import run_kalman_filter_regressions

FACTORS = list(config.TARGET_FACTORS)


def _synthetic_step_beta_panel(
    n_months: int = 72,
    seed: int = 7,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One name whose true market beta steps 0.8 → 1.4 at the midpoint."""
    rng = np.random.default_rng(seed)
    idx = pd.period_range("2018-01", periods=n_months, freq="M")
    half = n_months // 2

    mkt = rng.normal(0.01, 0.04, size=n_months)
    factors = {f: rng.normal(0.0, 0.02, size=n_months) for f in FACTORS}
    factors["Mkt_RF"] = mkt
    rf = np.full(n_months, 0.002)

    beta_mkt = np.concatenate([np.full(half, 0.8), np.full(n_months - half, 1.4)])
    noise = rng.normal(0.0, 0.005, size=n_months)
    excess = 0.001 + beta_mkt * mkt + noise
    etf = excess + rf

    etf_df = pd.DataFrame({"SYNTH": etf}, index=idx)
    factor_df = pd.DataFrame(factors, index=idx)
    factor_df["RF"] = rf
    return etf_df, factor_df


def test_point_in_time_ken_french_asof_respects_lag():
    from modules.point_in_time import ken_french_asof

    idx = pd.period_range("2020-01", periods=6, freq="M")
    frame = pd.DataFrame({"Mkt_RF": np.arange(6, dtype=float)}, index=idx)
    got = ken_french_asof(frame, "2020-04")
    # Default lag=1 → cutoff 2020-03
    assert got.index.max() == pd.Period("2020-03", freq="M")
    assert len(got) == 3


def test_ridge_residual_tracks_beta_step(monkeypatch):
    etf_df, factor_df = _synthetic_step_beta_panel()
    monkeypatch.setattr(config, "KALMAN_OBS_VARIANCE_MODE", "ridge_residual")
    monkeypatch.setattr(config, "KALMAN_TRANSITION_VARIANCE", 1e-5)
    monkeypatch.setattr(config, "KALMAN_OBS_VARIANCE_FLOOR", 1e-6)
    monkeypatch.setattr(config, "KALMAN_SEED_MONTHS", 24)

    states = run_kalman_filter_regressions(etf_df, factor_df)["SYNTH"]
    final_beta = float(states["beta_mkt"].iloc[-1])
    assert final_beta > 1.1, f"expected Kalman to track step toward 1.4; got {final_beta}"
