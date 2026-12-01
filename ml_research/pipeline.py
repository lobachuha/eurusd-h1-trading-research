"""Standard-library data validation, feature generation, and label creation.

All timestamps in source feeds describe when a value became knowable, not just
the time period to which it applies.  Feed values are joined as-of the close of
each H1 bar so future releases cannot enter a sample.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence


class DataQualityError(ValueError):
    """Raised when input data cannot support a reproducible study."""


EXTERNAL_FEATURE_GROUPS = ("orderbook", "macro", "sentiment", "alternative")


@dataclass(frozen=True)
class Bar:
    time: dt.datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: float
    spread: float


@dataclass(frozen=True)
class FeatureFeed:
    name: str
    observations: Sequence[tuple[dt.datetime, Mapping[str, float]]]
    max_staleness: dt.timedelta | None = None

    def __post_init__(self) -> None:
        if not self.name or not self.name.replace("_", "").isalnum():
            raise DataQualityError(f"invalid feature group name: {self.name!r}")
        if not self.observations:
            raise DataQualityError(f"{self.name}: feed has no observations")
        previous = None
        expected_columns = set(self.observations[0][1])
        for timestamp, values in self.observations:
            if previous is not None and timestamp <= previous:
                raise DataQualityError(f"{self.name}: available_at must be unique and increasing")
            if not values:
                raise DataQualityError(f"{self.name}: observation has no numeric features")
            if set(values) != expected_columns:
                raise DataQualityError(f"{self.name}: feature columns must remain stable across observations")
            if any(not math.isfinite(value) for value in values.values()):
                raise DataQualityError(f"{self.name}: non-finite feature value")
            previous = timestamp

    @classmethod
    def from_csv(cls, name: str, path: str | Path,
                 max_staleness: dt.timedelta | None = None) -> "FeatureFeed":
        source = Path(path)
        observations: list[tuple[dt.datetime, dict[str, float]]] = []
        with source.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or "available_at" not in reader.fieldnames:
                raise DataQualityError(f"{source}: CSV must contain available_at")
            columns = [column for column in reader.fieldnames if column != "available_at"]
            if not columns:
                raise DataQualityError(f"{source}: CSV must contain numeric feature columns")
            bid_levels = {column.removeprefix("bid_volume_") for column in columns
                          if column.startswith("bid_volume_")}
            ask_levels = {column.removeprefix("ask_volume_") for column in columns
                          if column.startswith("ask_volume_")}
            if bid_levels != ask_levels:
                raise DataQualityError(f"{source}: bid_volume_N and ask_volume_N levels must be paired")
            for line, row in enumerate(reader, start=2):
                try:
                    timestamp = _parse_time(row["available_at"])
                    values = {column: float(row[column]) for column in columns if row[column] != ""}
                except (TypeError, ValueError, KeyError) as error:
                    raise DataQualityError(f"{source}:{line}: invalid timestamp or numeric value: {error}") from error
                if len(values) != len(columns):
                    raise DataQualityError(f"{source}:{line}: missing feature value")
                volume_columns = [column for column in columns if "volume" in column.lower()]
                if any(values[column] < 0 for column in volume_columns):
                    raise DataQualityError(f"{source}:{line}: volume features cannot be negative")
                if bid_levels:
                    levels = sorted(bid_levels, key=lambda level: int(level))
                    bid_total = sum(values[f"bid_volume_{level}"] for level in levels)
                    ask_total = sum(values[f"ask_volume_{level}"] for level in levels)
                    bid_top = values[f"bid_volume_{levels[0]}"]
                    ask_top = values[f"ask_volume_{levels[0]}"]
                    values["imbalance_top1"] = (bid_top - ask_top) / max(bid_top + ask_top, 1e-12)
                    values["imbalance_depth"] = (bid_total - ask_total) / max(bid_total + ask_total, 1e-12)
                observations.append((timestamp, values))
        return cls(name, observations, max_staleness)

    @property
    def feature_names(self) -> tuple[str, ...]:
        return tuple(self.observations[0][1])


def _parse_time(value: str | dt.datetime) -> dt.datetime:
    if isinstance(value, dt.datetime):
        parsed = value
    else:
        try:
            parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError) as error:
            raise DataQualityError(f"invalid ISO timestamp {value!r}") from error
    # Existing MT5 files are naive broker-server timestamps.  Do not silently
    # mix them with aware timestamps from external providers.
    return parsed


def _normalise_bars(source: str | Path | Sequence[Mapping[str, object]]) -> list[Bar]:
    if isinstance(source, (str, Path)):
        try:
            payload = json.loads(Path(source).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise DataQualityError(f"cannot read bar history: {error}") from error
        records = payload.get("history") if isinstance(payload, dict) else None
    else:
        records = source
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)) or not records:
        raise DataQualityError("history must be a non-empty array")

    result = []
    previous = None
    for index, row in enumerate(records):
        if isinstance(row, Bar):
            numbers = (row.open, row.high, row.low, row.close, row.tick_volume, row.spread)
            if any(not math.isfinite(number) for number in numbers):
                raise DataQualityError(f"bar {index}: non-finite market data")
            if min(row.open, row.high, row.low, row.close) <= 0 or row.tick_volume < 0 or row.spread < 0:
                raise DataQualityError(f"bar {index}: non-positive price or negative volume/spread")
            if row.high < max(row.open, row.close, row.low) or row.low > min(row.open, row.close, row.high):
                raise DataQualityError(f"bar {index}: invalid OHLC range")
            if previous is not None and row.time <= previous:
                raise DataQualityError(f"bar {index}: timestamps must be strictly increasing")
            result.append(row)
            previous = row.time
            continue
        if not isinstance(row, Mapping):
            raise DataQualityError(f"bar {index}: expected an object")
        try:
            timestamp = _parse_time(row["time"])
            open_, high, low, close = (float(row[key]) for key in ("open", "high", "low", "close"))
            volume = float(row.get("tick_volume", 0) or 0)
            spread = float(row.get("spread", 0) or 0)
        except (KeyError, TypeError, ValueError) as error:
            raise DataQualityError(f"bar {index}: invalid field: {error}") from error
        numbers = (open_, high, low, close, volume, spread)
        if any(not math.isfinite(number) for number in numbers):
            raise DataQualityError(f"bar {index}: non-finite market data")
        if min(open_, high, low, close) <= 0 or volume < 0 or spread < 0:
            raise DataQualityError(f"bar {index}: non-positive price or negative volume/spread")
        if high < max(open_, close, low) or low > min(open_, close, high):
            raise DataQualityError(f"bar {index}: invalid OHLC range")
        if previous is not None and timestamp <= previous:
            raise DataQualityError(f"bar {index}: timestamps must be strictly increasing")
        result.append(Bar(timestamp, open_, high, low, close, volume, spread))
        previous = timestamp
    return result


def load_bars(source: str | Path | Sequence[Mapping[str, object]]) -> list[Bar]:
    """Load and validate OHLC bars from the project's JSON history format."""
    return _normalise_bars(source)


