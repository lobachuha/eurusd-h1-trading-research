"""ONNX export qualification and parity checks for the MQL5 tensor interface."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence


def compare_probability_outputs(
    expected: Sequence[Sequence[float]],
    actual: Sequence[Sequence[float]],
    tolerance: float = 1e-4,
) -> dict[str, float | int | bool]:
    """Compare Python and exported-runtime probabilities with a fixed tolerance."""
    if tolerance <= 0 or not math.isfinite(tolerance):
        raise ValueError("tolerance must be a finite positive number")
    if len(expected) != len(actual) or not expected:
        raise ValueError("probability outputs must have the same non-zero row count")
    errors = []
    for expected_row, actual_row in zip(expected, actual):
        if len(expected_row) != 3 or len(actual_row) != 3:
            raise ValueError("probability outputs must have fixed short/flat/long width 3")
        for expected_value, actual_value in zip(expected_row, actual_row):
            if not math.isfinite(float(expected_value)) or not math.isfinite(float(actual_value)):
                raise ValueError("probability outputs must be finite")
            errors.append(abs(float(expected_value) - float(actual_value)))
    max_error = max(errors)
    return {"rows": len(expected), "max_abs_error": max_error,
            "tolerance": tolerance, "passed": max_error <= tolerance}


def validate_mql_tensor_model(path: str | Path) -> dict[str, object]:
    """Check ONNX structure against MQL5's tensor-only fixed-shape contract."""
    try:
        import onnx
    except ImportError as error:
        raise RuntimeError("ONNX validation requires the optional `onnx` package") from error
    model = onnx.load(str(path))
    onnx.checker.check_model(model)
    if len(model.graph.input) != 1 or len(model.graph.output) != 1:
        raise ValueError("MQL5 candidate models must have one tensor input and one tensor output")
    values = [("input", item) for item in model.graph.input] + [
        ("output", item) for item in model.graph.output
    ]
    shapes = {}
    for kind, value in values:
        if not value.type.HasField("tensor_type"):
            raise ValueError(f"MQL5 ONNX {kind} {value.name!r} is not a tensor")
        tensor = value.type.tensor_type
        if tensor.elem_type not in (onnx.TensorProto.FLOAT, onnx.TensorProto.DOUBLE):
            raise ValueError(f"MQL5 ONNX {kind} {value.name!r} must use float or double tensors")
        dimensions = []
        for dimension in tensor.shape.dim:
            if not dimension.HasField("dim_value") or dimension.dim_value <= 0:
                raise ValueError(f"MQL5 ONNX {kind} {value.name!r} must have fixed positive dimensions")
            dimensions.append(int(dimension.dim_value))
        if not dimensions:
            raise ValueError(f"MQL5 ONNX {kind} {value.name!r} must have at least one tensor dimension")
        if kind == "output" and dimensions[-1] != 3:
            raise ValueError("MQL5 candidate output must contain short/flat/long probabilities")
        shapes[f"{kind}:{value.name}"] = dimensions
    return {"path": str(Path(path)), "inputs": len(model.graph.input),
            "outputs": len(model.graph.output), "shapes": shapes,
            "opsets": {item.domain or "ai.onnx": item.version for item in model.opset_import}}


def _keep_fixed_probability_output(model) -> None:
    """Drop auxiliary class-label outputs and fix the single-row tensor shape."""
    candidates = [
        output for output in model.graph.output
        if "prob" in output.name.lower() and output.type.HasField("tensor_type")
    ]
    if len(candidates) != 1:
        raise ValueError("tree ONNX export must produce one probability tensor")
    probability_output = candidates[0]
    dimensions = probability_output.type.tensor_type.shape.dim
    if len(dimensions) != 2 or (dimensions[-1].dim_value not in (0, 3)
                                and dimensions[-1].dim_param):
        raise ValueError("tree ONNX probability tensor must have shape [batch,3]")
    dimensions[0].ClearField("dim_param")
    dimensions[0].dim_value = 1
    dimensions[1].ClearField("dim_param")
    dimensions[1].dim_value = 3
    del model.graph.output[:]
    model.graph.output.append(probability_output)


