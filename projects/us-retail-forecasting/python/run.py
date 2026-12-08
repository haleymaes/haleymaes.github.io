"""Build the U.S. Retail & E-Commerce Revenue Forecasting analysis and dashboard.

Data source: U.S. Census Bureau Monthly Retail Trade Survey (MRTS), Not Seasonally
Adjusted, nominal USD (millions), retrieved via Federal Reserve Economic Data (FRED).
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "retail_mrts.db"
SQL_PATH = ROOT / "sql" / "analysis.sql"
OUT_DIR = ROOT / "outputs"
DASH_PATH = ROOT / "dashboard" / "index.html"

START_MONTH = "2015-01"
Z_80 = 1.2815515655446004

SERIES_META = [
    ("MRTSSM44X72USN", "44X72", "Retail & Food Services", True, False),
    ("MRTSSM44000USN", "44000", "Retail Trade (excl. Food Services)", False, False),
    ("MRTSSM4541USN", "4541", "E-Commerce & Nonstore", True, True),
    ("MRTSSM441USN", "441", "Motor Vehicles & Parts", False, True),
    ("MRTSSM7225USN", "7225", "Restaurants & Eating Places", True, True),
    ("MRTSSM4451USN", "4451", "Grocery Stores", True, True),
    ("MRTSSM452USN", "452", "General Merchandise", False, True),
    ("MRTSSM444USN", "444", "Building Materials & Garden", False, True),
    ("MRTSSM446USN", "446", "Health & Personal Care", False, True),
    ("MRTSSM448USN", "448", "Clothing & Accessories", False, True),
    ("MRTSSM442USN", "442", "Furniture & Home Furnishings", False, True),
    ("MRTSSM443USN", "443", "Electronics & Appliances", False, True),
]

MODEL_ORDER = ["seasonal_yoy_drift", "seasonal_naive", "fourier_trend", "naive_last"]
MODEL_LABELS = {
    "seasonal_yoy_drift": "Seasonal + trailing YoY drift",
    "seasonal_naive": "Seasonal naive (same month last year)",
    "fourier_trend": "Linear trend + Fourier seasonality",
    "naive_last": "Naive last month",
}


def load_raw_series() -> list[dict]:
    records: list[dict] = []
    for sid, naics, name, _is_focus, _is_cat in SERIES_META:
        path = RAW_DIR / f"{sid}.csv"
        if not path.exists():
            raise FileNotFoundError(f"Missing raw series file: {path}")
        with path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            header = next(reader)
            if len(header) != 2:
                raise ValueError(f"Unexpected CSV header in {path}: {header}")
            for dt, val in reader:
                if dt < f"{START_MONTH}-01" or val in ("", "."):
                    continue
                records.append(
                    {
                        "series_id": sid,
                        "naics_code": naics,
                        "category_name": name,
                        "month": dt[:7],
                        "sales_usd_m": float(val),
                    }
                )
    return records


def build_sqlite(records: list[dict]) -> sqlite3.Connection:
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE monthly_retail_sales (
          series_id TEXT NOT NULL,
          naics_code TEXT NOT NULL,
          category_name TEXT NOT NULL,
          month TEXT NOT NULL,
          sales_usd_m REAL NOT NULL,
          PRIMARY KEY (series_id, month)
        )
        """
    )
    conn.executemany(
        """
        INSERT INTO monthly_retail_sales (series_id, naics_code, category_name, month, sales_usd_m)
        VALUES (:series_id, :naics_code, :category_name, :month, :sales_usd_m)
        """,
        records,
    )
    conn.executescript(SQL_PATH.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def solve_ols(X: list[list[float]], y: list[float]) -> list[float]:
    k = len(X[0])
    n = len(X)
    A = [[sum(X[i][r] * X[i][c] for i in range(n)) for c in range(k)] for r in range(k)]
    b = [sum(X[i][r] * y[i] for i in range(n)) for r in range(k)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(A[r][col]))
        A[col], A[piv] = A[piv], A[col]
        b[col], b[piv] = b[piv], b[col]
        for r in range(col + 1, k):
            fac = A[r][col] / A[col][col]
            for c in range(col, k):
                A[r][c] -= fac * A[col][c]
            b[r] -= fac * b[col]
    beta = [0.0] * k
    for r in range(k - 1, -1, -1):
        beta[r] = (b[r] - sum(A[r][c] * beta[c] for c in range(r + 1, k))) / A[r][r]
    return beta


def fourier_features(t: int) -> list[float]:
    w = 2.0 * math.pi * t / 12.0
    return [1.0, float(t), math.sin(w), math.cos(w), math.sin(2.0 * w), math.cos(2.0 * w)]


def predict_horizon(hist: list[float], model: str, h: int) -> float:
    n = len(hist)
    if model == "naive_last":
        return hist[-1]
    if model == "seasonal_naive":
        return hist[n - 12 + (h - 1)]
    if model == "seasonal_yoy_drift":
        yoy_ratio = sum(hist[-12:]) / sum(hist[-24:-12])
        return hist[n - 12 + (h - 1)] * yoy_ratio
    if model == "fourier_trend":
        X = [fourier_features(t) for t in range(n)]
        beta = solve_ols(X, hist)
        f = fourier_features(n + h - 1)
        return sum(beta[j] * f[j] for j in range(len(beta)))
    raise ValueError(f"Unknown model: {model}")


def add_months(ym: str, delta: int) -> str:
    y, m = map(int, ym.split("-"))
    total = y * 12 + (m - 1) + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    if not s:
        return 0.0
    pos = (len(s) - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def evaluate_series(months: list[str], vals: list[float], origins: int = 24) -> dict:
    n = len(vals)
    start_idx = n - origins
    metrics: dict[str, dict] = {}
    for model in MODEL_ORDER:
        horizons = {}
        for h in (1, 2, 3):
            errs = []
            acts = []
            for orig in range(start_idx, n - (h - 1)):
                hist = vals[:orig]
                target = vals[orig + h - 1]
                pred = predict_horizon(hist, model, h)
                errs.append(target - pred)
                acts.append(target)
            mae = sum(abs(e) for e in errs) / len(errs)
            rmse = math.sqrt(sum(e * e for e in errs) / len(errs))
            wmape = sum(abs(e) for e in errs) / sum(abs(a) for a in acts)
            bias = sum(errs) / len(errs)
            horizons[h] = {
                "horizon": h,
                "n": len(errs),
                "mae": round(mae, 1),
                "rmse": round(rmse, 1),
                "wmape": round(wmape, 6),
                "bias": round(bias, 1),
            }
        metrics[model] = horizons

    # Select lowest h=1 MAE (tie-breaker: MODEL_ORDER)
    selected = min(MODEL_ORDER, key=lambda m: metrics[m][1]["mae"])

    # Observed YoY rates over the last 24 months for empirical downside/upside bands
    yoy_rates = [(vals[i] - vals[i - 12]) / vals[i - 12] for i in range(n - 24, n)]
    downside_rate = percentile(yoy_rates, 0.10)
    upside_rate = percentile(yoy_rates, 0.90)
    t12_yoy = sum(vals[-12:]) / sum(vals[-24:-12]) - 1.0

    # 6-month forward forecast from the last complete month
    last_month = months[-1]
    forward = []
    for h in range(1, 7):
        f_month = add_months(last_month, h)
        prior_yr_val = vals[n - 12 + (h - 1)]
        prior_yr_month = months[n - 12 + (h - 1)]
        base = predict_horizon(vals, selected, h)
        if h <= 3:
            rmse_h = metrics[selected][h]["rmse"]
            lo = round(base - Z_80 * rmse_h, 1)
            hi = round(base + Z_80 * rmse_h, 1)
            published = True
        else:
            lo = None
            hi = None
            published = False
        forward.append(
            {
                "month": f_month,
                "horizon": h,
                "base": round(base, 1),
                "residual_interval_low": lo,
                "residual_interval_high": hi,
                "interval_published": published,
                "scenario_downside": round(prior_yr_val * (1.0 + downside_rate), 1),
                "scenario_upside": round(prior_yr_val * (1.0 + upside_rate), 1),
                "prior_year_month": prior_yr_month,
                "prior_year_sales": round(prior_yr_val, 1),
            }
        )

    return {
        "selected_model": selected,
        "selected_model_label": MODEL_LABELS[selected],
        "backtest_window": f"{months[start_idx]} to {months[-1]}",
        "origins": origins,
        "models_h1": {m: metrics[m][1] for m in MODEL_ORDER},
        "models_all_horizons": metrics,
        "growth_scenarios": {
            "t12_yoy": round(t12_yoy, 6),
            "downside_p10_yoy": round(downside_rate, 6),
            "upside_p90_yoy": round(upside_rate, 6),
            "n_months": len(yoy_rates),
        },
        "forward": forward,
    }


def render_dashboard(payload: dict) -> str:
    data_json = json.dumps(payload, separators=(",", ":"))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>U.S. Retail &amp; E-Commerce Forecasting | Haley Maes</title>
  <meta name="description" content="Walk-forward monthly revenue forecasting and e-commerce share shift on official U.S. Census MRTS data (USD, 2015–2026)." />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,600&family=Libre+Caslon+Display&family=Libre+Caslon+Text:ital,wght@0,400;0,700;1,400&display=swap" />
  <style>
    :root {{
      --paper: #F7F3EF;
      --card: #FFFDF9;
      --dark: #191716;
      --dark-soft: #24211F;
      --ink: #191716;
      --muted: #5F5852;
      --line: rgba(25, 23, 22, 0.12);
      --dark-line: rgba(255, 250, 244, 0.14);
      --blush: #E8A8B3;
      --blush-deep: #B55B6E;
      --champagne: #D4B595;
      --serif: "Libre Caslon Display", "Libre Caslon Text", Georgia, serif;
      --sans: "DM Sans", -apple-system, BlinkMacSystemFont, sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; background: var(--paper); color: var(--ink); font-family: var(--sans); line-height: 1.55; }}
    a {{ color: inherit; }}
    .wrap {{ width: min(1120px, calc(100% - 40px)); margin: 0 auto; }}
    .nav {{ border-bottom: 1px solid var(--line); padding: 18px 0; background: rgba(247, 243, 239, 0.92); position: sticky; top: 0; z-index: 20; backdrop-filter: blur(10px); }}
    .nav__inner {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; }}
    .nav__brand {{ font-family: var(--serif); font-size: 1.35rem; letter-spacing: 0.04em; text-transform: uppercase; text-decoration: none; }}
    .nav__tag {{ font-size: 0.78rem; letter-spacing: 0.14em; text-transform: uppercase; color: var(--muted); }}
    .hero {{ padding: 48px 0 32px; }}
    .hero__grid {{ display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 36px; align-items: end; }}
    .eyebrow {{ margin: 0 0 10px; font-size: 0.74rem; font-weight: 600; letter-spacing: 0.16em; text-transform: uppercase; color: var(--blush-deep); }}
    h1 {{ margin: 0; font-family: var(--serif); font-weight: 400; font-size: clamp(2.5rem, 5vw, 4.1rem); line-height: 0.98; letter-spacing: -0.02em; }}
    .lede {{ margin: 0 0 14px; font-size: 1.02rem; color: var(--muted); }}
    .tools {{ display: flex; flex-wrap: wrap; gap: 8px; list-style: none; padding: 0; margin: 0; }}
    .tools li {{ font-size: 0.76rem; padding: 5px 11px; border: 1px solid var(--line); border-radius: 999px; background: var(--card); }}
    .stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 28px; padding-top: 22px; border-top: 1px solid var(--line); }}
    .stat {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px; }}
    .stat dt {{ font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); }}
    .stat dd {{ margin: 6px 0 0; font-family: var(--serif); font-size: clamp(1.7rem, 2.7vw, 2.3rem); line-height: 1.05; }}
    .stat small {{ display: block; margin-top: 4px; font-size: 0.78rem; color: var(--muted); }}
    section {{ margin: 28px 0; }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 26px 28px; }}
    .card--dark {{ background: var(--dark); color: #F7F3EF; border-color: rgba(255,255,255,0.08); }}
    .card__top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }}
    .card__title {{ margin: 0; font-family: var(--serif); font-weight: 400; font-size: 1.65rem; }}
    .chip {{ font-size: 0.72rem; letter-spacing: 0.12em; text-transform: uppercase; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--line); color: var(--muted); }}
    .card--dark .chip {{ border-color: var(--dark-line); color: var(--champagne); }}
    .note {{ margin: 0 0 18px; font-size: 0.92rem; color: var(--muted); max-width: 78ch; }}
    .card--dark .note {{ color: rgba(247, 243, 239, 0.74); }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
    .controls button {{
      font: 500 0.82rem/1 var(--sans); padding: 9px 14px; border-radius: 999px;
      border: 1px solid var(--dark-line); background: transparent; color: rgba(247, 243, 239, 0.8); cursor: pointer;
    }}
    .controls button[aria-pressed="true"] {{ background: var(--blush); color: var(--dark); border-color: var(--blush); font-weight: 600; }}
    .controls--sub button[aria-pressed="true"] {{ background: #F7F3EF; color: var(--dark); border-color: #F7F3EF; }}
    .legend {{ display: flex; flex-wrap: wrap; gap: 18px; font-size: 0.78rem; color: rgba(247, 243, 239, 0.72); margin: 10px 0 6px; }}
    .legend i {{ display: inline-block; width: 14px; height: 3px; vertical-align: middle; margin-right: 6px; border-radius: 2px; }}
    .chart-box {{ width: 100%; overflow-x: auto; }}
    svg.main-chart {{ width: 100%; height: auto; display: block; }}
    .months {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }}
    .months button {{
      font: 500 0.78rem/1 var(--sans); padding: 7px 12px; border-radius: 8px;
      border: 1px solid var(--dark-line); background: var(--dark-soft); color: #F7F3EF; cursor: pointer;
    }}
    .months button[aria-pressed="true"] {{ border-color: var(--blush); background: rgba(232, 168, 179, 0.16); color: #FFF; }}
    .readout {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--dark-line); }}
    .readout span {{ display: block; font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.1em; color: rgba(247, 243, 239, 0.65); }}
    .readout strong {{ display: block; margin-top: 4px; font-size: 1.15rem; font-weight: 600; }}
    .split {{ display: grid; grid-template-columns: 1fr 1fr; gap: 22px; }}
    table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: 0.9rem; }}
    th, td {{ padding: 9px 8px; text-align: right; border-bottom: 1px solid var(--line); }}
    th:first-child, td:first-child {{ text-align: left; }}
    th {{ font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); }}
    tr.is-winner td {{ font-weight: 600; background: rgba(232, 168, 179, 0.14); }}
    .bars {{ display: grid; gap: 10px; }}
    .bar-row {{ display: grid; grid-template-columns: 185px 1fr 124px; gap: 12px; align-items: center; font-size: 0.86rem; }}
    .bar-track {{ height: 10px; border-radius: 999px; background: rgba(25, 23, 22, 0.08); overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 999px; background: var(--ink); }}
    .bar-fill--accent {{ background: var(--blush-deep); }}
    .bar-val {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 500; white-space: nowrap; }}
    .fine {{ margin: 14px 0 0; font-size: 0.82rem; color: var(--muted); }}
    .card--dark .fine {{ color: rgba(247, 243, 239, 0.68); }}
    .points {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 18px; }}
    .points h3 {{ margin: 0 0 6px; font-family: var(--serif); font-weight: 400; font-size: 1.28rem; }}
    .points p {{ margin: 0; font-size: 0.92rem; color: var(--muted); }}
    footer {{ padding: 32px 0 54px; font-size: 0.84rem; color: var(--muted); border-top: 1px solid var(--line); margin-top: 40px; }}
    @media (max-width: 860px) {{
      .hero__grid, .split, .points, .readout {{ grid-template-columns: 1fr; }}
      .stats {{ grid-template-columns: repeat(2, 1fr); }}
      .bar-row {{ grid-template-columns: 130px 1fr 70px; }}
    }}
  </style>
