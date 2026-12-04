# Design notes

Long-only stock-selection research sleeve. No Databento, no Supabase client
calls, no paper trading, and no scheduled GitHub Actions in Phases 0–1.

## Phase 0

Structure-only scaffold: vendored PIT + Ridge+Kalman helpers, stock-local
config stand-ins, Supabase exporter denylist (`stock_` prefix only).

## Phase 1 (this phase)

Lands:

- Point-in-time **tradable universe** of US common stocks + ADRs
  (`modules/universe.py`), sourced from free Nasdaq Trader symbol directories
  with an explicit ADR overlay
- **Yahoo** daily OHLCV for equities and VOO (`modules/data_hooks.py`)
- Thin **FRED / ALFRED** and **Ken French** wrappers that join only through
  vendored `macro_asof` / `ken_french_asof`
- Local refresh script `scripts/refresh_free_data.py` (not CI)

## Deferred (later phases)

- SEC EDGAR filings / companyfacts / fundamentals / CIK mapping
- Factor and supply-shock screens
- UAMY-vs-VNP gate
- Marky thesis labels
- VOO-benchmarked backtest
- `apply_delist` price/return clipping (no real delist source yet)

## Isolation

`ETF_Quant_Model` remains the ETF book. This repo must never write the ETF
Supabase tables listed in `README.md` / `modules/supabase_exporter.py`.
