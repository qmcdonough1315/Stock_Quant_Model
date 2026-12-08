# Design notes

Long-only stock-selection research sleeve. No Databento, no Supabase client
calls, no paper trading, and no scheduled GitHub Actions in Phases 0–5.

## Phase 0

Structure-only scaffold: vendored PIT + Ridge+Kalman helpers, stock-local
config stand-ins, Supabase exporter denylist (`stock_` prefix only).

## Phase 1

Lands:

- Point-in-time **tradable universe** of US common stocks + ADRs
  (`modules/universe.py`), sourced from free Nasdaq Trader symbol directories
  with an explicit ADR overlay
- **Yahoo** daily OHLCV for equities and VOO (`modules/data_hooks.py`)
- Thin **FRED / ALFRED** and **Ken French** wrappers that join only through
  vendored `macro_asof` / `ken_french_asof`
- Local refresh script `scripts/refresh_free_data.py` (not CI)

## Phase 2

Lands:

- **CIK map** from SEC `company_tickers.json` with dated snapshots
  (`modules/cik_map.py`) — at decision date `t`, only a map whose `as_of ≤ t`
- **Companyfacts fundamentals** with a minimal us-gaap tag allowlist and
  filing-date PIT joins (`modules/fundamentals.py`): at `t`, only facts with
  `filed ≤ t` (period `end` does not extend visibility)
- **Report-only value screens** (`modules/screens.py`) over the Phase 1
  universe — fail closed on missing inputs; rank passers by book-to-market
- Local `scripts/refresh_edgar.py` and `scripts/run_screens.py` (not CI)

## Phase 3

Lands:

- **Catalyst calendar** (`modules/catalyst_calendar.py`) — committed seed at
  `data/catalysts/catalyst_calendar.seed.csv` (optional override via
  `CATALYST_CALENDAR_PATH`)
- **Report-only event study vs VOO** (`modules/event_study.py`) — daily simple
  returns and cumulative abnormal return (CAR) defined as the difference of
  chained simple returns (ticker − VOO) from the window start through each day;
  missing price days are skipped (not forward-filled). Linked tickers outside
  the Phase 1 tradable universe remain in the report with `in_universe=False`.
- Local `scripts/run_event_study.py` (not CI)

## Phase 4

Lands:

- **Marky thesis labels** (`modules/marky_tags.py`) — committed seed at
  `data/labels/marky_labels.seed.csv`; latest `as_of ≤ t` per `thesis_id`
- **Cher theme tags** (`modules/cher_tags.py`) — committed seed at
  `data/labels/cher_tags.seed.csv`; fixtures only (no live scrape / PDF parse)
- **Report-only intersection** (`modules/thesis_intersection.py`) — Marky × Cher
  × optional Phase 2 screen pass/fail × Phase 3 catalyst event links
- Local `scripts/run_thesis_intersection.py` (not CI)

## Phase 5 (this phase)

Lands:

- **Report-only VOO-benchmarked sleeve backtest** with **unit capital** (NAV
  starts at 1.0). `SLEEVE_CAPITAL_USD` stays **0** — no dollar paper ledger.
- Equal-weight selector (`modules/stock_selector.py`) over Phase 4 intersection
  + Phase 1 tradable membership, with status / screen / optional Cher filters
  and a max-names cap
- Walk-forward engine (`modules/stock_backtest.py`) vs `VOO`; pre-tax metrics
  only; survivorship warning when membership history is incomplete
- Local `scripts/run_stock_backtest.py` (not CI)

## Deferred (later phases)

- UAMY-vs-VNP gate
- Dollar paper ledger / lot tracking when Quinn accepts OOS quality
  (`SLEEVE_CAPITAL_USD > 0`) — distinct from Phase 5 unit-NAV measurement
- After-tax / federal TLH simulation before any “≥2% vs VOO after tax” claim
- quirkmacro.com Stocks tab / pick log
- `apply_delist` price/return clipping (no real delist source yet)

## Isolation

`ETF_Quant_Model` remains the ETF book. This repo must never write the ETF
Supabase tables listed in `README.md` / `modules/supabase_exporter.py`.
