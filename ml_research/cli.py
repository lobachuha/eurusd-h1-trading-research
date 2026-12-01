"""Command line entry points for the multi-factor research preparation."""

from __future__ import annotations

import argparse
import datetime as dt
import csv
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Sequence

from .benchmark import run_benchmark
from .pipeline import DataQualityError, EXTERNAL_FEATURE_GROUPS, FeatureFeed, build_dataset, load_bars
from .models import ModelDependenciesMissing


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "reports" / "eurusd_h1_2022_2025.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "reports" / "ml_research"
FEED_ARGUMENTS = {
    "orderbook": "--orderbook",
    "macro": "--macro",
    "sentiment": "--sentiment",
    "alternative": "--alternative",
}
MODEL_PACKAGES = {
    "numpy": "numpy",
    "pandas": "pandas",
    "pyarrow": "pyarrow",
    "scikit_learn": "sklearn",
    "xgboost": "xgboost",
    "catboost": "catboost",
    "lightgbm": "lightgbm",
    "lstm": "torch",
    "tft": "pytorch_forecasting",
    "onnx": "onnx",
    "onnxruntime": "onnxruntime",
    "onnxmltools": "onnxmltools",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ml-research")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare", help="validate feeds and build the H1 research dataset")
    prepare.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    prepare.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    prepare.add_argument("--format", choices=("csv", "parquet", "both"), default="csv")
    prepare.add_argument("--orderbook", type=Path)
    prepare.add_argument("--macro", type=Path)
    prepare.add_argument("--sentiment", type=Path)
    prepare.add_argument("--alternative", type=Path)
    prepare.add_argument("--source-metadata", type=Path,
                         help="JSON provenance/rights/timezone record required for full research runs")
    prepare.add_argument("--commission-per-lot", type=float, default=7.0)
    prepare.add_argument("--no-trade-bps", type=float, default=0.0)
    prepare.add_argument("--min-coverage", type=float, default=0.90)
    prepare.add_argument("--sentiment-max-staleness-hours", type=float, default=24.0,
                         help="override the default sentiment feed expiry (weekly feeds need a larger value)")
    prepare.add_argument("--exploratory-price-only", action="store_true",
                         help="allow a price-only smoke run; its manifest can never mark it research-ready")
    benchmark = subparsers.add_parser("benchmark", help="fit all five model families on development folds")
    benchmark.add_argument("--dataset-dir", type=Path, default=DEFAULT_OUTPUT)
    benchmark.add_argument("--output", type=Path, default=DEFAULT_OUTPUT / "benchmark.json")
    benchmark.add_argument("--exploratory", action="store_true",
                           help="allow price-only or partial smoke manifests; output is never trading-grade")
    benchmark.add_argument("--neural-epochs", type=int, default=12,
                           help="LSTM/TFT training epochs per fold (default 12)")
    return parser


def _write_dataset(output_dir: Path, rows: list[dict[str, object]], manifest: dict[str, object],
                   data_format: str) -> None:
    if data_format in ("parquet", "both"):
        try:
            import pandas as pd
            import pyarrow  # noqa: F401 - explicit engine dependency
        except ImportError as error:
            raise DataQualityError("Parquet output requires pandas and pyarrow; install `.[ml]`") from error
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "dataset.csv"
    manifest_path = output_dir / "dataset.manifest.json"
    fields = list(rows[0]) if rows else []
    temp_manifest = manifest_path.with_suffix(".json.tmp")
    if data_format in ("csv", "both"):
        temp_csv = csv_path.with_suffix(".csv.tmp")
        with temp_csv.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
            writer.writeheader()
            writer.writerows(rows)
        temp_csv.replace(csv_path)
    if data_format in ("parquet", "both"):
        parquet_path = output_dir / "dataset.parquet"
        temp_parquet = output_dir / "dataset.parquet.tmp"
        pd.DataFrame.from_records(rows, columns=fields).to_parquet(temp_parquet, index=False, engine="pyarrow")
        temp_parquet.replace(parquet_path)
    temp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_manifest.replace(manifest_path)


def _load_source_metadata(path: Path | None) -> dict[str, dict[str, object]]:
    if path is None:
        raise DataQualityError("full multi-factor preparation requires --source-metadata")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DataQualityError(f"cannot read source metadata: {error}") from error
    required_fields = (
        "provider", "license", "timezone", "timestamps_normalized_to_bar_timezone",
        "frequency", "instrument", "collection_method", "research_use_authorized",
    )
    result = {}
    for group in EXTERNAL_FEATURE_GROUPS:
        record = document.get(group) if isinstance(document, dict) else None
        if not isinstance(record, dict):
            raise DataQualityError(f"source metadata is missing group {group}")
        missing = [name for name in required_fields if not record.get(name)]
        if missing:
            raise DataQualityError(f"source metadata {group} is missing: " + ", ".join(missing))
        if record["timestamps_normalized_to_bar_timezone"] is not True:
            raise DataQualityError(f"source metadata {group} timestamps are not normalized to the bar timezone")
        if record["instrument"] != "EURUSD":
            raise DataQualityError(f"source metadata {group} instrument must be EURUSD")
        if record["research_use_authorized"] is not True:
            raise DataQualityError(f"source metadata {group} does not confirm research-use authorization")
        result[group] = {name: record[name] for name in required_fields}
    return result


