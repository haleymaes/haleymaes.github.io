"""Build the Municipal Budget vs. Actuals & Variance Analysis and dashboard.

Data source: City of Los Angeles Controller Open Data, 'City Budget and Expenditures'
(dataset uyzw-yi8n), nominal USD, FY2022-FY2026 complete fiscal years + FY2027 quarantined.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "budget_actuals.db"
SQL_PATH = ROOT / "sql" / "variance_analysis.sql"
OUT_DIR = ROOT / "outputs"
DASH_PATH = ROOT / "dashboard" / "index.html"

COMPLETE_YEARS = [2022, 2023, 2024, 2025, 2026]
PARTIAL_YEAR = 2027


def fnum(row: dict, key: str) -> float:
    v = row.get(key)
    return float(v) if v not in (None, "") else 0.0


def load_raw_ledger() -> list[dict]:
    records: list[dict] = []
    for fy in COMPLETE_YEARS + [PARTIAL_YEAR]:
        path = RAW_DIR / f"la_budget_fy{fy}.json"
        if not path.exists():
            raise FileNotFoundError(f"Missing raw budget JSON: {path}")
        rows = json.loads(path.read_text(encoding="utf-8"))
        is_complete = 1 if fy in COMPLETE_YEARS else 0
        for r in rows:
            records.append(
                {
                    "fiscal_year": fy,
                    "is_complete_year": is_complete,
                    "department_code": str(r.get("department") or ""),
                    "department_name": str(r.get("department_name") or "UNKNOWN").strip(),
                    "fund_code": str(r.get("fund") or ""),
                    "fund_name": str(r.get("fund_name") or "UNKNOWN").strip(),
                    "account_group": str(r.get("account_group_name") or "UNASSIGNED").strip(),
                    "account_code": str(r.get("account") or ""),
                    "account_name": str(r.get("account_name") or "UNKNOWN").strip(),
                    "adopted_budget": fnum(r, "adopted_budget_amount"),
                    "budget_change": fnum(r, "budget_change_amount"),
                    "transfer_in": fnum(r, "budget_transfer_in_amount"),
                    "transfer_out": fnum(r, "budget_transfer_out_amount"),
                    "total_budget": fnum(r, "total_budget"),
                    "actual_expense": fnum(r, "actual_expense"),
                    "encumbrance": fnum(r, "encumbrance_amount"),
                    "pre_encumbrance": fnum(r, "pre_encumbrance_amount"),
                    "total_expenditures": fnum(r, "total_expenditures"),
                    "budget_uncommitted": fnum(r, "budget_uncommitted_amount"),
                }
            )
    return records


def build_sqlite(records: list[dict]) -> sqlite3.Connection:
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE budget_ledger (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          fiscal_year INTEGER NOT NULL,
          is_complete_year INTEGER NOT NULL,
          department_code TEXT,
          department_name TEXT NOT NULL,
          fund_code TEXT,
          fund_name TEXT NOT NULL,
          account_group TEXT,
          account_code TEXT,
          account_name TEXT,
          adopted_budget REAL NOT NULL,
          budget_change REAL NOT NULL,
          transfer_in REAL NOT NULL,
          transfer_out REAL NOT NULL,
          total_budget REAL NOT NULL,
          actual_expense REAL NOT NULL,
          encumbrance REAL NOT NULL,
          pre_encumbrance REAL NOT NULL,
          total_expenditures REAL NOT NULL,
          budget_uncommitted REAL NOT NULL
        )
        """
    )
    conn.executemany(
        """
        INSERT INTO budget_ledger (
          fiscal_year, is_complete_year, department_code, department_name, fund_code, fund_name,
          account_group, account_code, account_name, adopted_budget, budget_change, transfer_in,
          transfer_out, total_budget, actual_expense, encumbrance, pre_encumbrance,
          total_expenditures, budget_uncommitted
        ) VALUES (
          :fiscal_year, :is_complete_year, :department_code, :department_name, :fund_code, :fund_name,
          :account_group, :account_code, :account_name, :adopted_budget, :budget_change, :transfer_in,
          :transfer_out, :total_budget, :actual_expense, :encumbrance, :pre_encumbrance,
          :total_expenditures, :budget_uncommitted
        )
        """,
        records,
    )
    conn.execute("CREATE INDEX idx_ledger_fy_fund ON budget_ledger (fiscal_year, fund_code)")
    conn.executescript(SQL_PATH.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def run_reconciliation(records: list[dict]) -> dict:
    max_budget_err = 0.0
    max_exp_err = 0.0
    holdback_rows_fy26 = 0
    for r in records:
        b_err = abs(r["total_budget"] - (r["adopted_budget"] + r["budget_change"] + r["transfer_in"] - r["transfer_out"]))
        e_err = abs(r["total_expenditures"] - (r["actual_expense"] + r["encumbrance"] + r["pre_encumbrance"]))
        if b_err > max_budget_err:
            max_budget_err = b_err
        if e_err > max_exp_err:
            max_exp_err = e_err
        if r["fiscal_year"] == 2026:
            u_err = abs(r["budget_uncommitted"] - (r["total_budget"] - r["actual_expense"] - r["encumbrance"]))
            if u_err > 0.02:
                holdback_rows_fy26 += 1
    assert max_budget_err < 0.02, f"Budget bridge failed: {max_budget_err}"
    assert max_exp_err < 0.02, f"Expenditure identity failed: {max_exp_err}"
    return {
        "total_rows_loaded": len(records),
        "complete_year_rows": sum(1 for r in records if r["is_complete_year"] == 1),
        "partial_fy2027_rows_quarantined": sum(1 for r in records if r["fiscal_year"] == PARTIAL_YEAR),
        "max_budget_bridge_error_usd": round(max_budget_err, 6),
        "max_expenditure_identity_error_usd": round(max_exp_err, 6),
        "fy2026_uncommitted_holdback_rows": holdback_rows_fy26,
    }


def render_dashboard(payload: dict) -> str:
    data_json = json.dumps(payload, separators=(",", ":"))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Municipal Budget vs. Actuals &amp; Variance Analysis | Haley Maes</title>
  <meta name="description" content="Five-year SQL and Python variance audit of City of Los Angeles General Fund and appropriated budgets (FY2022–FY2026, USD)." />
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
      --over: #B5495B;
      --under: #2D6A56;
      --champagne: #D4B595;
      --serif: "Libre Caslon Display", "Libre Caslon Text", Georgia, serif;
      --sans: "DM Sans", -apple-system, BlinkMacSystemFont, sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; background: var(--paper); color: var(--ink); font-family: var(--sans); line-height: 1.55; }}
    .wrap {{ width: min(1120px, calc(100% - 40px)); margin: 0 auto; }}
    .nav {{ border-bottom: 1px solid var(--line); padding: 18px 0; background: rgba(247, 243, 239, 0.92); position: sticky; top: 0; z-index: 20; backdrop-filter: blur(10px); }}
    .nav__inner {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; }}
    .nav__brand {{ font-family: var(--serif); font-size: 1.35rem; letter-spacing: 0.04em; text-transform: uppercase; text-decoration: none; color: inherit; }}
    .nav__tag {{ font-size: 0.78rem; letter-spacing: 0.14em; text-transform: uppercase; color: var(--muted); }}
    .hero {{ padding: 48px 0 28px; }}
    .hero__grid {{ display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 36px; align-items: end; }}
    .eyebrow {{ margin: 0 0 10px; font-size: 0.74rem; font-weight: 600; letter-spacing: 0.16em; text-transform: uppercase; color: var(--over); }}
    h1 {{ margin: 0; font-family: var(--serif); font-weight: 400; font-size: clamp(2.5rem, 5vw, 4rem); line-height: 0.98; letter-spacing: -0.02em; }}
    .lede {{ margin: 0 0 14px; font-size: 1.02rem; color: var(--muted); }}
    .tools {{ display: flex; flex-wrap: wrap; gap: 8px; list-style: none; padding: 0; margin: 0; }}
    .tools li {{ font-size: 0.76rem; padding: 5px 11px; border: 1px solid var(--line); border-radius: 999px; background: var(--card); }}
    .callout {{ margin-top: 22px; padding: 14px 18px; border-radius: 12px; background: rgba(212, 181, 149, 0.2); border: 1px solid rgba(181, 73, 91, 0.25); font-size: 0.9rem; }}
    .stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 22px; }}
    .stat {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px; }}
    .stat dt {{ font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); }}
    .stat dd {{ margin: 6px 0 0; font-family: var(--serif); font-size: clamp(1.65rem, 2.6vw, 2.25rem); line-height: 1.05; }}
    .stat small {{ display: block; margin-top: 4px; font-size: 0.78rem; color: var(--muted); }}
    section {{ margin: 28px 0; }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 26px 28px; }}
    .card--dark {{ background: var(--dark); color: #F7F3EF; border-color: rgba(255,255,255,0.08); }}
    .card__top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }}
    .card__title {{ margin: 0; font-family: var(--serif); font-weight: 400; font-size: 1.65rem; }}
    .chip {{ font-size: 0.72rem; letter-spacing: 0.12em; text-transform: uppercase; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--line); color: var(--muted); }}
    .card--dark .chip {{ border-color: var(--dark-line); color: var(--champagne); }}
    .note {{ margin: 0 0 18px; font-size: 0.92rem; color: var(--muted); max-width: 80ch; }}
    .card--dark .note {{ color: rgba(247, 243, 239, 0.74); }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
    .controls button {{
      font: 500 0.82rem/1 var(--sans); padding: 9px 14px; border-radius: 999px;
      border: 1px solid var(--dark-line); background: transparent; color: rgba(247, 243, 239, 0.82); cursor: pointer;
    }}
    .controls button[aria-pressed="true"] {{ background: var(--blush); color: var(--dark); border-color: var(--blush); font-weight: 600; }}
    .controls--sub button[aria-pressed="true"] {{ background: #F7F3EF; color: var(--dark); border-color: #F7F3EF; }}
    .bridge {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 16px 0 22px; }}
    .bridge__step {{ background: var(--dark-soft); border: 1px solid var(--dark-line); border-radius: 12px; padding: 14px 16px; }}
    .bridge__step span {{ display: block; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.1em; color: rgba(247, 243, 239, 0.65); }}
    .bridge__step strong {{ display: block; margin-top: 6px; font-family: var(--serif); font-size: 1.6rem; font-weight: 400; }}
    .bridge__step small {{ display: block; margin-top: 4px; font-size: 0.78rem; color: rgba(247, 243, 239, 0.65); }}
    .div-bars {{ display: grid; gap: 10px; }}
    .div-row {{ display: grid; grid-template-columns: 230px 1fr 125px; gap: 12px; align-items: center; font-size: 0.84rem; }}
    .div-track {{ position: relative; height: 12px; background: rgba(255, 250, 244, 0.08); border-radius: 999px; overflow: hidden; }}
    .div-mid {{ position: absolute; left: 50%; top: 0; bottom: 0; width: 1px; background: rgba(255, 250, 244, 0.35); }}
    .div-fill {{ position: absolute; top: 0; bottom: 0; border-radius: 999px; }}
    .div-fill--over {{ background: #E88293; }}
    .div-fill--under {{ background: #7EC8A7; }}
    .div-val {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 500; }}
    .split {{ display: grid; grid-template-columns: 1fr 1fr; gap: 22px; }}
    table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: 0.88rem; }}
    th, td {{ padding: 9px 8px; text-align: right; border-bottom: 1px solid var(--line); }}
    th:first-child, td:first-child {{ text-align: left; }}
    th {{ font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); }}
    .pos {{ color: var(--over); font-weight: 600; }}
    .neg {{ color: var(--under); font-weight: 600; }}
    .search-row {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }}
    input[type="search"] {{
      padding: 8px 13px; border: 1px solid var(--line); border-radius: 999px; background: var(--paper);
      font: inherit; font-size: 0.88rem; width: min(320px, 100%);
    }}
    .table-wrap {{ overflow-x: auto; }}
    .fine {{ margin: 14px 0 0; font-size: 0.82rem; color: var(--muted); }}
    .card--dark .fine {{ color: rgba(247, 243, 239, 0.68); }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.74rem; font-weight: 600; background: rgba(181, 73, 91, 0.14); color: var(--over); }}
    footer {{ padding: 32px 0 54px; font-size: 0.84rem; color: var(--muted); border-top: 1px solid var(--line); margin-top: 40px; }}
    @media (max-width: 880px) {{
      .hero__grid, .split, .bridge {{ grid-template-columns: 1fr; }}
      .stats {{ grid-template-columns: repeat(2, 1fr); }}
      .div-row {{ grid-template-columns: 140px 1fr 96px; font-size: 0.78rem; }}
    }}
  </style>
