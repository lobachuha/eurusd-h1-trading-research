"""Optional model adapters for the declared five-family benchmark.

Imports are lazy so data validation remains usable without the large ML
runtime.  The train-time defaults are deliberately fixed and modest; tuning
must happen only inside the development walk-forward folds.
"""

from __future__ import annotations

import importlib.util
import random
from typing import Mapping, Sequence


MODEL_PACKAGES = {
    "xgboost": "xgboost",
    "catboost": "catboost",
    "lightgbm": "lightgbm",
    "lstm": "torch",
    "tft": "pytorch_forecasting",
}
MODEL_FAMILIES = tuple(MODEL_PACKAGES)
LABEL_TO_INDEX = {-1: 0, 0: 1, 1: 2}
INDEX_TO_LABEL = (-1, 0, 1)


class ModelDependenciesMissing(RuntimeError):
    """Raised before training if a requested model library is unavailable."""


def model_availability() -> dict[str, bool]:
    return {family: importlib.util.find_spec(package) is not None
            for family, package in MODEL_PACKAGES.items()}


def missing_dependencies(
    families: Sequence[str], availability: Mapping[str, bool] | None = None,
) -> dict[str, str]:
    unknown = sorted(set(families) - set(MODEL_PACKAGES))
    if unknown:
        raise ValueError("unknown model families: " + ", ".join(unknown))
    status = availability if availability is not None else model_availability()
    return {family: MODEL_PACKAGES[family] for family in families if not status.get(family, False)}


def require_families(
    families: Sequence[str], availability: Mapping[str, bool] | None = None,
) -> None:
    missing = missing_dependencies(families, availability)
    if missing:
        details = ", ".join(f"{family} ({package})" for family, package in missing.items())
        raise ModelDependenciesMissing(
            f"missing model dependencies: {details}; install them with `pip install -e '.[ml]'`"
        )


def _encode_labels(labels: Sequence[int]) -> list[int]:
    if not labels or any(label not in LABEL_TO_INDEX for label in labels):
        raise ValueError("training labels must be a non-empty sequence from -1, 0, 1")
    if set(labels) != set(LABEL_TO_INDEX):
        raise ValueError("training fold must contain short, no-trade, and long classes")
    return [LABEL_TO_INDEX[label] for label in labels]


def _tft_internal_feature_names(feature_names: Sequence[str]) -> list[str]:
    """Map external feature names to safe, stable TFT dataset columns."""
    return [f"feature_{index:04d}" for index, _ in enumerate(feature_names)]


def create_boosting_classifier(family: str, random_state: int = 2601109):
    """Create a deterministic multiclass estimator with fixed baseline settings."""
    if family == "xgboost":
        require_families((family,))
        from xgboost import XGBClassifier
        return XGBClassifier(
            objective="multi:softprob", num_class=3, n_estimators=300,
            max_depth=4, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8,
            reg_lambda=1.0, eval_metric="mlogloss", random_state=random_state,
            n_jobs=1, tree_method="hist",
        )
    if family == "catboost":
        require_families((family,))
        from catboost import CatBoostClassifier
        return CatBoostClassifier(
            loss_function="MultiClass", iterations=300, depth=6, learning_rate=0.03,
            random_seed=random_state, verbose=False, allow_writing_files=False,
            thread_count=1,
        )
    if family == "lightgbm":
        require_families((family,))
        from lightgbm import LGBMClassifier
        return LGBMClassifier(
            objective="multiclass", num_class=3, n_estimators=300, max_depth=-1,
            num_leaves=15, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8,
            random_state=random_state, n_jobs=1, verbosity=-1,
        )
    raise ValueError(f"{family!r} is not a tabular boosting family")


def fit_boosting_classifier(
    family: str,
    features: Sequence[Sequence[float]],
    labels: Sequence[int],
    random_state: int = 2601109,
):
    if len(features) != len(labels) or not features:
        raise ValueError("features and labels must be non-empty and aligned")
    model = create_boosting_classifier(family, random_state)
    model.fit(features, _encode_labels(labels))
    return model


def predict_boosting_probabilities(model, features: Sequence[Sequence[float]]) -> list[list[float]]:
    """Return probabilities in the fixed short/flat/long output order."""
    raw = model.predict_proba(features)
    probabilities = []
    for row in raw:
        mapped = [0.0, 0.0, 0.0]
        for position, class_index in enumerate(model.classes_):
            mapped[int(class_index)] = float(row[position])
        total = sum(mapped)
        if total <= 0:
            raise ValueError("model returned an empty probability distribution")
        probabilities.append([value / total for value in mapped])
    return probabilities


