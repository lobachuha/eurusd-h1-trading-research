#!/usr/bin/env python3
"""Build conservative, point-in-time CFTC Euro FX positioning features.

The CFTC's report date is the Tuesday position snapshot, not publication time.
This script delays each row until the following Thursday (9 calendar days after
the snapshot) to stay beyond the normal Friday release and the one-to-two-day
holiday delays described by CFTC. This deliberately sacrifices freshness.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
from pathlib import Path


SOURCE_FIELDS = (
    "open_interest_all",
    "lev_money_positions_long",
    "lev_money_positions_short",
    "dealer_positions_long_all",
    "dealer_positions_short_all",
    "asset_mgr_positions_long",
    "asset_mgr_positions_short",
)


def prepare(input_path: Path, output_path: Path) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    previous_report_date = None
    previous_open_interest = None
    records = []
    with input_path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        for line, row in enumerate(reader, start=2):
            try:
                if row["cftc_contract_market_code"] != "099741":
                    raise ValueError("unexpected contract market code")
                report_date = dt.datetime.fromisoformat(
                    row["report_date_as_yyyy_mm_dd"].replace("Z", "+00:00")
                ).date()
                if previous_report_date is not None and report_date <= previous_report_date:
                    raise ValueError("report dates must be unique and increasing")
                values = {name: float(row[name]) for name in SOURCE_FIELDS}
                if any(not math.isfinite(value) or value < 0 for value in values.values()):
                    raise ValueError("position values must be finite and non-negative")
                open_interest = values["open_interest_all"]
                if open_interest <= 0:
                    raise ValueError("open interest must be positive")
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"{input_path}:{line}: invalid CFTC row: {error}") from error

            available_date = report_date + dt.timedelta(days=9)
            records.append({
                "available_at": dt.datetime.combine(available_date, dt.time()).isoformat(),
                "leveraged_net_pct_oi": (
                    values["lev_money_positions_long"] - values["lev_money_positions_short"]
                ) / open_interest,
                "dealer_net_pct_oi": (
                    values["dealer_positions_long_all"] - values["dealer_positions_short_all"]
                ) / open_interest,
                "asset_manager_net_pct_oi": (
                    values["asset_mgr_positions_long"] - values["asset_mgr_positions_short"]
                ) / open_interest,
                "open_interest_contracts": open_interest,
                "open_interest_change_pct": (
                    0.0 if previous_open_interest is None else
                    open_interest / previous_open_interest - 1.0
                ),
            })
            previous_report_date = report_date
            previous_open_interest = open_interest

    if not records:
        raise ValueError(f"{input_path}: no CFTC rows")
    with output_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?",
                        default=Path("data/raw/cftc_tff_eurofx.csv"))
    parser.add_argument("output", type=Path, nargs="?",
                        default=Path("data/derived/cftc_eurofx_sentiment.csv"))
    args = parser.parse_args()
    count = prepare(args.input, args.output)
    print(f"wrote {count} weekly observations to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
