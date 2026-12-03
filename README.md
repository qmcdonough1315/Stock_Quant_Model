# Stock_Quant_Model

Python **3.12+** research repo for a **stock-picking** paper sleeve (Quinn runs
3.14 locally). The ETF book stays in
[`ETF_Quant_Model`](https://github.com/qmcdonough1315/ETF_Quant_Model); this
repo reuses only a pinned skeleton of point-in-time and Ridge+Kalman helpers
(see [`docs/VENDOR.md`](docs/VENDOR.md)).

## Isolation (hard rule)

This repo must **NEVER** write to these ETF-book Supabase tables:

- `factor_predictions`
- `paper_portfolio`
- `paper_lots`
- `option_iv_history`
- `option_iv_rank_latest`
- `cash_yield_matrix`
- `cash_engine_summary`

Stock writers may only use table names that start with `stock_`. The Phase 0
exporter in `modules/supabase_exporter.py` enforces both rules and does not
import a Supabase client.

## Book scope (Quinn 2026-12-03)

- Long-only paper sleeve; `SLEEVE_CAPITAL_USD = 0` until a later phase beats
  **VOO** out of sample
- Tradable universe: US-listed stocks + ADRs; non-US listings research-only
- Free v1 data only (Yahoo, SEC EDGAR, FRED, Ken French, committed
  Marky/Cher snapshots) — not wired in Phase 0
- Federal TLH in scope for the long book
- Benchmark: VOO
- Long-short and margin: out of scope

## Setup

```bash
python3.12 -m venv .venv   # or python3.14
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
PYTHONPATH=. pytest tests/ -q
```

Phase 0 is structure only: no live pulls, no Databento, no paper trading, no
scheduled workflows.
