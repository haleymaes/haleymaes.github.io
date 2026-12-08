import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "retail_mrts.db"
OUT_DIR = ROOT / "outputs"
DASH_PATH = ROOT / "dashboard" / "index.html"


class TestUSRetailForecasting(unittest.TestCase):
    def test_outputs_exist(self):
        for rel in ("kpis.json", "forecast.json", "category_mix.csv", "ecommerce_share.csv", "dashboard_data.js"):
            self.assertTrue((OUT_DIR / rel).exists(), f"Missing {rel}")
        self.assertTrue(DB_PATH.exists())
        self.assertTrue(DASH_PATH.exists())

    def test_sqlite_completeness_and_views(self):
        conn = sqlite3.connect(DB_PATH)
        n_series = conn.execute("SELECT COUNT(DISTINCT series_id) FROM monthly_retail_sales").fetchone()[0]
        self.assertEqual(n_series, 12)
        counts = conn.execute("SELECT series_id, COUNT(*) FROM monthly_retail_sales GROUP BY series_id").fetchall()
        for sid, cnt in counts:
            self.assertGreaterEqual(cnt, 140, f"{sid} has only {cnt} months")
        shares = conn.execute("SELECT year, ecommerce_share_of_retail FROM v_annual_ecommerce_share").fetchall()
        share_map = dict(shares)
        self.assertGreater(share_map[2025], share_map[2019])
        self.assertGreater(share_map[2020], share_map[2019] + 0.025)
        conn.close()

    def test_walk_forward_selection_and_intervals(self):
        kpis = json.loads((OUT_DIR / "kpis.json").read_text())
        self.assertEqual(kpis["currency"], "USD")
        self.assertEqual(kpis["selected_model"], "seasonal_yoy_drift")
        self.assertLess(kpis["total_h1_wmape"], 0.025)
        self.assertLess(kpis["ecommerce_h1_wmape"], 0.03)

        fc = json.loads((OUT_DIR / "forecast.json").read_text())
        for sid, ev in fc.items():
            self.assertEqual(ev["origins"], 24)
            # Only h=1..3 get residual intervals; h=4..6 must stay unpublished
            for step in ev["forward"]:
                if step["horizon"] <= 3:
                    self.assertTrue(step["interval_published"], sid)
                    self.assertLess(step["residual_interval_low"], step["base"])
                    self.assertGreater(step["residual_interval_high"], step["base"])
                else:
                    self.assertFalse(step["interval_published"], sid)
                    self.assertIsNone(step["residual_interval_low"])


if __name__ == "__main__":
    unittest.main()
