import unittest
from datetime import date

from content_engine.signal_video import build_script, metric_summary


class SignalVideoScriptTests(unittest.TestCase):
    def setUp(self):
        self.base = {
            "symbol": "RELIANCE",
            "signal_date": date(2026, 12, 18),
            "execution_date": date(2026, 12, 19),
            "market_data_as_of": date(2026, 12, 22),
            "current_rank": 2,
            "previous_rank": 5,
            "current_composite_score": 0.8123,
            "return_20d": 0.042,
            "return_60d": 0.091,
            "price_vs_ma60": 0.025,
            "volatility_20d": 0.22,
            "drawdown_252d": -0.08,
            "rsi_14d": 58.0,
            "signal": "BUY",
        }

    def test_buy_script_explains_entry_and_rank_improvement(self):
        script = build_script(self.base)
        self.assertIn("BUY signal for RELIANCE", script)
        self.assertIn("entered the strategy's selected portfolio", script)
        self.assertIn("rank improved by 3 places", script)
        self.assertIn("signal was generated on 2026-12-18", script)
        self.assertIn("latest available technical indicators", script)

    def test_sell_script_is_described_as_model_portfolio_exit(self):
        row = {**self.base, "signal": "SELL", "current_rank": None}
        script = build_script(row)
        self.assertIn("SELL signal for RELIANCE", script)
        self.assertIn("model portfolio exit signal", script)

    def test_hold_script_does_not_promise_returns(self):
        row = {**self.base, "signal": "HOLD"}
        script = build_script(row)
        self.assertIn("HOLD signal for RELIANCE", script)
        self.assertIn("not a guarantee against losses", script)

    def test_missing_metrics_are_handled(self):
        row = {key: value for key, value in self.base.items()
               if key not in {"return_20d", "return_60d", "price_vs_ma60",
                              "volatility_20d", "drawdown_252d"}}
        row["signal"] = "HOLD"
        script = build_script(row)
        self.assertIn("Supporting price and feature data was unavailable", script)

    def test_metric_summary_keeps_nulls_as_none(self):
        metrics = metric_summary({"return_20d": None, "rsi_14d": 50})
        self.assertIsNone(metrics["return_20d"])
        self.assertEqual(metrics["rsi_14d"], 50.0)


if __name__ == "__main__":
    unittest.main()