def merge_feed_asof(feed: FeatureFeed, decision_time: str | dt.datetime) -> dict[str, float]:
    """Return the latest feed row available at or before decision_time."""
    decision = _parse_time(decision_time)
    timestamps = [item[0] for item in feed.observations]
    try:
        index = bisect_right(timestamps, decision) - 1
    except TypeError as error:
        raise DataQualityError(f"{feed.name}: feed and decision timestamps use different timezones") from error
    if index < 0:
        return {}
    if feed.max_staleness is not None and decision - timestamps[index] > feed.max_staleness:
        return {}
    return {f"{feed.name}.{name}": value for name, value in feed.observations[index][1].items()}


def _merge_feed_cursor(feed: FeatureFeed, decision: dt.datetime, cursor: int) -> tuple[dict[str, float], int]:
    try:
        while cursor < len(feed.observations) and feed.observations[cursor][0] <= decision:
            cursor += 1
    except TypeError as error:
        raise DataQualityError(f"{feed.name}: feed and decision timestamps use different timezones") from error
    index = cursor - 1
    if index < 0:
        return {}, cursor
    if feed.max_staleness is not None and decision - feed.observations[index][0] > feed.max_staleness:
        return {}, cursor
    return {f"{feed.name}.{name}": value for name, value in feed.observations[index][1].items()}, cursor