</head>
<body>
  <header class="nav">
    <div class="wrap nav__inner">
      <a class="nav__brand" href="#top">Haley Maes</a>
      <span class="nav__tag">Case Study · Budget vs. Actuals &amp; Variance Analysis (USD)</span>
    </div>
  </header>

  <main class="wrap" id="top">
    <header class="hero">
      <div class="hero__grid">
        <div>
          <p class="eyebrow">FP&amp;A &amp; Municipal Reconciliation · FY2022–FY2026</p>
          <h1>Budget vs. Actuals &amp; Variance Analysis</h1>
        </div>
        <div>
          <p class="lede">Five complete fiscal years (19,128 account lines) from the City of Los Angeles Controller’s official budget-to-actuals ledger. Reconciled in SQL and Python to separate appropriated operating budgets from non-budgeted utility funds.</p>
          <ul class="tools"><li>SQL (CTEs &amp; Window Functions)</li><li>Python</li><li>Budget Variance</li><li>Reconciliation</li></ul>
        </div>
      </div>

      <div class="callout">
        <strong>Reconciliation catch before any variance is scored:</strong> The raw municipal ledger mixes <strong>$24.6B</strong> of proprietary utility &amp; enterprise spending (LADWP Power/Water, Airports, Harbor — recorded with <code>$0</code> adopted budget) into the same file as appropriated funds. Summing the raw file creates a fake $18B overrun. Isolating the <strong>General Fund (Fund 100)</strong> reveals the real story: flat headline spending hides <strong>+$630M</strong> in mid-year reallocations and nine departments over adopted budget in all 5 consecutive years.
      </div>

      <dl class="stats" id="kpi-strip"></dl>
    </header>

    <section class="card card--dark">
      <div class="card__top">
        <h2 class="card__title" id="console-title">Adopted-to-Actual Variance Console</h2>
        <span class="chip">FY2022–FY2026 · Complete Years Only</span>
      </div>
      <p class="note">Select a completed fiscal year and fund scope. FY2027 (2,730 rows) is in-progress mid-year and intentionally quarantined from full-year variance scoring.</p>

      <div class="controls" id="fy-controls" role="group" aria-label="Fiscal year"></div>
      <div class="controls controls--sub" id="scope-controls" role="group" aria-label="Fund scope"></div>

      <div class="bridge" id="bridge-cards"></div>

      <h3 style="margin:0 0 12px;font-family:var(--serif);font-weight:400;font-size:1.25rem;">Largest Variances vs. Adopted Budget (Overruns vs. Underspends)</h3>
      <div class="div-bars" id="variance-bars"></div>
      <p class="fine" id="console-note"></p>
    </section>

    <div class="split">
      <section class="card">
        <div class="card__top">
          <h2 class="card__title">5-Year Repeat Overrun Watchlist</h2>
          <span class="chip">General Fund · ≥ $10M Adopted</span>
        </div>
        <p class="note">Major General Fund departments that exceeded their Adopted Budget in 4 or 5 consecutive fiscal years (FY2022–FY2026), ranked via SQL <code>RANK() OVER</code> window functions.</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Department</th><th>Yrs Over</th><th>5-Yr Cum. Variance</th><th>FY26 vs Adopted</th></tr></thead>
            <tbody id="repeat-tbody"></tbody>
          </table>
        </div>
      </section>

      <section class="card">
        <div class="card__top">
          <h2 class="card__title">Fund-Class Reconciliation (FY2026)</h2>
          <span class="chip">$0.00 Bridge Error</span>
        </div>
        <p class="note">Accounting identities verified across all 21,858 rows (FY2022–FY2027): <code>Total Budget = Adopted + Changes + Transfers In − Transfers Out</code> and <code>Total Expenditures = Actual + Encumbrance + Pre-Encumbrance</code> both tie to <strong>$0.00</strong>.</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Fund Class (FY2026)</th><th>Lines</th><th>Adopted</th><th>Revised</th><th>Actual</th></tr></thead>
            <tbody id="recon-tbody"></tbody>
          </table>
        </div>
        <p class="fine" id="recon-note"></p>
      </section>
    </div>

    <section class="card">
      <div class="search-row">
        <div>
          <h2 class="card__title" id="dept-table-title">Department Variance Detail</h2>
          <p class="note" style="margin:4px 0 0;">All departments in the active fiscal year and fund scope (sorted by dollar variance vs. Adopted Budget).</p>
        </div>
        <input type="search" id="dept-search" placeholder="Filter departments (e.g., Fire, Police, Library)…" aria-label="Filter departments" />
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Department</th><th>Adopted</th><th>Mid-Yr Adj.</th><th>Revised</th><th>Actual</th><th>Var vs Adopted</th><th>%</th></tr></thead>
          <tbody id="dept-tbody"></tbody>
        </table>
      </div>
    </section>
  </main>

  <footer class="wrap">
    City of Los Angeles Controller Open Data (<code>uyzw-yi8n</code>, updated Nov 2026) · Reconciled in ANSI SQL (SQLite / PostgreSQL-compatible) &amp; Python · Nominal USD.
  </footer>

  <script>
    const DATA = {data_json};
    let activeFY = 2026;
    let activeScope = "general_fund";
    let queryText = "";

    const fmtB = (v) => {{
      const s = v < 0 ? "-" : "";
      const a = Math.abs(v);
      if (a >= 1e9) return s + "$" + (a / 1e9).toFixed(2) + "B";
      if (a >= 1e6) return s + "$" + (a / 1e6).toFixed(1) + "M";
      if (a >= 1e3) return s + "$" + (a / 1e3).toFixed(0) + "K";
      return s + "$" + a.toFixed(0);
    }};
    const fmtSigned = (v) => (v > 0 ? "+" : "") + fmtB(v);
    const fmtPct = (v) => v === null || v === undefined ? "—" : (v >= 0 ? "+" : "") + (v * 100).toFixed(1) + "%";

    function renderKPIs() {{
      const k = DATA.kpis;
      document.getElementById("kpi-strip").innerHTML = `
        <div class="stat"><dt>FY2026 General Fund Actual</dt><dd>${{fmtB(k.fy26_gf_actual)}}</dd><small>Adopted: ${{fmtB(k.fy26_gf_adopted)}} (${{fmtSigned(k.fy26_gf_var_vs_adopted)}})</small></div>
        <div class="stat"><dt>FY2026 Mid-Year Revisions</dt><dd>${{fmtSigned(k.fy26_gf_midyear_adj)}}</dd><small>Revised budget reached ${{fmtB(k.fy26_gf_revised)}}</small></div>
        <div class="stat"><dt>5-of-5 Year Overrun Depts</dt><dd>${{k.depts_5_of_5_over}}</dd><small>Major GF depts ≥$10M over adopted every year</small></div>
        <div class="stat"><dt>Unbudgeted Funds Isolated</dt><dd>${{fmtB(k.fy26_proprietary_actual)}}</dd><small>LADWP / Airports / Harbor kept out of variance</small></div>
      `;
    }}

    function renderControls() {{
      const fyBox = document.getElementById("fy-controls");
      fyBox.innerHTML = DATA.complete_years.map((y) =>
        `<button type="button" data-fy="${{y}}" aria-pressed="${{y === activeFY}}">FY${{y}}</button>`
      ).join("");
      fyBox.querySelectorAll("button").forEach((b) => b.onclick = () => {{ activeFY = +b.dataset.fy; renderDynamic(); }});

      const scBox = document.getElementById("scope-controls");
      const scopes = [
        ["general_fund", "General Fund (Fund 100 · Operating)"],
        ["special_appropriated", "Appropriated Special & Capital Funds"],
      ];
      scBox.innerHTML = scopes.map(([id, label]) =>
        `<button type="button" data-sc="${{id}}" aria-pressed="${{id === activeScope}}">${{label}}</button>`
      ).join("");
      scBox.querySelectorAll("button").forEach((b) => b.onclick = () => {{ activeScope = b.dataset.sc; renderDynamic(); }});
    }}

    function renderDynamic() {{
      renderControls();
      const rows = DATA.departments[`${{activeFY}}_${{activeScope}}`] || [];
      const adopted = rows.reduce((s, r) => s + r.adopted_budget, 0);
      const revised = rows.reduce((s, r) => s + r.total_budget, 0);
      const actual = rows.reduce((s, r) => s + r.actual_expense, 0);
      const enc = rows.reduce((s, r) => s + r.encumbrance, 0);
      const adj = revised - adopted;
      const varAd = actual - adopted;
      const varRev = actual - revised;

      const scopeName = activeScope === "general_fund" ? "General Fund (Fund 100)" : "Appropriated Special Funds";
      document.getElementById("console-title").textContent = `FY${{activeFY}} · ${{scopeName}}`;
      document.getElementById("dept-table-title").textContent = `FY${{activeFY}} ${{scopeName}} — All Departments (${{rows.length}})`;

      document.getElementById("bridge-cards").innerHTML = `
        <div class="bridge__step"><span>1. Adopted Budget</span><strong>${{fmtB(adopted)}}</strong><small>Original council appropriation</small></div>
        <div class="bridge__step"><span>2. Mid-Year Adjustments</span><strong>${{fmtSigned(adj)}}</strong><small>Revisions &amp; net transfers</small></div>
        <div class="bridge__step"><span>3. Revised Budget</span><strong>${{fmtB(revised)}}</strong><small>Final spending authority</small></div>
        <div class="bridge__step"><span>4. Actual Spend</span><strong>${{fmtB(actual)}}</strong><small>${{fmtSigned(varAd)}} vs adopted · ${{fmtB(enc)}} encumbered</small></div>
      `;

      const over = rows.filter((r) => r.var_vs_adopted > 0 && r.adopted_budget > 0).slice(0, 6);
      const under = [...rows].filter((r) => r.var_vs_adopted < 0 && r.adopted_budget > 0).sort((a, b) => a.var_vs_adopted - b.var_vs_adopted).slice(0, 4);
      const featured = [...over, ...under];
      const maxAbs = Math.max(...featured.map((r) => Math.abs(r.var_vs_adopted)), 1);

      document.getElementById("variance-bars").innerHTML = featured.map((r) => {{
        const w = (Math.abs(r.var_vs_adopted) / maxAbs) * 48;
        const isOver = r.var_vs_adopted >= 0;
        const left = isOver ? 50 : 50 - w;
        return `<div class="div-row">
          <span title="${{r.department_name}}">${{r.department_name.replace("NON-DEPARTMENTAL - ", "NON-DEPT: ")}}</span>
          <div class="div-track"><div class="div-mid"></div><div class="div-fill ${{isOver ? "div-fill--over" : "div-fill--under"}}" style="left:${{left.toFixed(1)}}%;width:${{w.toFixed(1)}}%"></div></div>
          <span class="div-val">${{fmtSigned(r.var_vs_adopted)}} (${{fmtPct(r.var_vs_adopted_pct)}})</span>
        </div>`;
      }}).join("");

      document.getElementById("console-note").textContent =
        `FY${{activeFY}} ${{scopeName}} actuals came in ${{fmtSigned(varRev)}} vs Revised Budget (${{((actual / revised) * 100).toFixed(1)}}% utilization) and ${{fmtSigned(varAd)}} vs Adopted Budget.`;

      const q = queryText.trim().toLowerCase();
      const filtered = q ? rows.filter((r) => r.department_name.toLowerCase().includes(q)) : rows;
      document.getElementById("dept-tbody").innerHTML = filtered.map((r) => `
        <tr>
          <td>${{r.department_name}}</td>
          <td>${{fmtB(r.adopted_budget)}}</td>
          <td>${{fmtSigned(r.midyear_net_adj)}}</td>
          <td>${{fmtB(r.total_budget)}}</td>
          <td>${{fmtB(r.actual_expense)}}</td>
          <td class="${{r.var_vs_adopted > 0 ? "pos" : "neg"}}">${{fmtSigned(r.var_vs_adopted)}}</td>
          <td class="${{r.var_vs_adopted > 0 ? "pos" : "neg"}}">${{fmtPct(r.var_vs_adopted_pct)}}</td>
        </tr>
      `).join("");
    }}

    function renderStatic() {{
      document.getElementById("repeat-tbody").innerHTML = DATA.repeat_overruns.map((r) => `
        <tr>
          <td>${{r.department_name.replace("NON-DEPARTMENTAL - ", "NON-DEPT: ")}}</td>
          <td><span class="badge">${{r.years_over_adopted}} / 5</span></td>
          <td class="pos">${{fmtSigned(r.cum_var_vs_adopted)}}</td>
          <td class="${{r.fy2026_var > 0 ? "pos" : "neg"}}">${{fmtSigned(r.fy2026_var)}} (${{fmtPct(r.fy2026_var_pct)}})</td>
        </tr>
      `).join("");

      document.getElementById("recon-tbody").innerHTML = DATA.fy2026_reconciliation.map((r) => `
        <tr>
          <td>${{r.fund_class}}</td>
          <td>${{r.line_count.toLocaleString()}}</td>
          <td>${{fmtB(r.adopted_budget)}}</td>
          <td>${{fmtB(r.total_budget)}}</td>
          <td>${{fmtB(r.actual_expense)}}</td>
        </tr>
      `).join("");

      const rc = DATA.reconciliation;
      document.getElementById("recon-note").textContent =
        `${{rc.complete_year_rows.toLocaleString()}} complete-year rows (FY2022–FY2026) analyzed; ${{rc.partial_fy2027_rows_quarantined.toLocaleString()}} in-progress FY2027 rows quarantined. Budget bridge max error: $${{rc.max_budget_bridge_error_usd.toFixed(2)}}; expenditure identity max error: $${{rc.max_expenditure_identity_error_usd.toFixed(2)}}. ${{rc.fy2026_uncommitted_holdback_rows}} FY2026 rows carry controller uncommitted holdback adjustments.`;
    }}

    document.getElementById("dept-search").addEventListener("input", (e) => {{ queryText = e.target.value; renderDynamic(); }});
    renderKPIs();
    renderStatic();
    renderDynamic();
  </script>