</head>
<body>
  <header class="nav">
    <div class="wrap nav__inner">
      <a class="nav__brand" href="#top">Haley Maes</a>
      <span class="nav__tag">Case Study · U.S. Retail &amp; E-Commerce Forecasting (USD)</span>
    </div>
  </header>

  <main class="wrap" id="top">
    <header class="hero">
      <div class="hero__grid">
        <div>
          <p class="eyebrow">U.S. Census Bureau MRTS · Nominal USD</p>
          <h1>U.S. Retail &amp; E-Commerce Forecasting</h1>
        </div>
        <div>
          <p class="lede">Monthly U.S. retail sales across 141 complete months (January 2015 – September 2026), built from official U.S. Census Bureau Monthly Retail Trade data in nominal U.S. dollars. Walk-forward tested across 24 monthly origins.</p>
          <ul class="tools"><li>Python</li><li>SQL / SQLite</li><li>Walk-forward backtesting</li><li>Seasonality</li></ul>
        </div>
      </div>
      <dl class="stats" id="kpi-strip"></dl>
    </header>

    <section class="card card--dark">
      <div class="card__top">
        <h2 class="card__title" id="chart-heading">Interactive Forecast Console</h2>
        <span class="chip">USD · Not Seasonally Adjusted</span>
      </div>
      <p class="note">Switch retail categories and forecast scenarios. Every model is scored on the exact same 24 expanding-window origins (Oct 2024 – Sep 2026). The shaded 80% residual interval is published only for horizons 1–3 that were walk-forward tested.</p>

      <div class="controls" id="series-controls" role="group" aria-label="Retail category"></div>
      <div class="controls controls--sub" id="scenario-controls" role="group" aria-label="Forecast scenario"></div>

      <div class="legend">
        <span><i style="background:#F7F3EF"></i>Observed monthly sales (last 36 mos)</span>
        <span><i style="background:#E8A8B3"></i>Selected forecast scenario</span>
        <span><i style="background:rgba(212,181,149,0.45);height:10px"></i>80% residual interval (h=1–3)</span>
      </div>

      <div class="chart-box"><svg class="main-chart" id="forecast-svg" viewBox="0 0 880 300" role="img" aria-label="Monthly U.S. retail sales and 6-month forecast"></svg></div>
      <div class="months" id="month-buttons" role="group" aria-label="Forecast month"></div>
      <div class="readout">
        <div><span>Selected forecast month</span><strong id="ro-month">—</strong></div>
        <div><span>Point forecast</span><strong id="ro-point">—</strong></div>
        <div><span>80% interval / prior-year base</span><strong id="ro-band">—</strong></div>
      </div>
      <p class="fine" id="series-note"></p>
    </section>

    <div class="split">
      <section class="card">
        <div class="card__top">
          <h2 class="card__title">Walk-Forward Model Backtest</h2>
          <span class="chip">24 origins · h = 1</span>
        </div>
        <p class="note">Expanding-window 1-step evaluation (Oct 2024 – Sep 2026). Lowest MAE wins.</p>
        <table>
          <thead><tr><th>Model</th><th>MAE</th><th>RMSE</th><th>wMAPE</th><th>Bias</th></tr></thead>
          <tbody id="model-tbody"></tbody>
        </table>
        <p class="fine">Why global trend-plus-Fourier loses: fitting one linear trend from 2015 through 2026 gets pulled off-level by the 2020–2021 step change, leaving persistent negative bias. Scaling last year’s same month by trailing 12-month YoY momentum adapts to the new baseline while preserving holiday seasonality.</p>
      </section>

      <section class="card">
        <div class="card__top">
          <h2 class="card__title">The E-Commerce Structural Shift</h2>
          <span class="chip">2015 – 2025</span>
        </div>
        <p class="note">E-Commerce &amp; Nonstore (NAICS 4541) as a share of U.S. Retail Trade excluding Food Services (NAICS 44000).</p>
        <div class="bars" id="share-bars"></div>
        <p class="fine">Share climbed gradually from 8.9% (2015) to 12.0% (2019), jumped +3.5 percentage points in 2020 to 15.5%, and never reverted—reaching 17.5% in 2025 and 17.9% over the trailing 12 months.</p>
      </section>
    </div>

    <div class="split">
      <section class="card">
        <div class="card__top">
          <h2 class="card__title">Category Mix &amp; Trailing YoY Growth</h2>
          <span class="chip">Oct 2025 – Sep 2026</span>
        </div>
        <div class="bars" id="cat-bars"></div>
        <p class="fine">Trailing 12-month nominal sales across ten major U.S. Census retail &amp; food-service categories.</p>
      </section>

      <section class="card">
        <div class="card__top">
          <h2 class="card__title">Seasonal Index</h2>
          <span class="chip" id="season-chip">Last 5 complete years</span>
        </div>
        <div class="bars" id="season-bars"></div>
        <p class="fine">Calendar-month average divided by the 60-month average (Oct 2021 – Sep 2026) for the active category above.</p>
      </section>
    </div>

    <section class="card">
      <div class="card__top">
        <h2 class="card__title">Method, Scope &amp; Honest Limits</h2>
        <span class="chip">Reproducible SQL + Python</span>
      </div>
      <div class="points">
        <div>
          <h3>Official USD Source</h3>
          <p>U.S. Census Bureau Monthly Retail Trade Survey (MRTS), Not Seasonally Adjusted, nominal millions of U.S. dollars, retrieved via FRED. All 12 series span January 2015 through September 2026 (141 complete months; zero partial-month distortion).</p>
        </div>
        <div>
          <h3>No Look-Ahead Leakage</h3>
          <p>At each of the 24 walk-forward origins, every model sees strictly prior months. Trailing YoY ratios and OLS Fourier parameters are refit from scratch at every origin before scoring the next month.</p>
        </div>
        <div>
          <h3>Nominal Sales, Not Profit</h3>
          <p>MRTS measures nominal retail turnover (unadjusted for CPI inflation) and contains no cost of goods sold, margin, or return-rate lines. Forecast intervals assume normal, unbiased horizon residuals and are not extrapolated past tested horizons (h = 1–3).</p>
        </div>
        <div>
          <h3>Reconciled in SQLite</h3>
          <p>All raw CSVs load into a normalized SQLite table with ANSI SQL window-function views (<code>LAG()</code>, rolling aggregations, annual completeness checks) verified by automated unit tests.</p>
        </div>
      </div>
    </section>
  </main>

  <footer class="wrap">
    U.S. Census Bureau Monthly Retail Trade Survey (MRTS) via Federal Reserve Economic Data (FRED) · Built in Python &amp; SQL · Nominal USD.
  </footer>

  <script>
    const DATA = {data_json};
    let activeSid = "MRTSSM44X72USN";
    let activeScenario = "base";
    let activeMonthIdx = 0;

    const fmtB = (m) => m >= 1e6 ? "$" + (m / 1e6).toFixed(2) + "T" : "$" + (m / 1e3).toFixed(1) + "B";
    const fmtM = (m) => (m < 0 ? "-$" : "$") + (Math.abs(m) / 1e3).toFixed(1) + "B";
    const fmtPct = (v, signed = false) => (signed && v >= 0 ? "+" : "") + (v * 100).toFixed(1) + "%";
    const MONTH_NAMES = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    const fmtYM = (ym) => {{ const [y, m] = ym.split("-"); return MONTH_NAMES[+m - 1] + " " + y; }};

    function renderKPIs() {{
      const k = DATA.kpis;
      document.getElementById("kpi-strip").innerHTML = `
        <div class="stat"><dt>U.S. Retail &amp; Food (T12M)</dt><dd>${{fmtB(k.total_retail_food_t12_m)}}</dd><small>${{fmtPct(k.total_retail_food_yoy, true)}} vs prior 12 mos</small></div>
        <div class="stat"><dt>E-Commerce Sales (T12M)</dt><dd>${{fmtB(k.ecommerce_t12_m)}}</dd><small>${{fmtPct(k.ecommerce_yoy, true)}} YoY · fastest major channel</small></div>
        <div class="stat"><dt>E-Commerce Share of Retail</dt><dd>${{(k.ecommerce_share_t12 * 100).toFixed(1)}}%</dd><small>Up from ${{(k.ecommerce_share_2015 * 100).toFixed(1)}}% in 2015</small></div>
        <div class="stat"><dt>1-Step Forecast Error (Total)</dt><dd>${{(k.total_h1_wmape * 100).toFixed(2)}}%</dd><small>wMAPE · 24 walk-forward tests</small></div>
      `;
    }}

    function renderControls() {{
      const sc = document.getElementById("series-controls");
      sc.innerHTML = DATA.focus_order.map((sid) => {{
        const s = DATA.series[sid];
        return `<button type="button" data-sid="${{sid}}" aria-pressed="${{sid === activeSid}}">${{s.name}}</button>`;
      }}).join("");
      sc.querySelectorAll("button").forEach((b) => b.onclick = () => {{ activeSid = b.dataset.sid; activeMonthIdx = 0; renderAllDynamic(); }});

      const s = DATA.series[activeSid];
      const g = s.eval.growth_scenarios;
      const scenarios = [
        ["base", `Base · ${{fmtPct(g.t12_yoy, true)}} YoY drift`],
        ["downside", `Downside · ${{fmtPct(g.downside_p10_yoy, true)}} (p10)`],
        ["upside", `Upside · ${{fmtPct(g.upside_p90_yoy, true)}} (p90)`],
      ];
      const box = document.getElementById("scenario-controls");
      box.innerHTML = scenarios.map(([id, label]) =>
        `<button type="button" data-sc="${{id}}" aria-pressed="${{id === activeScenario}}">${{label}}</button>`
      ).join("");
      box.querySelectorAll("button").forEach((b) => b.onclick = () => {{ activeScenario = b.dataset.sc; renderAllDynamic(); }});
    }}

    function renderChart() {{
      const s = DATA.series[activeSid];
      document.getElementById("chart-heading").textContent = `${{s.name}} (NAICS ${{s.naics}}) · Monthly USD`;
      const hist = s.history.slice(-36);
      const fwd = s.eval.forward;
      const scenKey = activeScenario === "base" ? "base" : (activeScenario === "downside" ? "scenario_downside" : "scenario_upside");

      const allVals = [
        ...hist.map((d) => d.sales_usd_m),
        ...fwd.map((d) => d[scenKey]),
        ...fwd.filter((d) => d.interval_published).flatMap((d) => [d.residual_interval_low, d.residual_interval_high]),
      ];
      const minV = Math.min(...allVals) * 0.92;
      const maxV = Math.max(...allVals) * 1.05;
      const W = 880, H = 300, L = 66, R = 24, T = 20, B = 38;
      const totalPts = hist.length + fwd.length;
      const xOf = (i) => L + (W - L - R) * (i / (totalPts - 1));
      const yOf = (v) => T + (H - T - B) * (1 - (v - minV) / (maxV - minV));

      let grid = "";
      for (let t = 0; t <= 4; t++) {{
        const val = minV + (maxV - minV) * (t / 4);
        const y = yOf(val);
        grid += `<line x1="${{L}}" y1="${{y.toFixed(1)}}" x2="${{W - R}}" y2="${{y.toFixed(1)}}" stroke="rgba(255,250,244,0.1)" />`;
        grid += `<text x="${{L - 8}}" y="${{(y + 4).toFixed(1)}}" text-anchor="end" fill="rgba(247,243,239,0.58)" font-size="11">${{fmtB(val)}}</text>`;
      }}

      const histPts = hist.map((d, i) => `${{xOf(i).toFixed(1)}},${{yOf(d.sales_usd_m).toFixed(1)}}`).join(" ");
      const fwdPts = [
        `${{xOf(hist.length - 1).toFixed(1)}},${{yOf(hist[hist.length - 1].sales_usd_m).toFixed(1)}}`,
        ...fwd.map((d, j) => `${{xOf(hist.length + j).toFixed(1)}},${{yOf(d[scenKey]).toFixed(1)}}`),
      ].join(" ");

      const bandFwd = fwd.filter((d) => d.interval_published);
      const bandTop = [
        `${{xOf(hist.length - 1).toFixed(1)}},${{yOf(hist[hist.length - 1].sales_usd_m).toFixed(1)}}`,
        ...bandFwd.map((d, j) => `${{xOf(hist.length + j).toFixed(1)}},${{yOf(d.residual_interval_high).toFixed(1)}}`),
      ];
      const bandBot = [...bandFwd].reverse().map((d, idx) => {{
        const j = bandFwd.length - 1 - idx;
        return `${{xOf(hist.length + j).toFixed(1)}},${{yOf(d.residual_interval_low).toFixed(1)}}`;
      }});
      const bandPoly = [...bandTop, ...bandBot].join(" ");

      const divX = xOf(hist.length - 1);
      const selF = fwd[activeMonthIdx];
      const selX = xOf(hist.length + activeMonthIdx);
      const selY = yOf(selF[scenKey]);

      let xLabels = "";
      const allMonths = [...hist.map((d) => d.month), ...fwd.map((d) => d.month)];
      allMonths.forEach((m, i) => {{
        const isTick = i % 6 === 0 && Math.abs(i - (hist.length - 1)) > 2 && Math.abs(i - (allMonths.length - 1)) > 2;
        if (isTick || i === hist.length - 1 || i === allMonths.length - 1) {{
          xLabels += `<text x="${{xOf(i).toFixed(1)}}" y="${{H - 12}}" text-anchor="middle" fill="rgba(247,243,239,0.6)" font-size="11">${{fmtYM(m)}}</text>`;
        }}
      }});

      document.getElementById("forecast-svg").innerHTML = `
        ${{grid}}
        <line x1="${{divX.toFixed(1)}}" y1="${{T}}" x2="${{divX.toFixed(1)}}" y2="${{H - B}}" stroke="rgba(212,181,149,0.45)" stroke-dasharray="4 4" />
        <polygon points="${{bandPoly}}" fill="rgba(212,181,149,0.22)" />
        <polyline points="${{histPts}}" fill="none" stroke="#F7F3EF" stroke-width="2.4" stroke-linejoin="round" />
        <polyline points="${{fwdPts}}" fill="none" stroke="#E8A8B3" stroke-width="2.6" stroke-dasharray="6 5" stroke-linejoin="round" />
        <circle cx="${{selX.toFixed(1)}}" cy="${{selY.toFixed(1)}}" r="5.5" fill="#E8A8B3" stroke="#191716" stroke-width="2" />
        ${{xLabels}}
      `;

      const mb = document.getElementById("month-buttons");
      mb.innerHTML = fwd.map((d, idx) =>
        `<button type="button" data-idx="${{idx}}" aria-pressed="${{idx === activeMonthIdx}}">${{fmtYM(d.month)}} (h=${{d.horizon}})</button>`
      ).join("");
      mb.querySelectorAll("button").forEach((b) => b.onclick = () => {{ activeMonthIdx = +b.dataset.idx; renderChart(); }});

      document.getElementById("ro-month").textContent = `${{fmtYM(selF.month)}} (horizon ${{selF.horizon}})`;
      document.getElementById("ro-point").textContent = fmtB(selF[scenKey]);
      document.getElementById("ro-band").textContent = selF.interval_published
        ? `${{fmtB(selF.residual_interval_low)}} to ${{fmtB(selF.residual_interval_high)}} (80% base band)`
        : `Prior year (${{fmtYM(selF.prior_year_month)}}): ${{fmtB(selF.prior_year_sales)}} · interval unpublished beyond h=3`;
      document.getElementById("series-note").textContent =
        `Selected model: ${{s.eval.selected_model_label}} · 1-step wMAPE ${{(s.eval.models_h1[s.eval.selected_model].wmape * 100).toFixed(2)}}% across 24 origins (${{s.eval.backtest_window}}).`;
    }}

    function renderModels() {{
      const s = DATA.series[activeSid];
      const win = s.eval.selected_model;
      document.getElementById("model-tbody").innerHTML = DATA.model_order.map((m) => {{
        const row = s.eval.models_h1[m];
        return `<tr class="${{m === win ? "is-winner" : ""}}">
          <td>${{DATA.model_labels[m]}}</td>
          <td>${{fmtB(row.mae)}}</td>
          <td>${{fmtB(row.rmse)}}</td>
          <td>${{(row.wmape * 100).toFixed(2)}}%</td>
          <td>${{fmtM(row.bias)}}</td>
        </tr>`;
      }}).join("");
    }}

    function renderSeason() {{
      const s = DATA.series[activeSid];
      document.getElementById("season-chip").textContent = `${{s.name}} · 5-yr avg`;
      const maxIdx = Math.max(...s.seasonal.map((r) => r.seasonal_index));
      document.getElementById("season-bars").innerHTML = s.seasonal.map((r) => {{
        const pct = (r.seasonal_index / maxIdx) * 100;
        const hi = r.seasonal_index >= 1.1;
        return `<div class="bar-row">
          <span>${{MONTH_NAMES[r.cal_month - 1]}}</span>
          <div class="bar-track"><div class="bar-fill ${{hi ? "bar-fill--accent" : ""}}" style="width:${{pct.toFixed(1)}}%"></div></div>
          <span class="bar-val">${{r.seasonal_index.toFixed(2)}}×</span>
        </div>`;
      }}).join("");
    }}

    function renderStatic() {{
      const maxShare = Math.max(...DATA.ecommerce_share.map((r) => r.share));
      document.getElementById("share-bars").innerHTML = DATA.ecommerce_share.map((r) => {{
        const pct = (r.share / maxShare) * 100;
        const accent = r.year >= 2020;
        return `<div class="bar-row">
          <span>${{r.label}}</span>
          <div class="bar-track"><div class="bar-fill ${{accent ? "bar-fill--accent" : ""}}" style="width:${{pct.toFixed(1)}}%"></div></div>
          <span class="bar-val">${{(r.share * 100).toFixed(1)}}%</span>
        </div>`;
      }}).join("");

      const maxCat = Math.max(...DATA.categories.map((c) => c.t12_usd_m));
      document.getElementById("cat-bars").innerHTML = DATA.categories.map((c) => {{
        const pct = (c.t12_usd_m / maxCat) * 100;
        const accent = c.naics === "4541";
        return `<div class="bar-row">
          <span>${{c.name}}</span>
          <div class="bar-track"><div class="bar-fill ${{accent ? "bar-fill--accent" : ""}}" style="width:${{pct.toFixed(1)}}%"></div></div>
          <span class="bar-val">${{fmtB(c.t12_usd_m)}} (${{fmtPct(c.yoy, true)}})</span>
        </div>`;
      }}).join("");
    }}

    function renderAllDynamic() {{
      renderControls();
      renderChart();
      renderModels();
      renderSeason();
    }}

    renderKPIs();
    renderStatic();
    renderAllDynamic();
  </script>