def fit_lstm_classifier(
    features: Sequence[Sequence[float]],
    labels: Sequence[int],
    sequence_length: int = 64,
    epochs: int = 12,
    random_state: int = 2601109,
) -> dict[str, object]:
    """Fit a small CPU LSTM using only backward-looking feature windows."""
    require_families(("lstm",))
    if len(features) != len(labels) or len(features) < sequence_length:
        raise ValueError("LSTM needs aligned training rows at least one sequence long")
    encoded = _encode_labels(labels)
    import numpy as np
    import torch
    from torch import nn
    from torch.utils.data import DataLoader, Dataset

    # Small and medium single-symbol research folds are CPU-bound. Letting
    # PyTorch fan out to every host core makes each tiny recurrent batch much
    # slower and less predictable on developer machines.
    torch.set_num_threads(1)
    random.seed(random_state)
    np.random.seed(random_state)
    torch.manual_seed(random_state)
    torch.use_deterministic_algorithms(True, warn_only=True)
    values = np.asarray(features, dtype=np.float32)
    if values.ndim != 2 or not np.isfinite(values).all():
        raise ValueError("LSTM features must be a finite 2D numeric matrix")
    mean = values.mean(axis=0, dtype=np.float64).astype(np.float32)
    scale = values.std(axis=0, dtype=np.float64).astype(np.float32)
    scale[scale < 1e-8] = 1.0
    normalised = (values - mean) / scale
    targets = np.asarray(encoded, dtype=np.int64)

    class WindowDataset(Dataset):
        def __len__(self):
            return len(targets) - sequence_length + 1

        def __getitem__(self, item):
            end = item + sequence_length
            return (torch.from_numpy(normalised[item:end]), torch.tensor(targets[end - 1]))

    class LSTMNetwork(nn.Module):
        def __init__(self, input_size: int):
            super().__init__()
            self.recurrent = nn.LSTM(input_size, 32, batch_first=True)
            self.output = nn.Linear(32, 3)

        def forward(self, batch):
            states, _ = self.recurrent(batch)
            return self.output(states[:, -1, :])

    generator = torch.Generator().manual_seed(random_state)
    loader = DataLoader(WindowDataset(), batch_size=256, shuffle=True,
                        num_workers=0, generator=generator)
    network = LSTMNetwork(values.shape[1])
    optimizer = torch.optim.Adam(network.parameters(), lr=0.001)
    loss_fn = nn.CrossEntropyLoss()
    network.train()
    for _ in range(epochs):
        for window_batch, target_batch in loader:
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(network(window_batch), target_batch)
            loss.backward()
            optimizer.step()
    network.eval()
    return {"model": network, "mean": mean, "scale": scale,
            "sequence_length": sequence_length, "feature_count": values.shape[1],
            "label_order": list(INDEX_TO_LABEL)}


def predict_lstm_probabilities(
    bundle: Mapping[str, object], features: Sequence[Sequence[float]],
) -> list[list[float]]:
    require_families(("lstm",))
    import numpy as np
    import torch

    values = np.asarray(features, dtype=np.float32)
    sequence_length = int(bundle["sequence_length"])
    if values.ndim != 2 or values.shape[1] != int(bundle["feature_count"]):
        raise ValueError("LSTM inference matrix does not match the fitted feature width")
    if not np.isfinite(values).all():
        raise ValueError("LSTM inference features must be finite")
    if len(values) < sequence_length:
        return []
    normalized = (values - bundle["mean"]) / bundle["scale"]
    windows = np.stack([normalized[index - sequence_length + 1:index + 1]
                        for index in range(sequence_length - 1, len(values))])
    tensor = torch.from_numpy(windows)
    model = bundle["model"]
    model.eval()
    with torch.no_grad():
        outputs = torch.softmax(model(tensor), dim=-1).cpu().numpy()
    return [[float(value) for value in row] for row in outputs]


