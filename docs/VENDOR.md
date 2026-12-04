# Vendored ETF skeleton

This repo vendors a **minimal, pinned** copy of helpers from
[`qmcdonough1315/ETF_Quant_Model`](https://github.com/qmcdonough1315/ETF_Quant_Model).
Adaptations for the stock book live **only in this repo**. Bug fixes to these
files upstream must be **ported by hand** (no submodule / auto-sync).

## Source pin

| Field | Value |
| --- | --- |
| Source repo | `qmcdonough1315/ETF_Quant_Model` |
| Ref | `main` at scaffold start |
| Full SHA | `686860fb3c1585f404773389d6523162e87c46cd` |
| Short SHA | `686860f` |

## Vendored files

| File | Notes |
| --- | --- |
| `modules/point_in_time.py` | Byte-identical to ETF `@686860f` |
| `modules/dynamic_beta_estimator.py` | Byte-identical to ETF `@686860f` |
| `modules/__init__.py` | Empty package marker (same as ETF `@686860f`) |

SHA-256 at pin (for identity checks):

- `modules/point_in_time.py` → `0dd586bff4268f9606538f2517c2c9c64d8f677a5d22a6a28e71d60e83b9d025`
- `modules/dynamic_beta_estimator.py` → `ab681e3f083f58a6faf8a02026741fb3da31884015b2ef84eb8eaf339f1458fa`
- `modules/__init__.py` → `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty)

## Config stand-ins (not vendored)

Both vendored modules `import config` and read ETF-book symbol names. Phase 0
keeps those files **byte-identical**, so this repo’s `config.py` defines
**stock-local stand-ins** for every symbol they need (empty or stock-shaped),
each commented with “placeholder” and the consuming module. See `config.py`.

That is an adaptation of the **config surface**, not of the vendored sources.
Do **not** edit the two module files to rename ETF symbols.

## Deliberately not copied

Among other ETF artifacts: `data_ingestion.py`, `factor_forecaster.py`,
`portfolio_optimizer.py`, ETF `config.py` (`ETF_CATEGORIES`, options/paper
constants), `main.py`, options / paper-portfolio / `etf_orders` / Alpaca / IV
bootstrap modules, other workflows, and data caches. Runtime pins omit
`lightgbm`, `pandas-datareader`, `supabase`, `databento`, `thetadata`, and
`alpaca-py`. Phase 1 adds stock-local `yfinance` + `requests` only (see
`requirements.txt`); do not vendor ETF `data_ingestion.py`.
