import unittest

from datetime import date

from content_engine.weekly_summary import sort_bucket, fmt_pct, is_stock_fresh


class WeeklySummaryTests(unittest.TestCase):
    def test_buy_and_hold_sort_by_current_rank(self):
        rows = [
            {"symbol": "B", "current_rank": 2, "composite_score": 0.8},
            {"symbol": "A", "current_rank": 1, "composite_score": 0.7},
        ]
        self.assertEqual([r["symbol"] for r in sort_bucket(rows, "BUY")], ["A", "B"])

    def test_sell_sort_by_previous_rank(self):
        rows = [
            {"symbol": "B", "previous_rank": 2},
            {"symbol": "A", "previous_rank": 1},
        ]
        self.assertEqual([r["symbol"] for r in sort_bucket(rows, "SELL")], ["A", "B"])

    def test_stock_freshness_requires_latest_market_date(self):
        latest = date(2026, 12, 23)
        self.assertTrue(is_stock_fresh({"market_data_as_of": latest}, latest))
        self.assertFalse(is_stock_fresh({"market_data_as_of": date(2026, 12, 22)}, latest))
        self.assertFalse(is_stock_fresh({"market_data_as_of": None}, latest))

    def test_percentage_formatter(self):
        self.assertEqual(fmt_pct(0.125), "+12.5%")
        self.assertEqual(fmt_pct(None), "not available")


if __name__ == "__main__":
    unittest.main()