def fit_tft_classifier(
    features: Sequence[Sequence[float]],
    labels: Sequence[int],
    feature_names: Sequence[str],
    sequence_length: int = 64,
    epochs: int = 12,
    random_state: int = 2601109,
) -> dict[str, object]:
    """Fit a single-series Temporal Fusion Transformer on a chronological fold."""
    require_families(("tft",))
    if len(features) != len(labels) or len(features) < sequence_length:
        raise ValueError("TFT needs aligned training rows at least one encoder window long")
    if not feature_names or len(feature_names) != len(features[0]):
        raise ValueError("TFT feature_names must match the numeric input width")
    encoded = _encode_labels(labels)
    import numpy as np
    import pandas as pd
    import torch
    from lightning.pytorch import Trainer
    from pytorch_forecasting import TemporalFusionTransformer, TimeSeriesDataSet
    from pytorch_forecasting.data.encoders import NaNLabelEncoder
    from pytorch_forecasting.metrics import CrossEntropy

    torch.set_num_threads(1)
    random.seed(random_state)
    np.random.seed(random_state)
    torch.manual_seed(random_state)
    tft_feature_names = _tft_internal_feature_names(feature_names)
    frame = pd.DataFrame(features, columns=tft_feature_names)
    if not np.isfinite(frame.to_numpy(dtype=np.float32)).all():
        raise ValueError("TFT features must be finite; resolve missing values before fitting")
    frame["time_idx"] = np.arange(len(frame), dtype=np.int64)
    frame["series"] = "EURUSD"
    frame["target"] = encoded
    training = TimeSeriesDataSet(
        frame,
        time_idx="time_idx",
        target="target",
        group_ids=["series"],
        min_encoder_length=sequence_length,
        max_encoder_length=sequence_length,
        min_prediction_length=1,
        max_prediction_length=1,
        static_categoricals=["series"],
        # Features are sampled at a closed-bar decision time and are therefore
        # known to the model when it predicts the following return label.
        time_varying_known_reals=["time_idx", *tft_feature_names],
        time_varying_unknown_reals=[],
        target_normalizer=NaNLabelEncoder(add_nan=False),
        allow_missing_timesteps=False,
    )
    model = TemporalFusionTransformer.from_dataset(
        training, learning_rate=0.001, hidden_size=16, attention_head_size=2,
        dropout=0.1, hidden_continuous_size=8, output_size=3, loss=CrossEntropy(),
    )
    loader = training.to_dataloader(train=True, batch_size=256, num_workers=0)
    trainer = Trainer(
        max_epochs=epochs, accelerator="cpu", devices=1, deterministic=True,
        logger=False, enable_checkpointing=False, enable_model_summary=False,
        enable_progress_bar=False,
    )
    trainer.fit(model, train_dataloaders=loader)
    model.eval()
    return {"model": model, "dataset": training, "feature_names": list(feature_names),
            "tft_feature_names": tft_feature_names,
            "sequence_length": sequence_length, "label_order": list(INDEX_TO_LABEL),
            "training_rows": len(frame)}


def predict_tft_probabilities(
    bundle: Mapping[str, object],
    features: Sequence[Sequence[float]],
    labels: Sequence[int],
) -> list[list[float]]:
    require_families(("tft",))
    import numpy as np
    import pandas as pd
    import torch
    from pytorch_forecasting import TimeSeriesDataSet

    names = list(bundle["feature_names"])
    tft_feature_names = list(bundle["tft_feature_names"])
    values = np.asarray(features, dtype=np.float32)
    if values.ndim != 2 or values.shape[1] != len(names) or len(values) != len(labels):
        raise ValueError("TFT inference features and labels do not match the training schema")
    if not np.isfinite(values).all():
        raise ValueError("TFT inference features must be finite")
    frame = pd.DataFrame(values, columns=tft_feature_names)
    first_index = int(bundle["training_rows"]) - int(bundle["sequence_length"])
    frame["time_idx"] = np.arange(first_index, first_index + len(frame), dtype=np.int64)
    frame["series"] = "EURUSD"
    frame["target"] = _encode_labels(labels)
    dataset = TimeSeriesDataSet.from_dataset(
        bundle["dataset"], frame, stop_randomization=True, predict=False,
    )
    loader = dataset.to_dataloader(train=False, batch_size=256, num_workers=0)
    model = bundle["model"]
    model.eval()
    probabilities = []
    with torch.no_grad():
        for batch_x, _ in loader:
            output = model(batch_x)["prediction"]
            if output.ndim == 3:
                output = output[:, -1, :]
            probabilities.extend(torch.softmax(output, dim=-1).cpu().tolist())
    return [[float(value) for value in row] for row in probabilities]
