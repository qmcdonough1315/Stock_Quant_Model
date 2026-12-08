"""Offline tests for Marky/Cher labels and report-only thesis intersection."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd
import pytest

import config
from modules import cher_tags, marky_tags, thesis_intersection

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LABELS = FIXTURES / "labels"


@pytest.fixture
def no_network(monkeypatch):
    def guarded(*_a, **_k):
        raise RuntimeError("network disabled in offline test")

    monkeypatch.setattr(socket, "socket", guarded)
    monkeypatch.setattr(socket, "create_connection", guarded)


def test_marky_rejects_empty_thesis_id():
    with pytest.raises(ValueError, match="empty thesis_id"):
        marky_tags.load_marky_labels(LABELS / "marky_bad_empty_thesis.csv")


def test_marky_latest_asof_selection(no_network):
    frame = marky_tags.load_marky_labels(LABELS / "marky_labels.csv")
    latest = marky_tags.latest_marky_asof(frame, "2026-12-06")
    t1 = latest.loc[latest["thesis_id"] == "T1"].iloc[0]
    assert int(t1["status_ordinal"]) == 1
    assert t1["as_of"] == pd.Timestamp("2026-12-06")

    earlier = marky_tags.latest_marky_asof(frame, "2026-11-30")
    t1_early = earlier.loc[earlier["thesis_id"] == "T1"].iloc[0]
    assert int(t1_early["status_ordinal"]) == 0
    assert "T9" not in set(earlier["thesis_id"])


def test_cher_ticker_split(no_network):
    frame = cher_tags.load_cher_tags(LABELS / "cher_tags.csv")
    hbm = frame.loc[frame["tag_id"] == "cher_hbm"].iloc[0]
    assert hbm["tickers"] == ["MU", "PASS1"]

    asof = cher_tags.cher_asof(frame, "2026-12-06")
    assert "cher_future" not in set(asof["tag_id"])
    exploded = cher_tags.explode_cher_tickers(asof)
    assert set(exploded["ticker"]) == {"MU", "PASS1", "MP", "FAIL1"}


def test_intersection_screen_pass_fail_and_catalyst(no_network):
    stub_screens = pd.DataFrame(
        [
            {"ticker": "PASS1", "pass": True, "reasons": ""},
            {"ticker": "FAIL1", "pass": False, "reasons": "below_min_book_to_market"},
            {"ticker": "MU", "pass": False, "reasons": "missing_fundamentals"},
            {"ticker": "MP", "pass": True, "reasons": ""},
        ]
    )
    out = thesis_intersection.build_thesis_intersection(
        "2026-12-06",
        marky_path=LABELS / "marky_labels.csv",
        cher_path=LABELS / "cher_tags.csv",
        calendar_path=LABELS / "catalysts_overlap.csv",
        screen_results=stub_screens,
    )
    assert not out.empty

    passer = out.loc[out["ticker"] == "PASS1"]
    assert not passer.empty
    assert bool(passer.iloc[0]["screen_pass"]) is True

    failer = out.loc[out["ticker"] == "FAIL1"]
    assert not failer.empty
    assert bool(failer.iloc[0]["screen_pass"]) is False

    # Missing fundamentals → null screen_pass + reason (not a hard False).
    mu = out.loc[out["ticker"] == "MU"].iloc[0]
    assert pd.isna(mu["screen_pass"]) or mu["screen_pass"] is None
    assert "missing_fundamentals" in mu["reasons"]

    mp = out.loc[out["ticker"] == "MP"]
    assert not mp.empty
    assert "china_ga_ge_export_2023" in str(mp.iloc[0]["catalyst_event_ids"])

    # Latest T1 is working; T10 not working falsifier-style row present.
    assert 1 in set(out.loc[out["thesis_id"] == "T1", "status_ordinal"])
    assert -1 in set(out.loc[out["thesis_id"] == "T10", "status_ordinal"])


def test_intersection_no_network_with_fixtures(no_network):
    out = thesis_intersection.build_thesis_intersection(
        "2026-12-06",
        marky_path=LABELS / "marky_labels.csv",
        cher_path=LABELS / "cher_tags.csv",
        calendar_path=LABELS / "catalysts_overlap.csv",
        screen_results=pd.DataFrame(columns=["ticker", "pass", "reasons"]),
    )
    assert "thesis_id" in out.columns
    assert "ZZZZ" not in set(out["ticker"].dropna())


def test_seed_paths_load(no_network):
    marky = marky_tags.load_marky_labels(config.MARKY_LABELS_SEED_PATH)
    cher = cher_tags.load_cher_tags(config.CHER_TAGS_SEED_PATH)
    assert "T1" in set(marky["thesis_id"])
    assert any(int(x) < 0 for x in marky["status_ordinal"])
    assert len(cher) >= 2
