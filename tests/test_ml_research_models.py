import unittest

from ml_research.models import (
    ModelDependenciesMissing,
    _tft_internal_feature_names,
    missing_dependencies,
    require_families,
)


class MlResearchModelTests(unittest.TestCase):
    def test_model_families_have_explicit_dependency_gates(self):
        packages = {
            "xgboost": "xgboost", "catboost": "catboost", "lightgbm": "lightgbm",
            "lstm": "torch", "tft": "pytorch_forecasting",
        }
        status = {name: False for name in packages}
        self.assertEqual(missing_dependencies(("xgboost", "tft"), status),
                         {"xgboost": "xgboost", "tft": "pytorch_forecasting"})

    def test_require_families_names_missing_packages_before_any_training_starts(self):
        with self.assertRaises(ModelDependenciesMissing) as error:
            require_families(("catboost",), {"catboost": False})
        self.assertIn("catboost", str(error.exception))
        self.assertIn("pip install", str(error.exception))

    def test_unknown_model_family_is_rejected(self):
        with self.assertRaises(ValueError):
            missing_dependencies(("transformer_xl",), {})

    def test_tft_internal_feature_names_are_safe_and_order_preserving(self):
        names = _tft_internal_feature_names(["price.close", "sentiment.net", "missing.macro"])
        self.assertEqual(names, ["feature_0000", "feature_0001", "feature_0002"])
        self.assertTrue(all("." not in name for name in names))


if __name__ == "__main__":
    unittest.main()