</body>
</html>
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DASH_PATH.parent.mkdir(parents=True, exist_ok=True)

    records = load_raw_series()
    conn = build_sqlite(records)

    # Pull SQL views
    ecom_share_rows = conn.execute(
        "SELECT year, retail_ex_food_usd_m, ecommerce_usd_m, ecommerce_share_of_retail FROM v_annual_ecommerce_share"
    ).fetchall()
    seasonal_rows = conn.execute(
        "SELECT series_id, cal_month, n_years, mean_sales_usd_m, seasonal_index FROM v_seasonal_index"
    ).fetchall()
    seasonal_by_sid: dict[str, list[dict]] = {}
    for sid, cm, ny, mean_s, sidx in seasonal_rows:
        seasonal_by_sid.setdefault(sid, []).append(
            {
                "cal_month": cm,
                "n_years": ny,
                "mean_sales_usd_m": round(mean_s, 1),
                "seasonal_index": round(sidx, 4),
            }
        )

    by_sid: dict[str, list[tuple[str, float]]] = {}
    for r in records:
        by_sid.setdefault(r["series_id"], []).append((r["month"], r["sales_usd_m"]))

    focus_series = {}
    focus_order = []
    categories = []
    for sid, naics, name, is_focus, is_cat in SERIES_META:
        pairs = sorted(by_sid[sid])
        months = [m for m, _ in pairs]
        vals = [v for _, v in pairs]
        t12 = sum(vals[-12:])
        p12 = sum(vals[-24:-12])
        yoy = (t12 - p12) / p12
        if is_cat:
            categories.append(
                {
                    "series_id": sid,
                    "naics": naics,
                    "name": name,
                    "t12_usd_m": round(t12, 1),
                    "p12_usd_m": round(p12, 1),
                    "yoy": round(yoy, 6),
                }
            )
        if is_focus:
            focus_order.append(sid)
            ev = evaluate_series(months, vals, origins=24)
            focus_series[sid] = {
                "series_id": sid,
                "naics": naics,
                "name": name,
                "t12_usd_m": round(t12, 1),
                "p12_usd_m": round(p12, 1),
                "yoy": round(yoy, 6),
                "history": [{"month": m, "sales_usd_m": round(v, 1)} for m, v in pairs],
                "seasonal": seasonal_by_sid[sid],
                "eval": ev,
            }

    categories.sort(key=lambda c: -c["t12_usd_m"])

    # E-commerce share series + trailing 12M
    retail_t12 = sum(v for _, v in sorted(by_sid["MRTSSM44000USN"])[-12:])
    ecom_t12 = sum(v for _, v in sorted(by_sid["MRTSSM4541USN"])[-12:])
    ecom_share_list = [
        {
            "year": yr,
            "label": str(yr),
            "retail_ex_food_usd_m": round(ret, 1),
            "ecommerce_usd_m": round(eco, 1),
            "share": round(sh, 6),
        }
        for yr, ret, eco, sh in ecom_share_rows
        if yr in (2015, 2017, 2019, 2020, 2021, 2022, 2023, 2024, 2025)
    ]
    ecom_share_list.append(
        {
            "year": 2026,
            "label": "T12M (to Sep 26)",
            "retail_ex_food_usd_m": round(retail_t12, 1),
            "ecommerce_usd_m": round(ecom_t12, 1),
            "share": round(ecom_t12 / retail_t12, 6),
        }
    )

    tot_focus = focus_series["MRTSSM44X72USN"]
    eco_focus = focus_series["MRTSSM4541USN"]
    kpis = {
        "currency": "USD",
        "units": "millions of nominal USD",
        "source": "U.S. Census Bureau Monthly Retail Trade Survey (MRTS) via FRED",
        "month_start": START_MONTH,
        "month_end": tot_focus["history"][-1]["month"],
        "n_months": len(tot_focus["history"]),
        "total_retail_food_t12_m": tot_focus["t12_usd_m"],
        "total_retail_food_yoy": tot_focus["yoy"],
        "ecommerce_t12_m": eco_focus["t12_usd_m"],
        "ecommerce_yoy": eco_focus["yoy"],
        "ecommerce_share_2015": round(ecom_share_rows[0][3], 6),
        "ecommerce_share_2019": round(next(r[3] for r in ecom_share_rows if r[0] == 2019), 6),
        "ecommerce_share_2020": round(next(r[3] for r in ecom_share_rows if r[0] == 2020), 6),
        "ecommerce_share_2025": round(next(r[3] for r in ecom_share_rows if r[0] == 2025), 6),
        "ecommerce_share_t12": round(ecom_t12 / retail_t12, 6),
        "selected_model": tot_focus["eval"]["selected_model"],
        "total_h1_wmape": tot_focus["eval"]["models_h1"][tot_focus["eval"]["selected_model"]]["wmape"],
        "total_h1_mae_m": tot_focus["eval"]["models_h1"][tot_focus["eval"]["selected_model"]]["mae"],
        "ecommerce_h1_wmape": eco_focus["eval"]["models_h1"][eco_focus["eval"]["selected_model"]]["wmape"],
        "ecommerce_h1_mae_m": eco_focus["eval"]["models_h1"][eco_focus["eval"]["selected_model"]]["mae"],
    }

    payload = {
        "kpis": kpis,
        "focus_order": focus_order,
        "model_order": MODEL_ORDER,
        "model_labels": MODEL_LABELS,
        "series": focus_series,
        "categories": categories,
        "ecommerce_share": ecom_share_list,
    }

    (OUT_DIR / "kpis.json").write_text(json.dumps(kpis, indent=2), encoding="utf-8")
    (OUT_DIR / "forecast.json").write_text(
        json.dumps({sid: focus_series[sid]["eval"] for sid in focus_order}, indent=2),
        encoding="utf-8",
    )
    (OUT_DIR / "dashboard_data.js").write_text(
        "window.US_RETAIL_INTEL = " + json.dumps(payload, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    with (OUT_DIR / "category_mix.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["series_id", "naics", "name", "t12_usd_m", "p12_usd_m", "yoy"])
        w.writeheader()
        w.writerows(categories)

    with (OUT_DIR / "ecommerce_share.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["year", "label", "retail_ex_food_usd_m", "ecommerce_usd_m", "share"])
        w.writeheader()
        w.writerows(ecom_share_list)

    DASH_PATH.write_text(render_dashboard(payload), encoding="utf-8")
    conn.close()
    print(f"Built U.S. Retail Forecasting: {len(records)} rows, dashboard -> {DASH_PATH}")
    print(
        f"Total Retail T12M=${kpis['total_retail_food_t12_m']/1e6:.2f}T ({kpis['total_retail_food_yoy']:+.2%}) | "
        f"E-Comm T12M=${kpis['ecommerce_t12_m']/1e6:.2f}T ({kpis['ecommerce_yoy']:+.2%}) | "
        f"Total h1 wMAPE={kpis['total_h1_wmape']:.2%}, E-Comm h1 wMAPE={kpis['ecommerce_h1_wmape']:.2%}"
    )


if __name__ == "__main__":
    main()
