# U.S. Retail & E-Commerce Forecasting

Walk-forward monthly revenue forecasting and e-commerce share analysis on
official U.S. Census Bureau Monthly Retail Trade Survey (MRTS) data, Not
Seasonally Adjusted, nominal USD (millions), retrieved via FRED.

## What’s in this folder

| Path | Role |
| --- | --- |
| `index.html` + `data.js` | Published interactive dashboard (this case study page) |
| `sql/analysis.sql` | SQLite / PostgreSQL-compatible window-function views |
| `python/run.py` | Load → SQLite → walk-forward backtest → dashboard build |
| `tests/test_pipeline.py` | Completeness, model selection, and interval checks |
| `data/raw/*.csv` | Twelve FRED MRTS series (Jan 2015 – Sep 2026) |

The regenerated SQLite database and `outputs/` artifacts are not checked in.
Running the pipeline recreates them under `data/retail_mrts.db`, `outputs/`,
and `dashboard/index.html`.

## Reproduce

From this directory:

```bash
python3 python/run.py
python3 -m unittest tests.test_pipeline -v
```

Requires Python 3.10+ (stdlib only: `csv`, `json`, `math`, `sqlite3`, `pathlib`).

## Headline result

On 24 expanding-window origins (Oct 2024 – Sep 2026), seasonal + trailing YoY
drift is the selected 1-step model for total U.S. retail & food services, with
sub-2.5% wMAPE. E-commerce share of retail trade rose from 8.9% (2015) to
17.5% (2025) and did not revert after the 2020 jump.
