import datetime as dt
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from ml_research.cli import main


class MlResearchCliTests(unittest.TestCase):
    def _write_prices(self, path):
        rows = []
        start = dt.datetime(2023, 1, 1)
        for index in range(50):
            price = 1.1 + index * 0.0001
            rows.append({
                "time": (start + dt.timedelta(hours=index)).isoformat(),
                "open": price - .00001, "high": price + .00002,
                "low": price - .00002, "close": price,
                "tick_volume": 100, "spread": 10,
            })
        path.write_text(json.dumps({"symbol": "EURUSD", "period": "H1", "history": rows}))

    def _write_feeds(self, directory):
        start = dt.datetime(2023, 1, 1)
        columns = {
            "orderbook": {"bid_volume_1": 10, "ask_volume_1": 5},
            "macro": {"surprise": 0.0},
            "sentiment": {"score": 0.2},
            "alternative": {"flow": 0.1},
        }
        paths = {}
        for group, fields in columns.items():
            path = directory / f"{group}.csv"
            with path.open("w") as stream:
                stream.write("available_at," + ",".join(fields) + "\n")
                for index in range(50):
                    timestamp_value = start + dt.timedelta(hours=index)
                    if group == "orderbook":
                        timestamp_value += dt.timedelta(minutes=59)
                    timestamp = timestamp_value.isoformat()
                    stream.write(timestamp + "," + ",".join(str(value) for value in fields.values()) + "\n")
            paths[group] = path
        return paths

    def _write_source_metadata(self, path):
        groups = ("orderbook", "macro", "sentiment", "alternative")
        path.write_text(json.dumps({group: {
            "provider": f"test-{group}", "license": "research-only",
            "timezone": "broker-server", "timestamps_normalized_to_bar_timezone": True,
            "frequency": "hourly", "instrument": "EURUSD", "collection_method": "archive",
            "research_use_authorized": True,
        } for group in groups}))

    def test_price_only_smoke_writes_unready_manifest_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "bars.json"
            output = Path(directory) / "out"
            self._write_prices(source)

            result = main(["prepare", "--input", str(source), "--output-dir", str(output),
                           "--exploratory-price-only"])

            self.assertEqual(result, 0)
            manifest = json.loads((output / "dataset.manifest.json").read_text())
            self.assertFalse(manifest["research_ready"])
            self.assertEqual(manifest["status"], "price_only_smoke")
            self.assertTrue((output / "dataset.csv").exists())
            self.assertEqual(set(manifest["group_coverage"]),
                             {"orderbook", "macro", "sentiment", "alternative"})
            self.assertTrue(all(value == 0.0 for value in manifest["group_coverage"].values()))

    def test_weekly_sentiment_proxy_can_use_a_longer_staleness_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "bars.json"
            output = root / "out"
            self._write_prices(source)
            feed = root / "sentiment.csv"
            feed.write_text("available_at,net_position\n2023-01-01T00:00:00,0.2\n")

            result = main(["prepare", "--input", str(source), "--output-dir", str(output),
                           "--exploratory-price-only", "--sentiment", str(feed),
                           "--sentiment-max-staleness-hours", "60"])

            self.assertEqual(result, 0)
            manifest = json.loads((output / "dataset.manifest.json").read_text())
            self.assertGreater(manifest["group_coverage"]["sentiment"], 0.99)
            self.assertEqual(manifest["feed_archives"][0]["max_staleness_seconds"], 60 * 3600)

    def test_full_prepare_refuses_to_publish_when_external_feeds_are_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "bars.json"
            output = Path(directory) / "out"
            self._write_prices(source)

            result = main(["prepare", "--input", str(source), "--output-dir", str(output)])

            self.assertEqual(result, 2)
            self.assertFalse(output.exists())

    def test_full_prepare_requires_source_metadata_and_marks_missing_model_stack(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "bars.json"
            output = root / "out"
            self._write_prices(source)
            feeds = self._write_feeds(root)
            args = ["prepare", "--input", str(source), "--output-dir", str(output)]
            for group, path in feeds.items():
                args.extend([f"--{group}", str(path)])

            self.assertEqual(main(args), 2)
            self.assertFalse(output.exists())

            metadata = root / "sources.json"
            self._write_source_metadata(metadata)
            args.extend(["--source-metadata", str(metadata)])
            self.assertEqual(main(args), 0)
            manifest = json.loads((output / "dataset.manifest.json").read_text())
            self.assertTrue(manifest["data_ready"])
            self.assertFalse(manifest["research_ready"])
            self.assertEqual(manifest["status"], "model_dependencies_missing")

    def test_benchmark_command_checks_dataset_instead_of_prepare_only_arguments(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "dataset.manifest.json").write_text(json.dumps({"research_ready": False}))
            (root / "dataset.csv").write_text("decision_time\n")
            self.assertEqual(main(["benchmark", "--dataset-dir", str(root),
                                   "--output", str(root / "result.json")]), 2)

    @unittest.skipIf(importlib.util.find_spec("pandas") and importlib.util.find_spec("pyarrow"),
                     "Parquet dependencies are available")
    def test_parquet_output_fails_before_creating_partial_artifacts_without_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "bars.json"
            output = root / "out"
            self._write_prices(source)
            result = main(["prepare", "--input", str(source), "--output-dir", str(output),
                           "--exploratory-price-only", "--format", "parquet"])
            self.assertEqual(result, 2)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