def run_onnx_probabilities(path: str | Path, inputs: Sequence[Sequence[float]]) -> list[list[float]]:
    """Run one float-tensor ONNX input and return its 3-class probability tensor."""
    try:
        import numpy as np
        import onnxruntime as ort
    except ImportError as error:
        raise RuntimeError("ONNX inference requires `numpy` and `onnxruntime`") from error
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    if len(session.get_inputs()) != 1:
        raise ValueError("MQL5 candidate models must have exactly one input tensor")
    values = np.asarray(inputs, dtype=np.float32)
    if values.ndim not in (2, 3) or not np.isfinite(values).all():
        raise ValueError("ONNX inputs must be finite tabular or sequence tensors")
    input_info = session.get_inputs()[0]
    declared_batch = input_info.shape[0] if input_info.shape else None
    if isinstance(declared_batch, int) and declared_batch > 0:
        if len(values) % declared_batch:
            raise ValueError("ONNX input row count must be divisible by the fixed batch size")
        batch_size = declared_batch
    else:
        batch_size = len(values)
    rows = []
    for offset in range(0, len(values), batch_size):
        raw_outputs = session.run(None, {input_info.name: values[offset:offset + batch_size]})
        candidates = []
        for output in raw_outputs:
            array = np.asarray(output)
            if array.ndim == 2 and array.shape[-1] == 3:
                candidates.append(array)
            elif array.ndim == 3 and array.shape[-1] == 3:
                candidates.append(array[:, -1, :])
        if len(candidates) != 1:
            raise ValueError("ONNX model must return exactly one [batch,3] probability tensor")
        rows.extend(candidates[0].astype(float).tolist())
    result = np.asarray(rows, dtype=float)
    if not np.isfinite(result).all() or (result < 0).any():
        raise ValueError("ONNX model returned invalid probabilities")
    totals = result.sum(axis=1)
    if (totals <= 0).any():
        raise ValueError("ONNX model returned an empty probability distribution")
    result = result / totals[:, None]
    return result.tolist()


def export_tree_model(model, family: str, feature_count: int, path: str | Path) -> dict[str, object]:
    """Export one trained booster, then reject formats MQL5 cannot consume."""
    try:
        from onnxmltools.convert.common.data_types import FloatTensorType
        import onnx
    except ImportError as error:
        raise RuntimeError("tree export requires `onnx` and `onnxmltools`") from error
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    initial_types = [("features", FloatTensorType([1, feature_count]))]
    if family == "xgboost":
        import onnxmltools
        converted = onnxmltools.convert_xgboost(model.get_booster(), initial_types=initial_types,
                                                target_opset=15)
        _keep_fixed_probability_output(converted)
        onnx.save_model(converted, str(target))
    elif family == "lightgbm":
        import onnxmltools
        converted = onnxmltools.convert_lightgbm(model.booster_, initial_types=initial_types,
                                                 target_opset=15, zipmap=False)
        _keep_fixed_probability_output(converted)
        onnx.save_model(converted, str(target))
    elif family == "catboost":
        model.save_model(str(target), format="onnx", export_parameters={
            "onnx_graph_name": "EURUSD_H1_ML",
            "onnx_domain": "ai.catboost",
            "onnx_model_version": 1,
            "onnx_doc_string": "Research candidate; numeric features only",
        })
    else:
        raise ValueError(f"unsupported tree model family {family!r}")
    return validate_mql_tensor_model(target)


def export_torch_tensor_model(
    model,
    sample_input,
    path: str | Path,
    input_name: str = "features",
) -> dict[str, object]:
    """Export a tensor-in/tensor-out PyTorch module and enforce MQL shapes."""
    try:
        import torch
    except ImportError as error:
        raise RuntimeError("PyTorch model export requires `torch`") from error
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    model.eval()

    class ProbabilityModel(torch.nn.Module):
        def __init__(self, source):
            super().__init__()
            self.source = source

        def forward(self, features):
            logits = self.source(features)
            return torch.softmax(logits, dim=-1)

    torch.onnx.export(
        ProbabilityModel(model), sample_input, str(target), export_params=True, opset_version=15,
        do_constant_folding=True, input_names=[input_name], output_names=["probabilities"],
        dynamo=False,
    )
    return validate_mql_tensor_model(target)
