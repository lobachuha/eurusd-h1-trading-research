import json
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from ml_research.pipeline import (
    Bar,
    DataQualityError,
    FeatureFeed,
    build_dataset,
    load_bars,
    make_walk_forward_splits,
    merge_feed_asof,
)


def bars(count=80):
    result = []
    start = dt.datetime(2023, 1, 1)
    for index in range(count):
        close = 1.1 + index * 0.0001
        result.append({
            "time": (start + dt.timedelta(hours=index)).isoformat(),
            "open": close - 0.00002,
            "high": close + 0.00005,
            "low": close - 0.00005,
            "close": close,
            "tick_volume": 100 + index,
            "spread": 10,
        })
    return result


class MlResearchPipelineTests(unittest.TestCase):
    def test_load_bars_rejects_out_of_order_and_invalid_ohlc(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bars.json"
            path.write_text(json.dumps({"history": list(reversed(bars(3)))}))
            with self.assertRaises(DataQualityError):
                load_bars(path)

    def test_preconstructed_bar_objects_are_validated(self):
        invalid = Bar(dt.datetime(2023, 1, 1), 1.1, 1.0, 1.05, 1.1, 10, 2)
        with self.assertRaises(DataQualityError):
            load_bars([invalid])

            bad = bars(2)
            bad[1]["high"] = bad[1]["low"] - 1
            path.write_text(json.dumps({"history": bad}))
            with self.assertRaises(DataQualityError):
                load_bars(path)

    def test_asof_join_uses_only_values_available_at_decision_time(self):
        feed = FeatureFeed("sentiment", [
            (dt.datetime.fromisoformat("2023-01-01T00:30:00"), {"score": 0.1}),
            (dt.datetime.fromisoformat("2023-01-01T02:30:00"), {"score": 0.9}),
        ])

        before_close = merge_feed_asof(feed, "2023-01-01T01:00:00")
        after_release = merge_feed_asof(feed, "2023-01-01T03:00:00")

        self.assertEqual(before_close, {"sentiment.score": 0.1})
        self.assertEqual(after_release, {"sentiment.score": 0.9})

    def test_asof_join_marks_stale_feed_values_unavailable(self):
        feed = FeatureFeed("orderbook", [
            (dt.datetime.fromisoformat("2023-01-01T00:00:00"), {"imbalance": 0.2}),
        ], max_staleness=dt.timedelta(minutes=5))
        self.assertEqual(merge_feed_asof(feed, "2023-01-01T01:00:00"), {})

    def test_dataset_has_cost_adjusted_three_class_labels_and_no_future_rows(self):
        source = bars(32)
        rows = build_dataset(source, horizons=(1, 4, 12), commission_per_lot=7.0)

        self.assertEqual(len(rows), len(source) - 12)
        for row in rows:
            self.assertLessEqual(row["decision_time"], row["label_end_time_12"])
            self.assertIn(row["target_1"], {-1, 0, 1})
            self.assertIn(row["target_4"], {-1, 0, 1})
            self.assertIn(row["target_12"], {-1, 0, 1})
            self.assertNotIn("close", row)

    def test_dataset_fails_closed_when_required_factor_group_is_missing(self):
        with self.assertRaises(DataQualityError):
            build_dataset(bars(), require_groups=("orderbook", "macro", "sentiment", "alternative"))

    def test_price_only_smoke_dataset_marks_all_external_groups_missing(self):
        rows = build_dataset(bars(32))
        self.assertEqual(rows[0]["missing.orderbook"], 1.0)
        self.assertEqual(rows[0]["missing.macro"], 1.0)
        self.assertEqual(rows[0]["missing.sentiment"], 1.0)
        self.assertEqual(rows[0]["missing.alternative"], 1.0)

    def test_price_feature_contract_produces_a_wide_lagged_matrix(self):
        row = build_dataset(bars(100))[0]
        price_features = [name for name in row if name.startswith("price.")]
        self.assertGreaterEqual(len(price_features), 150)

    def test_dataset_never_emits_reserved_2026_holdout_rows_or_labels(self):
        source = bars(32)
        start = dt.datetime.fromisoformat(source[0]["time"])
        for index in range(32):
            source[index]["time"] = (start.replace(year=2025) + dt.timedelta(hours=index)).isoformat()
        rows = build_dataset(source, holdout_start="2025-01-02T00:00:00")
        self.assertTrue(rows)
        self.assertTrue(all(not row["decision_time"].startswith("2025-01-02") for row in rows))
        self.assertTrue(all(dt.datetime.fromisoformat(row["label_end_time_12"]) < dt.datetime(2025, 1, 2)
                            for row in rows))

    def test_dataset_purges_a_label_candle_that_closes_at_holdout_start(self):
        source = bars(14)
        start = dt.datetime(2025, 12, 31, 11, 0)
        for index in range(len(source)):
            source[index]["time"] = (start + dt.timedelta(hours=index)).isoformat()
        rows = build_dataset(source, holdout_start="2026-01-01T00:00:00")
        self.assertEqual(rows, [])

    def test_walk_forward_splits_are_chronological_and_purge_longest_horizon(self):
        rows = []
        for year in (2021, 2022, 2023, 2024, 2025, 2026):
            for month in range(1, 13):
                rows.append({"decision_time": f"{year}-{month:02d}-15T00:00:00"})

        splits = make_walk_forward_splits(rows, horizons=(1, 4, 12), years=(2023, 2024, 2025))

        self.assertEqual([item["year"] for item in splits], [2023, 2024, 2025])
        for split in splits:
            self.assertLess(split["train"][-1]["decision_time"], split["validation"][0]["decision_time"])
            self.assertEqual(split["purge_bars"], 12)
            self.assertTrue(all("2026" not in row["decision_time"] for row in split["train"] + split["validation"]))

    def test_feed_loader_requires_availability_timestamp_and_numeric_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "macro.csv"
            path.write_text("available_at,actual\n2023-01-01T00:00:00,not-a-number\n")
            with self.assertRaises(DataQualityError):
                FeatureFeed.from_csv("macro", path)

    def test_orderbook_csv_derives_depth_imbalance_and_has_stable_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "book.csv"
            path.write_text(
                "available_at,bid_volume_1,ask_volume_1,bid_volume_2,ask_volume_2\n"
                "2023-01-01T00:00:00,8,2,7,3\n"
                "2023-01-01T01:00:00,5,5,4,6\n"
            )
            feed = FeatureFeed.from_csv("orderbook", path)
        self.assertAlmostEqual(feed.observations[0][1]["imbalance_top1"], 0.6)
        self.assertAlmostEqual(feed.observations[0][1]["imbalance_depth"], 0.5)
        self.assertEqual(set(feed.observations[0][1]), set(feed.observations[1][1]))

    def test_feed_loader_rejects_out_of_order_source_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sentiment.csv"
            path.write_text("available_at,score\n2023-01-01T01:00:00,0.5\n"
                            "2023-01-01T00:00:00,0.4\n")
            with self.assertRaises(DataQualityError):
                FeatureFeed.from_csv("sentiment", path)

    def test_orderbook_feed_rejects_negative_depth_volumes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "book.csv"
            path.write_text("available_at,bid_volume_1,ask_volume_1\n"
                            "2023-01-01T00:00:00,-1,2\n")
            with self.assertRaises(DataQualityError):
                FeatureFeed.from_csv("orderbook", path)

    def test_dataset_rejects_nonfinite_cost_settings(self):
        with self.assertRaises(DataQualityError):
            build_dataset(bars(), commission_per_lot=float("nan"))


if __name__ == "__main__":
    unittest.main()
