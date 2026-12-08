# Budget vs. Actuals & Variance Analysis

Five-year municipal budget reconciliation and department variance audit for the
City of Los Angeles Controller open ledger (dataset `uyzw-yi8n`), FY2022–FY2026
complete years with FY2027 quarantined as in-progress.

## What’s in this folder

| Path | Role |
| --- | --- |
| `index.html` + `data.js` | Published interactive dashboard (this case study page) |
| `sql/variance_analysis.sql` | Fund-class, department variance, and repeat-overrun views |
| `python/run.py` | Load → reconcile → SQLite views → dashboard build |
| `tests/test_pipeline.py` | Exact accounting identities and FY2027 quarantine checks |

Raw open-data JSON extracts (~15 MB) and the SQLite database are not republished
here. Download the source from the Controller portal, then place yearly files at
`data/raw/la_budget_fyYYYY.json` before running the pipeline.

## Data provenance

- Source: [City Budget and Expenditures](https://data.lacity.org/A-Well-Run-City/City-Budget-and-Expenditures/uyzw-yi8n)
  (City of Los Angeles Controller Open Data).
- Scope used here: fiscal years 2022–2027 (complete years 2022–2026 only for
  full-year variance scoring).

## Reproduce

1. Export or download yearly slices of `uyzw-yi8n` into
   `data/raw/la_budget_fy2022.json` … `la_budget_fy2027.json`.
2. From this directory:

```bash
python3 python/run.py
python3 -m unittest tests.test_pipeline -v
```

Requires Python 3.10+ (stdlib only). Running the pipeline recreates
`data/budget_actuals.db`, `outputs/`, and `dashboard/index.html`.

## Headline result

Isolating General Fund (Fund 100) from proprietary utility / enterprise funds
removes a fake ~$18B overrun caused by $0-adopted proprietary spending. On the
reconciled General Fund, mid-year revisions and nine major departments over
adopted budget in all five complete years are the operating story.