</body>
</html>
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DASH_PATH.parent.mkdir(parents=True, exist_ok=True)

    records = load_raw_ledger()
    recon = run_reconciliation(records)
    conn = build_sqlite(records)
    conn.row_factory = sqlite3.Row

    # Pull department variances by (fy, scope)
    dept_map: dict[str, list[dict]] = {}
    all_gf_rows = []
    for row in conn.execute(
        """
        SELECT fiscal_year, scope_key, department_name, adopted_budget, midyear_net_adj,
               total_budget, actual_expense, encumbrance, var_vs_adopted, var_vs_adopted_pct,
               var_vs_revised, utilization_of_revised, overrun_rank
        FROM v_department_variance
        ORDER BY fiscal_year DESC, scope_key, var_vs_adopted DESC
        """
    ):
        d = dict(row)
        key = f"{d['fiscal_year']}_{d['scope_key']}"
        dept_map.setdefault(key, []).append(d)
        if d["scope_key"] == "general_fund":
            all_gf_rows.append(d)

    # Pull 5-year repeat overruns (4+ of 5 years over adopted)
    repeat_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT department_name, years_observed, years_over_adopted, cum_adopted, cum_revised,
                   cum_actual, cum_var_vs_adopted, avg_var_pct, fy2026_var, fy2026_var_pct, watch_rank
            FROM v_repeat_overruns
            WHERE years_over_adopted >= 4
            ORDER BY watch_rank
            """
        )
    ]

    fy26_recon = [
        dict(r)
        for r in conn.execute(
            """
            SELECT fund_class, line_count, adopted_budget, total_budget, actual_expense, encumbrance
            FROM v_fund_class_summary
            WHERE fiscal_year = 2026
            ORDER BY actual_expense DESC
            """
        )
    ]

    gf26 = next(r for r in fy26_recon if r["fund_class"].startswith("General Fund"))
    prop26 = next(r for r in fy26_recon if r["fund_class"].startswith("Proprietary"))

    kpis = {
        "currency": "USD",
        "source": "City of Los Angeles Controller Open Data (uyzw-yi8n)",
        "complete_years": COMPLETE_YEARS,
        "quarantined_partial_year": PARTIAL_YEAR,
        "fy26_gf_adopted": round(gf26["adopted_budget"], 2),
        "fy26_gf_revised": round(gf26["total_budget"], 2),
        "fy26_gf_midyear_adj": round(gf26["total_budget"] - gf26["adopted_budget"], 2),
        "fy26_gf_actual": round(gf26["actual_expense"], 2),
        "fy26_gf_var_vs_adopted": round(gf26["actual_expense"] - gf26["adopted_budget"], 2),
        "fy26_gf_var_vs_revised": round(gf26["actual_expense"] - gf26["total_budget"], 2),
        "fy26_proprietary_actual": round(prop26["actual_expense"], 2),
        "depts_5_of_5_over": sum(1 for r in repeat_rows if r["years_over_adopted"] == 5),
        "depts_4plus_of_5_over": len(repeat_rows),
        "top_5yr_overrun_dept": repeat_rows[0]["department_name"],
        "top_5yr_overrun_cum_usd": round(repeat_rows[0]["cum_var_vs_adopted"], 2),
    }

    payload = {
        "kpis": kpis,
        "complete_years": COMPLETE_YEARS,
        "reconciliation": recon,
        "fy2026_reconciliation": fy26_recon,
        "repeat_overruns": repeat_rows,
        "departments": dept_map,
    }

    (OUT_DIR / "kpis.json").write_text(json.dumps(kpis, indent=2), encoding="utf-8")
    (OUT_DIR / "reconciliation.json").write_text(json.dumps(recon, indent=2), encoding="utf-8")
    (OUT_DIR / "dashboard_data.js").write_text(
        "window.BUDGET_VARIANCE = " + json.dumps(payload, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    with (OUT_DIR / "repeat_overruns.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(repeat_rows[0].keys()))
        w.writeheader()
        w.writerows(repeat_rows)

    with (OUT_DIR / "general_fund_departments.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_gf_rows[0].keys()))
        w.writeheader()
        w.writerows(all_gf_rows)

    DASH_PATH.write_text(render_dashboard(payload), encoding="utf-8")
    conn.close()
    print(f"Built Budget Variance Analysis: {recon['total_rows_loaded']} rows, dashboard -> {DASH_PATH}")
    print(
        f"FY26 GF Adopted=${kpis['fy26_gf_adopted']/1e9:.2f}B | Revised=${kpis['fy26_gf_revised']/1e9:.2f}B | "
        f"Actual=${kpis['fy26_gf_actual']/1e9:.2f}B | 5/5 Repeat Overruns={kpis['depts_5_of_5_over']} depts"
    )


if __name__ == "__main__":
    main()