def _log_return(current: float, previous: float) -> float:
    return math.log(current / previous)


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _stdev(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = _mean(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / (len(values) - 1))


def _price_features(bars: Sequence[Bar], index: int) -> dict[str, float]:
    bar = bars[index]
    out = {
        "price.body_pct": (bar.close - bar.open) / bar.open,
        "price.range_pct": (bar.high - bar.low) / bar.close,
        "price.close_location": (bar.close - bar.low) / max(bar.high - bar.low, 1e-12),
        "price.spread_points": bar.spread,
        "price.log_return_1": 0.0,
        "price.tick_volume": bar.tick_volume,
    }
    # A compact, fixed-width intraday context block. Missing warmup lags are
    # zero-filled and accompanied by an explicit availability feature.
    for lag in range(24):
        position = index - lag
        prefix = f"lag_{lag:02d}"
        if position < 0:
            values = (0.0, 0.0, 0.0, 0.5, 0.0, 0.0)
        else:
            item = bars[position]
            previous_close = bars[position - 1].close if position else item.close
            values = (
                _log_return(item.close, previous_close),
                (item.high - item.low) / item.close,
                (item.close - item.open) / item.open,
                (item.close - item.low) / max(item.high - item.low, 1e-12),
                math.log1p(item.tick_volume),
                item.spread,
            )
        for name, value in zip(("log_return", "range_pct", "body_pct", "close_location",
                                "log_tick_volume", "spread_points"), values):
            out[f"price.{name}_{prefix}"] = value
        out[f"price.history_available_{prefix}"] = 1.0 if position >= 0 else 0.0
    for window in (1, 4, 12, 24, 72):
        out[f"price.log_return_{window}"] = (
            _log_return(bar.close, bars[index - window].close) if index >= window else 0.0
        )
    for window in (4, 12, 24, 72):
        start = max(0, index - window + 1)
        returns = [_log_return(bars[pos].close, bars[pos - 1].close)
                   for pos in range(max(1, start), index + 1)]
        out[f"price.realized_vol_{window}"] = _stdev(returns)
        recent = bars[start:index + 1]
        out[f"price.close_vs_mean_{window}"] = bar.close / _mean([item.close for item in recent]) - 1.0
        volumes = [item.tick_volume for item in recent]
        volume_sd = _stdev(volumes)
        out[f"price.volume_z_{window}"] = (bar.tick_volume - _mean(volumes)) / volume_sd if volume_sd else 0.0

    true_ranges = []
    for pos in range(max(0, index - 13), index + 1):
        previous_close = bars[pos - 1].close if pos else bars[pos].close
        true_ranges.append(max(
            bars[pos].high - bars[pos].low,
            abs(bars[pos].high - previous_close),
            abs(bars[pos].low - previous_close),
        ))
    out["price.atr_14_pct"] = _mean(true_ranges) / bar.close

    if index >= 14:
        changes = [bars[pos].close - bars[pos - 1].close for pos in range(index - 13, index + 1)]
        gains = sum(max(change, 0.0) for change in changes) / 14
        losses = sum(max(-change, 0.0) for change in changes) / 14
        out["price.rsi_14"] = 100.0 if losses == 0 else 100.0 - 100.0 / (1.0 + gains / losses)
    else:
        out["price.rsi_14"] = 50.0
    return out


def _target(current: Bar, future: Bar, commission_per_lot: float, lot_size: float,
            point_size: float, no_trade_bps: float) -> int:
    cost = current.spread * point_size + commission_per_lot / lot_size
    long_return = (future.close - current.close) / current.close - cost / current.close
    short_return = (current.close - future.close) / current.close - cost / current.close
    deadband = no_trade_bps / 10_000.0
    if long_return > deadband and long_return >= short_return:
        return 1
    if short_return > deadband and short_return > long_return:
        return -1
    return 0


def build_dataset(
    source: str | Path | Sequence[Mapping[str, object]],
    feeds: Sequence[FeatureFeed] = (),
    horizons: Sequence[int] = (1, 4, 12),
    commission_per_lot: float = 7.0,
    lot_size: float = 100_000.0,
    point_size: float = 0.00001,
    no_trade_bps: float = 0.0,
    require_groups: Sequence[str] = (),
    holdout_start: str | dt.datetime | None = "2026-01-01T00:00:00",
) -> list[dict[str, object]]:
    """Build as-of features and cost-adjusted directional labels.

    The optional external feed rows must use `available_at` timestamps.  If a
    required group is missing, the function fails rather than silently
    publishing price-only data as a multi-factor study.
    """
    bars = _normalise_bars(source)
    if not horizons or any(not isinstance(horizon, int) or horizon <= 0 for horizon in horizons):
        raise DataQualityError("horizons must be positive integers")
    costs = (commission_per_lot, lot_size, point_size, no_trade_bps)
    if any(not math.isfinite(value) for value in costs) or commission_per_lot < 0 or lot_size <= 0 or point_size <= 0 or no_trade_bps < 0:
        raise DataQualityError("invalid cost or label parameters")
    supplied = {feed.name for feed in feeds}
    duplicate_groups = [feed.name for index, feed in enumerate(feeds)
                        if feed.name in [other.name for other in feeds[:index]]]
    if duplicate_groups:
        raise DataQualityError("duplicate feature feeds: " + ", ".join(sorted(set(duplicate_groups))))
    absent = sorted(set(require_groups) - supplied)
    if absent:
        raise DataQualityError("required feature groups are missing: " + ", ".join(absent))

    max_horizon = max(horizons)
    cutoff = _parse_time(holdout_start) if holdout_start is not None else None
    rows = []
    feed_cursors = {feed.name: 0 for feed in feeds}
    tracked_groups = sorted(set(EXTERNAL_FEATURE_GROUPS) | supplied | set(require_groups))
    for index in range(len(bars) - max_horizon):
        bar = bars[index]
        decision_time = bar.time + dt.timedelta(hours=1)
        label_end = bars[index + max_horizon].time + dt.timedelta(hours=1)
        if cutoff is not None and (decision_time >= cutoff or label_end >= cutoff):
            continue
        row: dict[str, object] = {
            "decision_time": decision_time.isoformat(),
            **_price_features(bars, index),
        }
        for feed in feeds:
            row.update({f"{feed.name}.{name}": 0.0 for name in feed.feature_names})
            row[f"missing.{feed.name}"] = 1.0
        groups_seen = set()
        for feed in feeds:
            observed, feed_cursors[feed.name] = _merge_feed_cursor(
                feed, decision_time, feed_cursors[feed.name]
            )
            if observed:
                groups_seen.add(feed.name)
            row.update(observed)
            row[f"missing.{feed.name}"] = 0.0 if observed else 1.0
        # Missingness is explicit, including in the price-only feasibility
        # run. A dataset cannot quietly masquerade as a multi-factor study.
        for group in tracked_groups:
            row.setdefault(f"missing.{group}", 0.0 if group in groups_seen else 1.0)
        for horizon in horizons:
            future = bars[index + horizon]
            row[f"target_{horizon}"] = _target(
                bar, future, commission_per_lot, lot_size, point_size, no_trade_bps
            )
            row[f"label_end_time_{horizon}"] = (future.time + dt.timedelta(hours=1)).isoformat()
        rows.append(row)
    return rows


def make_walk_forward_splits(
    rows: Sequence[Mapping[str, object]],
    horizons: Sequence[int] = (1, 4, 12),
    years: Sequence[int] = (2023, 2024, 2025),
    holdout_year: int = 2026,
) -> list[dict[str, object]]:
    """Create expanding-window splits and purge overlapping label intervals."""
    if not rows:
        raise DataQualityError("cannot split an empty dataset")
    if any(_parse_time(str(rows[i]["decision_time"])) >= _parse_time(str(rows[i + 1]["decision_time"]))
           for i in range(len(rows) - 1)):
        raise DataQualityError("dataset decision_time values must be strictly increasing")
    purge_bars = max(horizons)
    parsed = [_parse_time(str(row["decision_time"])) for row in rows]
    splits = []
    for year in years:
        if year == holdout_year:
            raise DataQualityError("holdout year cannot be included in development walk-forward splits")
        val_start = next((i for i, timestamp in enumerate(parsed) if timestamp.year == year), None)
        val_end = next((i for i in range(len(parsed) - 1, -1, -1) if parsed[i].year == year), None)
        if val_start is None or val_end is None:
            continue
        train_end = max(0, val_start - purge_bars)
        train = [row for index, row in enumerate(rows[:train_end]) if parsed[index].year < year]
        validation = list(rows[val_start:val_end + 1])
        if train and validation:
            splits.append({"year": year, "train": train, "validation": validation, "purge_bars": purge_bars})

    return splits
