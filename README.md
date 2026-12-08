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
- Free v1 data only (Yahoo, FRED/ALFRED, Ken French, Nasdaq Trader listings,
  SEC EDGAR companyfacts for fundamentals; Marky/Cher and catalyst screens wait
  for later phases)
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

## Fundamentals (SEC EDGAR)

- Source: free SEC **`company_tickers.json`** (CIK map) and **`companyfacts`**
  XBRL JSON for a small allowlisted fact set (`config.EDGAR_FACT_TAGS`).
- Cache root: `data/edgar/` (`EDGAR_CACHE_DIR`; gitignored). CI uses fixtures
  under `tests/fixtures/edgar/`.
- **Fair access:** set `SEC_USER_AGENT` to a contact string before live pulls
  (`scripts/refresh_edgar.py` refuses the placeholder from `.env.example`).
- **Point-in-time:** fundamentals use filing date `filed ≤ as_of`; CIK maps use
  the newest dated snapshot with `map_as_of ≤ as_of`.

```bash
export SEC_USER_AGENT="QuirkMacro research you@example.com"
PYTHONPATH=. python scripts/refresh_edgar.py --tickers AAPL,MSFT --as-of 2026-12-01
```

## Screens (report-only)

- `modules/screens.py` applies value-leaning filters (market cap, book-to-market,
  liabilities/equity, positive equity) to the Phase 1 tradable universe. Output is
  **research only** — no weights, orders, or price targets.
- Local runner (not CI):

```bash
PYTHONPATH=. python scripts/run_screens.py --as-of 2026-12-01
# writes data/screens_{as_of}.csv (gitignored)
```

## Catalyst calendar

- Dated supply-shock / policy / capacity events linked to US/ADR tickers.
- Committed seed: `data/catalysts/catalyst_calendar.seed.csv` (override locally
  with env `CATALYST_CALENDAR_PATH`). CI uses copies under `tests/fixtures/catalysts/`.
- Required columns: `event_id`, `event_date` (YYYY-MM-DD), `title`, `tickers`
  (pipe- or semicolon-separated), `source`. Optional: `notes`, `region`, `theme`.
- Loader: `modules/catalyst_calendar.py` (validates rows and rejects duplicate
  `event_id`).

## Event study (report-only)

- `modules/event_study.py` measures linked names vs **VOO** around each catalyst
  date using Yahoo daily prices (fixture/cache-first). Output is **research only**
  — not trade recommendations; CSV columns avoid buy/sell/hold language.
- Window knobs in `config.py`: `EVENT_STUDY_PRE_DAYS`, `EVENT_STUDY_POST_DAYS`
  (trading days before/after the event trading day on the VOO calendar).
- **CAR** (cumulative abnormal return vs VOO): difference of chained simple
  returns from the first window day through each report day (stock − VOO).
- Tickers outside the Phase 1 tradable universe stay in the report with
  `in_universe=False`. Missing paired price days are skipped (audit count in
  summary), not forward-filled.
- Local runner (not CI):

```bash
PYTHONPATH=. python scripts/run_event_study.py --all
# or: --event-id china_ga_ge_export_2023
# writes data/event_studies/event_study_daily.csv and event_study_summary.csv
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
