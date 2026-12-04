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
- Free v1 data only (Yahoo, FRED/ALFRED, Ken French, Nasdaq Trader listings;
  SEC EDGAR and Marky/Cher wait for later phases)
- Federal TLH in scope for the long book (not implemented in Phase 1)
- Benchmark: VOO
- Long-short and margin: out of scope

## Universe

- Source: free **Nasdaq Trader** symbol directories only (`nasdaqlisted.txt` /
  `otherlisted.txt`). ETF and test-issue flags plus name/symbol heuristics
  drop ETFs, ETNs, warrants, units, preferreds, closed-end funds, and test
  issues.
- **ADR status** comes only from an explicit overlay CSV (or fixture
  `listing_type` column) — never inferred from the security name.
- Starting liquidity floors in `config.py`: `MIN_PRICE_USD = 5`,
  `MIN_DOLLAR_ADV_USD = 1_000_000` (20-trading-day dollar volume),
  `STOCK_MIN_LISTED_MONTHS = 12`.
- Point-in-time membership calls vendored `universe_asof` with an explicit
  stock history frame (never the missing ETF default CSV).
- **Survivorship caveat:** a live Nasdaq dump is a snapshot, not a
  CRSP-quality dead-name list. `STOCK_SURVIVORSHIP_COMPLETE = False`. Dated
  snapshots land under `data/universe_snapshots/`; research tests use the
  committed fixture that includes at least one delisted name.

## Data

- Yahoo daily OHLCV (equities + VOO), FRED unrevised credit series, ALFRED
  vintages for CPIAUCSL / M2SL / INDPRO, and Ken French FF5 + momentum.
- On-disk cache root: `data/` (`DATA_CACHE_DIR`; gitignored). Fixtures for CI
  live under `tests/fixtures/`.
- PIT joins reuse vendored `macro_asof` and `ken_french_asof` (publication lag
  = 1 month).
- Local refresh (not CI):

```bash
export FRED_API_KEY=your_key   # see .env.example
PYTHONPATH=. python scripts/refresh_free_data.py --tickers AAPL,MSFT \
  --adr-overlay path/to/adr_tickers.csv
```

## Setup

```bash
python3.12 -m venv .venv   # or python3.14
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
PYTHONPATH=. python -m pytest tests/ -q
```

No live network in CI. No Databento, no paper trading, no scheduled workflows
in this phase.
