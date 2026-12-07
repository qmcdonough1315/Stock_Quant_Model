# Design notes

Long-only stock-selection research sleeve. No Databento, no Supabase client
calls, no paper trading, and no scheduled GitHub Actions in Phases 0–1.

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

## Phase 2 (this phase)

Lands:

- **CIK map** from SEC `company_tickers.json` with dated snapshots
  (`modules/cik_map.py`) — at decision date `t`, only a map whose `as_of ≤ t`
- **Companyfacts fundamentals** with a minimal us-gaap tag allowlist and
  filing-date PIT joins (`modules/fundamentals.py`): at `t`, only facts with
  `filed ≤ t` (period `end` does not extend visibility)
- **Report-only value screens** (`modules/screens.py`) over the Phase 1
  universe — fail closed on missing inputs; rank passers by book-to-market
- Local `scripts/refresh_edgar.py` and `scripts/run_screens.py` (not CI)

## Deferred (later phases)

- Catalyst calendar and event study vs VOO
- Marky / Cher thesis labels intersected with screens
- UAMY-vs-VNP gate
- Marky thesis labels
- VOO-benchmarked backtest
- `apply_delist` price/return clipping (no real delist source yet)

## Isolation

`ETF_Quant_Model` remains the ETF book. This repo must never write the ETF
Supabase tables listed in `README.md` / `modules/supabase_exporter.py`.
