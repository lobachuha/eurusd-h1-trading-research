"""Chronological five-family forecast benchmark for a ready dataset."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .metrics import evaluate_probabilities
from .models import (
    MODEL_FAMILIES,
    fit_boosting_classifier,
    fit_lstm_classifier,
    fit_tft_classifier,
    model_availability,
    predict_boosting_probabilities,
    predict_lstm_probabilities,
    predict_tft_probabilities,
    require_families,
)
from .pipeline import DataQualityError, make_walk_forward_splits


HORIZONS = (1, 4, 12)
DEV_YEARS = (2023, 2024, 2025)


def load_ready_dataset(
    dataset_dir: str | Path,
    allow_exploratory: bool = False,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    root = Path(dataset_dir)
    try:
        manifest = json.loads((root / "dataset.manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DataQualityError(f"cannot read dataset manifest: {error}") from error
    research_ready = manifest.get("research_ready") is True
    smoke_statuses = {"price_only_smoke", "exploratory_smoke"}
    exploratory_ready = (
        allow_exploratory
        and not research_ready
        and manifest.get("status") in smoke_statuses
    )
    if not research_ready and not exploratory_ready:
        raise DataQualityError(
            "dataset is not research-ready; complete required source coverage first "
            "or explicitly use --exploratory for a labelled smoke dataset"
        )
    feature_names = manifest.get("feature_columns")
    if not isinstance(feature_names, list) or not feature_names:
        raise DataQualityError("dataset manifest has no ordered feature_columns")
    rows = []
    try:
        csv_path = root / "dataset.csv"
        if csv_path.exists():
            with csv_path.open(newline="", encoding="utf-8") as stream:
                raw_rows = list(csv.DictReader(stream))
        else:
            parquet_path = root / "dataset.parquet"
            if not parquet_path.exists():
                raise DataQualityError("dataset.csv or dataset.parquet is required")
            try:
                import pandas as pd
            except ImportError as error:
                raise DataQualityError("reading Parquet requires pandas and pyarrow") from error
            raw_rows = pd.read_parquet(parquet_path, engine="pyarrow").to_dict(orient="records")
        for raw in raw_rows:
            item: dict[str, object] = {"decision_time": str(raw["decision_time"])}
            for name in feature_names:
                item[name] = float(raw[name])
            for horizon in HORIZONS:
                item[f"target_{horizon}"] = int(raw[f"target_{horizon}"])
            rows.append(item)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise DataQualityError(f"invalid dataset CSV: {error}") from error
    if not rows:
        raise DataQualityError("dataset CSV has no rows")
    if any(str(row["decision_time"])[:4] == "2026" for row in rows):
        raise DataQualityError("development dataset contains reserved 2026 holdout rows")
    return rows, manifest


def _probabilities(family: str, train_x, train_y, validation_x, validation_y,
                   feature_names: Sequence[str], seed: int, neural_epochs: int = 12):
    if family in ("xgboost", "catboost", "lightgbm"):
        model = fit_boosting_classifier(family, train_x, train_y, seed)
        return predict_boosting_probabilities(model, validation_x)
    if family == "lstm":
        model = fit_lstm_classifier(train_x, train_y, sequence_length=64,
                                    epochs=neural_epochs, random_state=seed)
        # A 63-row prefix gives the first validation prediction its full 64-bar window.
        context = list(train_x[-63:]) + list(validation_x)
        result = predict_lstm_probabilities(model, context)
        return result[-len(validation_x):]
    model = fit_tft_classifier(train_x, train_y, feature_names, sequence_length=64,
                               epochs=neural_epochs, random_state=seed)
    context_size = 64
    context_x = list(train_x[-context_size:]) + list(validation_x)
    # The classifier's target is also used as TFT's encoder history. Validation
    # outcomes are unknown at each decision time, so never teacher-force the
    # actual holdout labels through later validation predictions. A flat class
    # placeholder supplies a deterministic input until a matured live target
    # history is available in the MT5 serving path.
    context_y = list(train_y[-context_size:]) + [0] * len(validation_y)
    result = predict_tft_probabilities(model, context_x, context_y)
    return result[-len(validation_x):]


def run_benchmark(
    dataset_dir: str | Path,
    output: str | Path,
    allow_exploratory: bool = False,
    progress: Callable[[str], None] | None = None,
    neural_epochs: int = 12,
) -> dict[str, object]:
    if not isinstance(neural_epochs, int) or neural_epochs <= 0:
        raise DataQualityError("neural_epochs must be a positive integer")
    rows, manifest = load_ready_dataset(dataset_dir, allow_exploratory=allow_exploratory)
    # Do not even import/train a subset: the planned comparison requires all five
    # families under the same folds and horizons.
    require_families(MODEL_FAMILIES)
    feature_names = list(manifest["feature_columns"])
    splits = make_walk_forward_splits(rows, HORIZONS, DEV_YEARS)
    if {split["year"] for split in splits} != set(DEV_YEARS):
        raise DataQualityError("dataset must contain every development validation year 2023-2025")

    results = []
    for split in splits:
        train = split["train"]
        validation = split["validation"]
        if progress is not None:
            progress(f"year {split['year']}: train={len(train)} validation={len(validation)}")
        train_x = [[float(row[name]) for name in feature_names] for row in train]
        validation_x = [[float(row[name]) for name in feature_names] for row in validation]
        for horizon in HORIZONS:
            train_y = [int(row[f"target_{horizon}"]) for row in train]
            validation_y = [int(row[f"target_{horizon}"]) for row in validation]
            for family in MODEL_FAMILIES:
                record: dict[str, object] = {
                    "family": family, "horizon_bars": horizon, "validation_year": split["year"],
                    "train_samples": len(train), "validation_samples": len(validation),
                    "purge_bars": split["purge_bars"],
                }
                try:
                    probabilities = _probabilities(
                        family, train_x, train_y, validation_x, validation_y,
                        feature_names, seed=2601109 + split["year"] + horizon,
                        neural_epochs=neural_epochs,
                    )
                    if len(probabilities) != len(validation_y):
                        raise ValueError(
                            f"model returned {len(probabilities)} rows for {len(validation_y)} validation samples"
                        )
                    record["metrics"] = evaluate_probabilities(validation_y, probabilities)
                    record["status"] = "ok"
                except Exception as error:
                    # Keep every failed fold visible and continue the matrix so
                    # one incompatible framework cannot hide the other results.
                    record["status"] = "failed"
                    record["error"] = f"{type(error).__name__}: {error}"
                results.append(record)
                if progress is not None:
                    progress(
                        f"{family} horizon={horizon} year={split['year']}: {record['status']}"
                        + (f" ({record['error']})" if record.get("error") else "")
                    )

    aggregates = []
    for family in MODEL_FAMILIES:
        for horizon in HORIZONS:
            cells = [record for record in results if record["family"] == family
                     and record["horizon_bars"] == horizon]
            successful = [record["metrics"] for record in cells if record["status"] == "ok"]
            aggregate = ({name: sum(float(metric[name]) for metric in successful) / len(successful)
                          for name in ("log_loss", "brier_score", "macro_average_precision", "accuracy")}
                         if successful else {name: None for name in
                                             ("log_loss", "brier_score", "macro_average_precision", "accuracy")})
            aggregates.append({"family": family, "horizon_bars": horizon,
                               "successful_folds": len(successful), "folds": len(cells),
                               "mean_metrics": aggregate,
                               "status": "ok" if len(successful) == len(cells) else "incomplete"})
    ranking = sorted(
        aggregates,
        key=lambda item: (item["status"] != "ok",
                          item["mean_metrics"]["log_loss"] if item["mean_metrics"]["log_loss"] is not None else float("inf"),
                          item["mean_metrics"]["brier_score"] if item["mean_metrics"]["brier_score"] is not None else float("inf")),
    )
    report = {
        "schema_version": 1,
        "study": "eurusd_h1_multifactor_ml",
        "study_grade": "research_ready_multifactor" if manifest.get("research_ready") is True
        else "exploratory_incomplete_factors",
        "research_ready": manifest.get("research_ready") is True,
        "dataset_status": manifest.get("status"),
        "group_coverage": manifest.get("group_coverage", {}),
        "training_config": {
            "tree_estimators": 300,
            "neural_epochs": neural_epochs,
            "neural_epochs_overridden": neural_epochs != 12,
        },
        "development_years": list(DEV_YEARS),
        "holdout_year": 2026,
        "holdout_used": False,
        "features": feature_names,
        "model_availability": model_availability(),
        "fold_results": results,
        "aggregate_results": aggregates,
        "prediction_metric_ranking": ranking,
        "trading_candidates_selected": False,
        "note": "Prediction metrics shortlist models; MT5 trading gates still decide eligibility.",
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
