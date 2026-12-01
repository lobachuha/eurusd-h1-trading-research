import unittest

from ml_research.metrics import evaluate_probabilities


class MlResearchMetricsTests(unittest.TestCase):
    def test_metrics_score_three_class_probabilities_in_fixed_short_flat_long_order(self):
        result = evaluate_probabilities(
            [-1, 0, 1],
            [[0.8, 0.1, 0.1], [0.1, 0.8, 0.1], [0.1, 0.1, 0.8]],
        )
        self.assertEqual(result["accuracy"], 1.0)
        self.assertLess(result["log_loss"], 0.23)
        self.assertLess(result["brier_score"], 0.1)
        self.assertEqual(result["macro_average_precision"], 1.0)

    def test_metrics_reject_misaligned_or_invalid_probabilities(self):
        with self.assertRaises(ValueError):
            evaluate_probabilities([1], [])
        with self.assertRaises(ValueError):
            evaluate_probabilities([1], [[0.2, 0.2, 0.2]])


if __name__ == "__main__":
    unittest.main()