def _prepare(args: argparse.Namespace) -> int:
    if not math.isfinite(args.sentiment_max_staleness_hours) or args.sentiment_max_staleness_hours <= 0:
        raise DataQualityError("--sentiment-max-staleness-hours must be finite and positive")
    feeds = []
    for group in FEED_ARGUMENTS:
        path = getattr(args, group)
        if path is not None:
            max_staleness = {
                "orderbook": dt.timedelta(minutes=5),
                "sentiment": dt.timedelta(hours=args.sentiment_max_staleness_hours),
                "alternative": dt.timedelta(hours=24),
            }.get(group)
            feeds.append(FeatureFeed.from_csv(group, path, max_staleness=max_staleness))

    full_run = not args.exploratory_price_only
    source_metadata = {}
    if full_run:
        absent = sorted(set(EXTERNAL_FEATURE_GROUPS) - {feed.name for feed in feeds})
        if absent:
            raise DataQualityError(
                "full multi-factor preparation requires archived feeds for: " + ", ".join(absent)
                + "; use --exploratory-price-only for a non-deployable price-only smoke run"
            )
        source_metadata = _load_source_metadata(args.source_metadata)

    bars = load_bars(args.input)
    rows = build_dataset(
        bars,
        feeds=feeds,
        horizons=(1, 4, 12),
        commission_per_lot=args.commission_per_lot,
        no_trade_bps=args.no_trade_bps,
        require_groups=EXTERNAL_FEATURE_GROUPS if full_run else (),
    )
    if not rows:
        raise DataQualityError("no rows remain after feature warmup and holdout purge")

    coverage = {}
    for group in EXTERNAL_FEATURE_GROUPS:
        coverage[group] = sum(1 for row in rows if row.get(f"missing.{group}") == 0.0) / len(rows)
    missing_coverage = [group for group, value in coverage.items() if value < args.min_coverage]
    package_status = {name: importlib.util.find_spec(package) is not None
                      for name, package in MODEL_PACKAGES.items()}
    data_ready = full_run and not missing_coverage
    research_ready = data_ready and all(package_status.values())
    feed_archive_metadata = []
    for feed in feeds:
        feed_archive_metadata.append({
            "group": feed.name,
            "path": str(getattr(args, feed.name).resolve()),
            "observations": len(feed.observations),
            "first_available_at": feed.observations[0][0].isoformat(),
            "last_available_at": feed.observations[-1][0].isoformat(),
            "feature_columns": list(feed.feature_names),
            "max_staleness_seconds": feed.max_staleness.total_seconds() if feed.max_staleness else None,
            "provenance": source_metadata.get(feed.name),
        })
    status = (("exploratory_smoke" if feeds else "price_only_smoke") if not full_run else
              "feature_coverage_incomplete" if missing_coverage else
              "model_dependencies_missing" if not all(package_status.values()) else
              "multi_factor_ready_for_modeling")
    manifest = {
        "schema_version": 1,
        "symbol": "EURUSD",
        "timeframe": "H1",
        "source": str(args.input.resolve()),
        "source_rows": len(bars),
        "source_first_bar": bars[0].time.isoformat(),
        "source_last_bar": bars[-1].time.isoformat(),
        "decision_rows": len(rows),
        "decision_first_time": rows[0]["decision_time"],
        "decision_last_time": rows[-1]["decision_time"],
        "horizons_bars": [1, 4, 12],
        "target_classes": {"-1": "short", "0": "no_trade", "1": "long"},
        "commission_per_lot_usd": args.commission_per_lot,
        "no_trade_threshold_bps": args.no_trade_bps,
        "group_coverage": coverage,
        "feed_archives": feed_archive_metadata,
        "minimum_group_coverage": args.min_coverage,
        "missing_required_coverage_groups": missing_coverage,
        "feature_columns": [name for name in rows[0]
                             if not name.startswith("target_")
                             and not name.startswith("label_end_time_")
                             and name != "decision_time"],
        "model_stack_available": package_status,
        "dataset_formats": ["csv", "parquet"] if args.format == "both" else [args.format],
        "data_ready": data_ready,
        "research_ready": research_ready,
        "status": status,
        "holdout_policy": "Rows whose decision or label end reaches 2026-01-01 are excluded.",
        "notes": [
            "Coverage readiness does not establish source licensing, economic validity, or ONNX/MT5 compatibility.",
            "2026 holdout rows and labels are deliberately excluded from this preparation command.",
        ],
    }
    if not full_run:
        manifest["research_ready"] = False
    _write_dataset(args.output_dir, rows, manifest, args.format)
    print(json.dumps({"output_dir": str(args.output_dir.resolve()),
                      "rows": len(rows), "research_ready": manifest["research_ready"],
                      "status": manifest["status"], "group_coverage": coverage,
                      "model_stack_available": package_status}, ensure_ascii=False, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "prepare" and not 0.0 < args.min_coverage <= 1.0:
        parser.error("--min-coverage must be in (0, 1]")
    try:
        if args.command == "prepare":
            return _prepare(args)
        if args.command == "benchmark":
            report = run_benchmark(
                args.dataset_dir, args.output, allow_exploratory=args.exploratory,
                progress=lambda message: print(message, file=sys.stderr, flush=True),
                neural_epochs=args.neural_epochs,
            )
            print(json.dumps({"output": str(args.output.resolve()),
                              "folds": len(report["fold_results"]),
                              "holdout_used": report["holdout_used"],
                              "study_grade": report["study_grade"],
                              "trading_candidates_selected": report["trading_candidates_selected"]},
                             ensure_ascii=False, indent=2))
            return 0
    except DataQualityError as error:
        print(f"data-quality error: {error}", file=sys.stderr)
        return 2
    except ModelDependenciesMissing as error:
        print(f"model-stack error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
