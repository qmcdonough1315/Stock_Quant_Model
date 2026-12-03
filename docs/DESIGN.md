# Design notes (Phase 0)

Structure-only scaffold for a **long-only stock-selection research** sleeve.
No live data pulls, no Databento, no Supabase client calls, no paper trading,
and no scheduled GitHub Actions in this phase.

## Deferred (later phases)

Supply-shock selection design lives **outside this repo for now**. Landing
later:

- Tradable / research universe construction
- Factor and supply-shock screens
- UAMY-vs-VNP gate
- Marky thesis labels
- VOO-benchmarked backtest

## Isolation

`ETF_Quant_Model` remains the ETF book. This repo must never write the ETF
Supabase tables listed in `README.md` / `modules/supabase_exporter.py`.
