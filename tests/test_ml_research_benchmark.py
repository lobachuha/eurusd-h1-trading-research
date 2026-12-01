import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ml_research.benchmark import _probabilities, load_ready_dataset
from ml_research.pipeline import DataQualityError


class MlResearchBenchmarkTests(unittest.TestCase):
    def _dataset(self, root, research_ready=False, decision_time="2025-12-31T23:00:00"):
        root.mkdir(parents=True, exist_ok=True)
        (root / "dataset.manifest.json").write_text(json.dumps({
            "research_ready": research_ready,
            "feature_columns": ["price.return_1"],
        }))
        with (root / "dataset.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["decision_time", "price.return_1",
                                                        "target_1", "target_4", "target_12"])
            writer.writeheader()
            writer.writerow({"decision_time": decision_time, "price.return_1": 0.01,
                             "target_1": 1, "target_4": 1, "target_12": 1})

    def test_benchmark_refuses_smoke_dataset_before_loading_any_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._dataset(root)
            with self.assertRaises(DataQualityError):
                load_ready_dataset(root)

    def test_exploratory_mode_accepts_only_explicit_smoke_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._dataset(root)
            manifest_path = root / "dataset.manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["status"] = "exploratory_smoke"
            manifest_path.write_text(json.dumps(manifest))

            with self.assertRaises(DataQualityError):
                load_ready_dataset(root)
            rows, loaded_manifest = load_ready_dataset(root, allow_exploratory=True)

        self.assertTrue(rows)
        self.assertEqual(loaded_manifest["status"], "exploratory_smoke")

    def test_exploratory_mode_rejects_unknown_not_ready_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._dataset(root)
            with self.assertRaises(DataQualityError):
                load_ready_dataset(root, allow_exploratory=True)

    def test_benchmark_rejects_reserved_holdout_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._dataset(root, research_ready=True, decision_time="2026-01-01T00:00:00")
            with self.assertRaises(DataQualityError):
                load_ready_dataset(root)

    def test_tft_validation_does_not_receive_future_validation_targets(self):
        seen = {}

        def fake_predict(bundle, features, labels):
            seen["labels"] = labels
            return [[1 / 3, 1 / 3, 1 / 3] for _ in range(2)]

        train_x = [[0.0] for _ in range(70)]
        validation_x = [[0.1], [0.2]]
        train_y = [-1, 0, 1] * 23 + [-1]
        validation_y = [1, -1]
        with patch("ml_research.benchmark.fit_tft_classifier", return_value={}), \
                patch("ml_research.benchmark.predict_tft_probabilities", side_effect=fake_predict):
            _probabilities("tft", train_x, train_y, validation_x, validation_y,
                           ["feature"], seed=7)

        self.assertEqual(seen["labels"][:64], train_y[-64:])
        self.assertEqual(seen["labels"][64:], [0, 0])

    def test_exploratory_neural_epoch_override_reaches_lstm_training(self):
        train_x = [[0.0] for _ in range(70)]
        validation_x = [[0.1], [0.2]]
        train_y = [-1, 0, 1] * 23 + [-1]
        validation_y = [1, -1]
        with patch("ml_research.benchmark.fit_lstm_classifier", return_value={}) as fit, \
                patch("ml_research.benchmark.predict_lstm_probabilities",
                      return_value=[[1 / 3, 1 / 3, 1 / 3]] * 2):
            _probabilities("lstm", train_x, train_y, validation_x, validation_y,
                           ["feature"], seed=7, neural_epochs=3)

        self.assertEqual(fit.call_args.kwargs["epochs"], 3)


if __name__ == "__main__":
    unittest.main()
