import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "budget_actuals.db"
OUT_DIR = ROOT / "outputs"
DASH_PATH = ROOT / "dashboard" / "index.html"


class TestBudgetVarianceAnalysis(unittest.TestCase):
    def test_outputs_exist(self):
        for rel in ("kpis.json", "reconciliation.json", "repeat_overruns.csv", "general_fund_departments.csv", "dashboard_data.js"):
            self.assertTrue((OUT_DIR / rel).exists(), f"Missing {rel}")
        self.assertTrue(DB_PATH.exists())
        self.assertTrue(DASH_PATH.exists())

    def test_exact_accounting_reconciliation(self):
        recon = json.loads((OUT_DIR / "reconciliation.json").read_text())
        self.assertEqual(recon["max_budget_bridge_error_usd"], 0.0)
        self.assertEqual(recon["max_expenditure_identity_error_usd"], 0.0)
        self.assertGreater(recon["partial_fy2027_rows_quarantined"], 2000)

    def test_fy2027_quarantined_from_variance_views(self):
        conn = sqlite3.connect(DB_PATH)
        years = [r[0] for r in conn.execute("SELECT DISTINCT fiscal_year FROM v_department_variance").fetchall()]
        self.assertNotIn(2027, years)
        self.assertEqual(sorted(years), [2022, 2023, 2024, 2025, 2026])
        five_of_five = conn.execute(
            "SELECT COUNT(*) FROM v_repeat_overruns WHERE years_over_adopted = 5"
        ).fetchone()[0]
        self.assertEqual(five_of_five, 9)
        conn.close()


if __name__ == "__main__":
    unittest.main()
