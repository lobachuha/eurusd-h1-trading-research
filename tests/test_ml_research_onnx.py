import unittest

from ml_research.onnx_tools import compare_probability_outputs


class MlResearchOnnxTests(unittest.TestCase):
    def test_onnx_probability_parity_passes_within_plan_tolerance(self):
        report = compare_probability_outputs(
            [[0.1, 0.8, 0.1], [0.7, 0.2, 0.1]],
            [[0.10001, 0.79999, 0.1], [0.7, 0.2, 0.1]],
            tolerance=1e-4,
        )
        self.assertTrue(report["passed"])
        self.assertLessEqual(report["max_abs_error"], 1e-4)

    def test_onnx_probability_parity_rejects_shape_and_value_mismatches(self):
        with self.assertRaises(ValueError):
            compare_probability_outputs([[0.2, 0.3, 0.5]], [[0.2, 0.8]])
        report = compare_probability_outputs([[0.1, 0.8, 0.1]], [[0.2, 0.7, 0.1]])
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["max_abs_error"], 0.1)


if __name__ == "__main__":
    unittest.main()
