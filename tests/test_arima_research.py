import json
import math
import random
import tempfile
import unittest
from pathlib import Path

import arima_research as research
import compare_arima_forecasts as compare


class ArimaResearchTests(unittest.TestCase):
    def test_fit_recovers_a_synthetic_arma_11_process(self):
        rng = random.Random(81)
        phi, theta = 0.55, 0.30
        previous_y = 0.0
        previous_error = 0.0
        values = []
        for _ in range(2200):
            error = rng.gauss(0.0, 1.0)
            value = phi * previous_y + error + theta * previous_error
            values.append(value)
            previous_y, previous_error = value, error

        fit = research.fit_arma11(values[200:])

        self.assertTrue(fit.converged)
        self.assertAlmostEqual(fit.phi, phi, delta=0.14)
        self.assertAlmostEqual(fit.theta, theta, delta=0.18)

    def test_walk_forward_forecasts_only_after_warmup_and_next_bar(self):
        start = research.dt.datetime(2024, 1, 1)
        returns = [((start + research.dt.timedelta(hours=i)).isoformat(),
                    math.sin(i / 7.0) * 0.001) for i in range(40)]

        forecasts = research.walk_forward_forecasts(returns, window=24)

        forecast_time = returns[24][0]
        self.assertEqual(forecasts[forecast_time].training_last_time, returns[23][0])
        self.assertEqual(forecasts[forecast_time].forecast_time, forecast_time)
        self.assertNotIn(returns[23][0], forecasts)
        self.assertEqual(forecasts[returns[31][0]].training_last_time, returns[30][0])

    def test_signal_filter_requires_matching_direction_and_cost_coverage(self):
        self.assertTrue(research.filter_allows(1, 0.00020, 0.00010))
        self.assertFalse(research.filter_allows(1, -0.00020, 0.00010))
        self.assertFalse(research.filter_allows(1, 0.00010, 0.00010))
        self.assertFalse(research.filter_allows(-1, 0.00020, 0.00010))

    def test_invalid_fit_fails_closed(self):
        fit = research.fit_arma11([0.0] * 25)
        self.assertFalse(fit.converged)
        self.assertIsNone(fit.forecast())

    def test_loader_rejects_duplicate_or_out_of_order_bars(self):
        bars = [
            {"time": "2023-01-02T01:00:00", "open": 1.0, "high": 1.1,
             "low": 0.9, "close": 1.0, "spread": 1},
            {"time": "2023-01-02T00:00:00", "open": 1.0, "high": 1.1,
             "low": 0.9, "close": 1.0, "spread": 1},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bars.json"
            path.write_text(json.dumps({"history": bars}), encoding="utf-8")
            with self.assertRaises(ValueError):
                research.load_bars(path)

    def test_forecast_comparator_detects_a_mismatched_prediction(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = root / "reference.csv"
            log = root / "tester.log"
            reference.write_text(
                "forecast_time,training_last_time,forecast_log_return,phi,theta,observations,status\n"
                "2023-01-03T11:00:00,2023-01-03T10:00:00,0.00012,0.4,0.2,1000,ok\n",
                encoding="utf-8")
            log.write_text(
                "ARIMA_FORECAST time=2023.01.03 11:00 training_last=2023.01.03 10:00 "
                "n=1000 phi=0.40000000 theta=0.20000000 value=0.00013\n",
                encoding="utf-8")

            result = compare.compare_files(reference, log)

            log.write_text(
                "ARIMA_FORECAST time=2023.01.03 11:00 training_last=2023.01.03 10:00 "
                "n=1000 phi=0.40000000 theta=0.20000000 value=0.00012\n",
                encoding="utf-8")
            matched = compare.compare_files(reference, log)

        self.assertEqual(result["matched"], 1)
        self.assertFalse(result["passed"])
        self.assertAlmostEqual(result["max_abs_error"], 0.00001, places=10)
        self.assertTrue(matched["passed"])


if __name__ == "__main__":
    unittest.main()
