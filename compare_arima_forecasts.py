"""Compare Python walk-forward forecasts with ARIMA_FORECAST MetaTrader log rows."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
from pathlib import Path


LOG_PATTERN = re.compile(
    r"ARIMA_FORECAST time=(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}) "
    r"training_last=(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}) "
    r"n=(\d+) phi=([^ ]+) theta=([^ ]+) value=([^\s]+)"
)


def _key(value: str) -> str:
    if "." in value[:10]:
        parsed = dt.datetime.strptime(value, "%Y.%m.%d %H:%M")
    else:
        parsed = dt.datetime.fromisoformat(value.replace(" ", "T"))
    return parsed.strftime("%Y-%m-%dT%H:%M")


def compare_files(reference_csv: Path | str, tester_log: Path | str,
                  tolerance: float = 1e-9) -> dict:
    if tolerance < 0 or not math.isfinite(tolerance):
        raise ValueError("tolerance must be a finite non-negative number")
    with Path(reference_csv).open(newline="", encoding="utf-8") as handle:
        reference = { _key(row["forecast_time"]): row
                      for row in csv.DictReader(handle) if row["status"] == "ok" }
    actual = {}
    for line in Path(tester_log).read_text(encoding="utf-8", errors="replace").splitlines():
        match = LOG_PATTERN.search(line)
        if not match:
            continue
        time_text, training_text, count, phi, theta, value = match.groups()
        key = _key(time_text)
        actual[key] = {"training_last_time": _key(training_text), "observations": int(count),
                       "phi": float(phi), "theta": float(theta), "value": float(value)}
    common = sorted(reference.keys() & actual.keys())
    errors = []
    context_mismatches = 0
    for key in common:
        row, item = reference[key], actual[key]
        error = abs(float(row["forecast_log_return"]) - item["value"])
        errors.append(error)
        if (_key(row["training_last_time"]) != item["training_last_time"] or
                int(row["observations"]) != item["observations"] or
                abs(float(row["phi"]) - item["phi"]) > tolerance or
                abs(float(row["theta"]) - item["theta"]) > tolerance):
            context_mismatches += 1
    max_error = max(errors, default=None)
    passed = bool(common) and context_mismatches == 0 and max_error is not None and max_error <= tolerance
    return {"reference_forecasts": len(reference), "tester_forecasts": len(actual),
            "matched": len(common), "missing_in_tester": len(reference.keys() - actual.keys()),
            "missing_in_reference": len(actual.keys() - reference.keys()),
            "context_mismatches": context_mismatches, "max_abs_error": max_error,
            "tolerance": tolerance, "passed": passed}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_csv", type=Path)
    parser.add_argument("tester_log", type=Path)
    parser.add_argument("--tolerance", type=float, default=1e-9)
    args = parser.parse_args()
    result = compare_files(args.reference_csv, args.tester_log, args.tolerance)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
