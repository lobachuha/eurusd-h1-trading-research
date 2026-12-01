"""Standard-library walk-forward ARMA(1,1) signal-filter research for EURUSD H1.

The backtest is an OHLC screening simulation. It is not a substitute for the
MetaTrader Strategy Tester: source bars do not contain tick paths or 100 ms
execution timing.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Optional, Sequence


DEFAULT_DATA = Path(__file__).parent / "reports" / "eurusd_h1_2022_2025.json"
DEFAULT_REPORT = Path(__file__).parent / "reports" / "arima_filter_research.json"
DEFAULT_FORECASTS = Path(__file__).parent / "reports" / "arima_filter_forecasts.csv"
WINDOW = 1000
COMMISSION_PER_LOT = 7.0
RISK_PERCENT = 0.5
INITIAL_EQUITY = 10_000.0
POINT = 0.00001
LOT_SIZE = 100_000.0
LOT_STEP = 0.01


@dataclass(frozen=True)
class Bar:
    time: dt.datetime
    open: float
    high: float
    low: float
    close: float
    spread: float


@dataclass
class ArmaFit:
    mean: float
    scale: float
    phi: float
    theta: float
    last_y: float
    last_error: float
    converged: bool
    observations: int

    def forecast(self) -> Optional[float]:
        if not self.converged or self.scale <= 0.0:
            return None
        normalized = self.phi * self.last_y + self.theta * self.last_error
        value = self.mean + self.scale * normalized
        return value if math.isfinite(value) else None

    def refresh(self, values: Sequence[float]) -> bool:
        if not self.converged or self.scale <= 0.0 or not values:
            return False
        previous_y = 0.0
        previous_error = 0.0
        for value in values:
            normalized = (value - self.mean) / self.scale
            if not math.isfinite(normalized):
                return False
            error = normalized - self.phi * previous_y - self.theta * previous_error
            previous_y, previous_error = normalized, error
        self.last_y, self.last_error = previous_y, previous_error
        return math.isfinite(previous_error)


@dataclass(frozen=True)
class Forecast:
    training_last_time: str
    forecast_time: str
    value: Optional[float]
    phi: Optional[float]
    theta: Optional[float]
    observations: int
    status: str


@dataclass
class Position:
    direction: int
    branch: str
    entry_time: dt.datetime
    entry_price: float
    stop: float
    target: Optional[float]
    volume: float
    entry_index: int


def load_bars(path: Path | str) -> list[Bar]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("history") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("history must be a non-empty array")
    bars: list[Bar] = []
    previous: Optional[dt.datetime] = None
    for index, row in enumerate(rows):
        try:
            timestamp = dt.datetime.fromisoformat(row["time"])
            values = [float(row[name]) for name in ("open", "high", "low", "close")]
            spread = float(row.get("spread", 0) or 0)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid bar at row {index}: {exc}") from exc
        if previous is not None and timestamp <= previous:
            raise ValueError(f"bars are not strictly chronological at row {index}")
        if any(not math.isfinite(value) for value in values + [spread]):
            raise ValueError(f"non-finite bar value at row {index}")
        open_, high, low, close = values
        if min(values) <= 0 or high < max(open_, close, low) or low > min(open_, close, high) or spread < 0:
            raise ValueError(f"invalid OHLC or spread at row {index}")
        bars.append(Bar(timestamp, open_, high, low, close, spread))
        previous = timestamp
    return bars


def log_returns(bars: Sequence[Bar]) -> list[tuple[str, float]]:
    result = []
    for previous, current in zip(bars, bars[1:]):
        value = math.log(current.close / previous.close)
        if not math.isfinite(value):
            raise ValueError(f"invalid return at {current.time.isoformat()}")
        result.append((current.time.isoformat(), value))
    return result


def _residual_sum(values: Sequence[float], phi: float, theta: float) -> float:
    previous_error = 0.0
    total = 0.0
    for index, value in enumerate(values):
        previous_value = values[index - 1] if index else 0.0
        error = value - phi * previous_value - theta * previous_error
        total += error * error
        previous_error = error
    return total


def fit_arma11(values: Sequence[float]) -> ArmaFit:
    """Fit ARMA(1,1) by bounded conditional least squares without dependencies."""
    if len(values) < 24 or any(not math.isfinite(value) for value in values):
        return ArmaFit(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False, len(values))
    mean = sum(values) / len(values)
    scale = math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))
    if not math.isfinite(scale) or scale < 1e-14:
        return ArmaFit(mean, 0.0, 0.0, 0.0, 0.0, 0.0, False, len(values))
    normalized = [(value - mean) / scale for value in values]

    best_phi, best_theta, best_score = 0.0, 0.0, _residual_sum(normalized, 0.0, 0.0)
    # A deterministic coordinate search is sufficient for this fixed small model.
    for initial_phi, initial_theta in ((0.0, 0.0), (0.5, 0.25), (-0.5, 0.25), (0.25, -0.5)):
        phi, theta = initial_phi, initial_theta
        score = _residual_sum(normalized, phi, theta)
        step = 0.25
        while step >= 0.0002:
            improved = True
            while improved:
                improved = False
                for dphi, dtheta in ((step, 0), (-step, 0), (0, step), (0, -step),
                                     (step, step), (step, -step), (-step, step), (-step, -step)):
                    candidate_phi = max(-0.98, min(0.98, phi + dphi))
                    candidate_theta = max(-0.98, min(0.98, theta + dtheta))
                    candidate_score = _residual_sum(normalized, candidate_phi, candidate_theta)
                    if candidate_score + 1e-12 < score:
                        phi, theta, score = candidate_phi, candidate_theta, candidate_score
                        improved = True
            step *= 0.5
        if score < best_score:
            best_phi, best_theta, best_score = phi, theta, score

    residuals = []
    previous_error = 0.0
    for index, value in enumerate(normalized):
        previous_value = normalized[index - 1] if index else 0.0
        previous_error = value - best_phi * previous_value - best_theta * previous_error
        residuals.append(previous_error)
    finite = math.isfinite(best_score) and all(math.isfinite(v) for v in residuals)
    converged = finite and best_score < len(values) * 4.0 and abs(best_phi) < 0.979 and abs(best_theta) < 0.979
    return ArmaFit(mean, scale, best_phi, best_theta, normalized[-1], residuals[-1], converged, len(values))


def walk_forward_forecasts(returns: Sequence[tuple[str, float]], window: int = WINDOW) -> dict[str, Forecast]:
    if window < 24:
        raise ValueError("window must be at least 24 observations")
    forecasts: dict[str, Forecast] = {}
    model: Optional[ArmaFit] = None
    fitted_week: Optional[tuple[int, int]] = None
    for index, (time_text, value) in enumerate(returns):
        if index + 1 < window or index + 1 >= len(returns):
            continue
        current_time = dt.datetime.fromisoformat(time_text)
        week = current_time.isocalendar()[:2]
        if model is None or fitted_week != week:
            start = index + 1 - window
            model = fit_arma11([item[1] for item in returns[start:index + 1]])
            fitted_week = week
        elif model is not None:
            start = index + 1 - window
            if not model.refresh([item[1] for item in returns[start:index + 1]]):
                model.converged = False

        target_time, _ = returns[index + 1]
        forecast = model.forecast() if model else None
        status = "ok" if forecast is not None else "fit_failed"
        forecasts[target_time] = Forecast(
            training_last_time=time_text,
            forecast_time=target_time,
            value=forecast,
            phi=model.phi if model and model.converged else None,
            theta=model.theta if model and model.converged else None,
            observations=window,
            status=status,
        )
    return forecasts


def filter_allows(direction: int, forecast: Optional[float], cost_threshold: float) -> bool:
    if direction not in (-1, 1) or forecast is None or not math.isfinite(forecast):
        return False
    if not math.isfinite(cost_threshold) or cost_threshold < 0:
        return False
    return direction * forecast > cost_threshold


def _ema(values: Sequence[float], period: int) -> list[Optional[float]]:
    output: list[Optional[float]] = [None] * len(values)
    if len(values) < period:
        return output
    current = sum(values[:period]) / period
    output[period - 1] = current
    alpha = 2.0 / (period + 1.0)
    for index in range(period, len(values)):
        current = alpha * values[index] + (1.0 - alpha) * current
        output[index] = current
    return output


def _rsi(values: Sequence[float], period: int) -> list[Optional[float]]:
    output: list[Optional[float]] = [None] * len(values)
    if len(values) <= period:
        return output
    gains = [max(values[i] - values[i - 1], 0.0) for i in range(1, period + 1)]
    losses = [max(values[i - 1] - values[i], 0.0) for i in range(1, period + 1)]
    avg_gain, avg_loss = sum(gains) / period, sum(losses) / period
    output[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    for index in range(period + 1, len(values)):
        gain = max(values[index] - values[index - 1], 0.0)
        loss = max(values[index - 1] - values[index], 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        output[index] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return output


def _bands(values: Sequence[float], period: int, deviation: float = 2.0):
    middle: list[Optional[float]] = [None] * len(values)
    upper: list[Optional[float]] = [None] * len(values)
    lower: list[Optional[float]] = [None] * len(values)
    for index in range(period - 1, len(values)):
        window = values[index - period + 1:index + 1]
        mean = sum(window) / period
        sd = math.sqrt(sum((value - mean) ** 2 for value in window) / period)
        middle[index], upper[index], lower[index] = mean, mean + deviation * sd, mean - deviation * sd
    return middle, upper, lower


def _atr_adx(bars: Sequence[Bar], period: int = 14):
    n = len(bars)
    atr: list[Optional[float]] = [None] * n
    adx: list[Optional[float]] = [None] * n
    plus_di: list[Optional[float]] = [None] * n
    minus_di: list[Optional[float]] = [None] * n
    tr = [0.0] * n
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        up, down = bars[i].high - bars[i - 1].high, bars[i - 1].low - bars[i].low
        plus_dm[i] = up if up > down and up > 0 else 0.0
        minus_dm[i] = down if down > up and down > 0 else 0.0
        tr[i] = max(bars[i].high - bars[i].low,
                    abs(bars[i].high - bars[i - 1].close),
                    abs(bars[i].low - bars[i - 1].close))
    if n <= period * 2:
        return atr, adx, plus_di, minus_di
    sm_tr = sum(tr[1:period + 1])
    sm_plus, sm_minus = sum(plus_dm[1:period + 1]), sum(minus_dm[1:period + 1])
    dx_values: list[tuple[int, float]] = []
    for i in range(period, n):
        if i > period:
            sm_tr = sm_tr - sm_tr / period + tr[i]
            sm_plus = sm_plus - sm_plus / period + plus_dm[i]
            sm_minus = sm_minus - sm_minus / period + minus_dm[i]
        atr[i] = sm_tr / period
        pdi = 100.0 * sm_plus / sm_tr if sm_tr else 0.0
        mdi = 100.0 * sm_minus / sm_tr if sm_tr else 0.0
        plus_di[i], minus_di[i] = pdi, mdi
        denom = pdi + mdi
        if denom:
            dx_values.append((i, 100.0 * abs(pdi - mdi) / denom))
    if len(dx_values) < period:
        return atr, adx, plus_di, minus_di
    seed = dx_values[:period]
    current = sum(value for _, value in seed) / period
    adx[seed[-1][0]] = current
    for index, value in dx_values[period:]:
        current = (current * (period - 1) + value) / period
        adx[index] = current
    return atr, adx, plus_di, minus_di


def make_signals(bars: Sequence[Bar]) -> tuple[list[int], list[str]]:
    close = [bar.close for bar in bars]
    ema = _ema(close, 200)
    fast, slow = _ema(close, 12), _ema(close, 26)
    macd = [None if fast[i] is None or slow[i] is None else fast[i] - slow[i] for i in range(len(bars))]
    macd_values = [0.0 if value is None else value for value in macd]
    signal_line = _ema(macd_values, 9)
    middle, upper, lower = _bands(close, 20)
    rsi = _rsi(close, 14)
    atr, adx, plus_di, minus_di = _atr_adx(bars)
    directions = [0] * len(bars)
    branches = [""] * len(bars)
    for i in range(2, len(bars)):
        j, k = i - 1, i - 2
        needed = (ema[j], adx[j], plus_di[j], minus_di[j], macd[j], macd[k],
                  signal_line[j], signal_line[k], middle[j], middle[k], upper[j],
                  upper[k], lower[j], lower[k], rsi[k], atr[j])
        if any(value is None for value in needed):
            continue
        if adx[j] > 25.0:
            cross_up = macd[j] > signal_line[j] and macd[k] <= signal_line[k]
            cross_down = macd[j] < signal_line[j] and macd[k] >= signal_line[k]
            if close[j] > ema[j] and plus_di[j] > minus_di[j] and cross_up:
                directions[i], branches[i] = 1, "trend"
            elif close[j] < ema[j] and minus_di[j] > plus_di[j] and cross_down:
                directions[i], branches[i] = -1, "trend"
        elif adx[j] < 20.0:
            histogram_now = macd[j] - signal_line[j]
            histogram_prev = macd[k] - signal_line[k]
            inside = lower[j] <= close[j] <= upper[j]
            if close[k] < lower[k] and rsi[k] < 30.0 and inside and histogram_now > histogram_prev:
                directions[i], branches[i] = 1, "range"
            elif close[k] > upper[k] and rsi[k] > 70.0 and inside and histogram_now < histogram_prev:
                directions[i], branches[i] = -1, "range"
    return directions, branches


def _close_position(position: Position, bar: Bar, index: int, exit_price: float,
                    equity: float, commission: float = COMMISSION_PER_LOT) -> dict:
    profit = (exit_price - position.entry_price) * LOT_SIZE * position.volume * position.direction
    commission_cost = commission * position.volume
    net = profit - commission_cost
    return {"opened": position.entry_time.isoformat(), "closed": bar.time.isoformat(),
            "direction": position.direction, "branch": position.branch, "volume": position.volume,
            "gross_usd": profit, "commission_usd": commission_cost, "net_usd": net,
            "equity_before_close": equity, "exit_index": index}


def _year_metrics(trades: Sequence[dict], initial: float) -> dict:
    net = sum(trade["net_usd"] for trade in trades)
    gross_profit = sum(max(0.0, trade["net_usd"]) for trade in trades)
    gross_loss = sum(min(0.0, trade["net_usd"]) for trade in trades)
    equity = peak = initial
    max_dd = 0.0
    for trade in trades:
        equity += trade["net_usd"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return {"trades": len(trades), "net_profit_after_commission_usd": round(net, 2),
            "gross_profit_before_commission_usd": round(sum(t["gross_usd"] for t in trades), 2),
            "estimated_commission_usd": round(sum(t["commission_usd"] for t in trades), 2),
            "profit_factor": round(gross_profit / abs(gross_loss), 4) if gross_loss < 0 else (None if not trades else "INF"),
            "closed_trade_drawdown_percent": round(100.0 * max_dd / initial, 4),
            "net_by_year_usd": round(net, 2)}


def simulate_year(bars: Sequence[Bar], directions: Sequence[int], branches: Sequence[str],
                  forecasts: dict[str, Forecast], year: int, variant: str,
                  initial_equity: float = INITIAL_EQUITY) -> tuple[dict, list[dict]]:
    start = dt.datetime(year, 1, 1)
    end = dt.datetime(year + 1, 1, 1)
    closes = [bar.close for bar in bars]
    atr, _, _, _ = _atr_adx(bars)
    middle, _, _ = _bands(closes, 20)
    equity = initial_equity
    position: Optional[Position] = None
    trades: list[dict] = []
    for i, bar in enumerate(bars):
        if not (start <= bar.time < end):
            continue
        previous = bars[i - 1] if i else None
        if position is not None and previous is not None:
            # Resolve protective exits on the completed prior bar before a close-based range exit.
            hit_stop = (previous.low <= position.stop if position.direction > 0
                        else previous.high + previous.spread * POINT >= position.stop)
            hit_target = (position.target is not None and
                          (previous.high >= position.target if position.direction > 0
                           else previous.low + previous.spread * POINT <= position.target))
            exit_price = None
            if hit_stop:
                exit_price = min(previous.open, position.stop) if position.direction > 0 else max(previous.open + previous.spread * POINT, position.stop)
            elif hit_target:
                exit_price = position.target
            if exit_price is not None:
                trade = _close_position(position, previous, i - 1, exit_price, equity)
                trades.append(trade)
                equity += trade["net_usd"]
                position = None
            elif position.branch == "range" and middle[i - 1] is not None:
                crossed = (position.direction > 0 and previous.close >= middle[i - 1]) or (position.direction < 0 and previous.close <= middle[i - 1])
                if crossed:
                    exit_price = (bar.open if position.direction > 0 else bar.open + bar.spread * POINT)
                    trade = _close_position(position, bar, i, exit_price, equity)
                    trades.append(trade)
                    equity += trade["net_usd"]
                    position = None

        if position is not None or directions[i] == 0:
            continue
        direction = directions[i]
        if variant == "arima":
            forecast = forecasts.get(bar.time.isoformat())
            prediction = forecast.value if forecast else None
            forecast_cost = (bar.spread * POINT + COMMISSION_PER_LOT / LOT_SIZE) / bar.open
            if not filter_allows(direction, prediction, forecast_cost):
                continue
        elif variant == "zero":
            if not filter_allows(direction, 0.0, 0.0):
                continue
        elif variant != "baseline":
            raise ValueError(f"unknown variant: {variant}")
        signal_atr = atr[i - 1] if i else None
        if signal_atr is None or signal_atr <= 0:
            continue
        spread = bar.spread * POINT
        entry = bar.open + (spread if direction > 0 else 0.0)
        distance = 1.5 * signal_atr
        loss_per_lot = distance * LOT_SIZE + COMMISSION_PER_LOT
        budget = equity * RISK_PERCENT / 100.0
        volume = math.floor((budget / loss_per_lot) / LOT_STEP) * LOT_STEP
        if volume < LOT_STEP:
            continue
        stop = entry - distance if direction > 0 else entry + distance
        target = entry + 2.0 * distance if direction > 0 else entry - 2.0 * distance
        position = Position(direction, branches[i], bar.time, entry, stop,
                            target if branches[i] == "trend" else None, volume, i)

    if position is not None:
        last = next((bar for bar in reversed(bars) if start <= bar.time < end), None)
        if last:
            exit_price = last.close if position.direction > 0 else last.close + last.spread * POINT
            trade = _close_position(position, last, len(bars) - 1, exit_price, equity)
            trades.append(trade)
    return _year_metrics(trades, initial_equity), trades


def _write_forecasts(path: Path, forecasts: dict[str, Forecast]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("forecast_time", "training_last_time", "forecast_log_return",
                         "phi", "theta", "observations", "status"))
        for item in forecasts.values():
            writer.writerow((item.forecast_time, item.training_last_time,
                             "" if item.value is None else f"{item.value:.12g}",
                             "" if item.phi is None else f"{item.phi:.8g}",
                             "" if item.theta is None else f"{item.theta:.8g}",
                             item.observations, item.status))


def run_research(data_path: Path | str = DEFAULT_DATA,
                 report_path: Path | str = DEFAULT_REPORT,
                 forecasts_path: Path | str = DEFAULT_FORECASTS,
                 window: int = WINDOW) -> dict:
    bars = load_bars(data_path)
    returns = log_returns(bars)
    forecasts = walk_forward_forecasts(returns, window)
    _write_forecasts(Path(forecasts_path), forecasts)
    directions, branches = make_signals(bars)
    yearly = {variant: {} for variant in ("baseline", "arima", "zero")}
    all_trades = {variant: [] for variant in yearly}
    for year in (2023, 2024, 2025):
        for variant in yearly:
            metrics, trades = simulate_year(bars, directions, branches, forecasts,
                                            year, variant)
            yearly[variant][str(year)] = metrics
            all_trades[variant].extend(trades)
    pooled = {}
    for variant, trades in all_trades.items():
        m = _year_metrics(trades, INITIAL_EQUITY * 3)
        m["profitable_years"] = sum(yearly[variant][str(year)]["net_profit_after_commission_usd"] > 0
                                    for year in (2023, 2024, 2025))
        pooled[variant] = m
    arima_years = [yearly["arima"][str(year)] for year in (2023, 2024, 2025)]
    gate = (pooled["arima"]["net_profit_after_commission_usd"] > 0 and
            isinstance(pooled["arima"]["profit_factor"], (float, int)) and
            pooled["arima"]["profit_factor"] > 1.0 and
            all(item["closed_trade_drawdown_percent"] <= 10.0 for item in arima_years) and
            pooled["arima"]["profitable_years"] >= 2)
    timestamp_gaps = sum(1 for left, right in zip(bars, bars[1:])
                         if (right.time - left.time).total_seconds() > 3600)
    failed_refit_weeks = {
        dt.datetime.fromisoformat(item.training_last_time).isocalendar()[:2]
        for item in forecasts.values() if item.status != "ok"
    }
    result = {
        "study": "EURUSD H1 ARMA(1,1) signal-filter screening",
        "source": str(data_path),
        "data": {"bars": len(bars), "first": bars[0].time.isoformat(),
                 "last": bars[-1].time.isoformat(), "gaps_over_one_hour": timestamp_gaps,
                 "model": "ARMA(1,1) on log returns; conditional least squares",
                 "estimation_window_returns": window, "refit": "first observed bar of each ISO week",
                 "commission_round_turn_usd_per_lot": COMMISSION_PER_LOT,
                 "risk_percent": RISK_PERCENT, "initial_equity_usd_per_year": INITIAL_EQUITY,
                 "execution_model": "H1 OHLC screening; no 100 ms delay or tick path; no swap"},
        "forecasts": {"count": len(forecasts),
                      "unavailable_forecasts": sum(forecast.status != "ok" for forecast in forecasts.values()),
                      "failed_weekly_refits": len(failed_refit_weeks),
                      "csv": str(forecasts_path)},
        "metrics_by_variant_and_year": yearly,
        "pooled_metrics_by_variant": pooled,
        "development_gate": {"criteria": "net>0; PF>1; closed-trade DD<=10% each year; positive in >=2 years",
                             "arima_pass": bool(gate),
                             "mt5_followup_authorized_by_gate": bool(gate)},
        "limitations": ["OHLC screening is not a tick-accurate MetaTrader backtest.",
                        "The 100 ms execution delay and swap are unavailable in source data.",
                        "Closed-trade drawdown differs from Strategy Tester equity drawdown.",
                        "The 2026 period was not loaded or evaluated."],
    }
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--forecasts", type=Path, default=DEFAULT_FORECASTS)
    parser.add_argument("--window", type=int, default=WINDOW)
    args = parser.parse_args()
    result = run_research(args.data, args.report, args.forecasts, args.window)
    print(json.dumps({"pooled_metrics": result["pooled_metrics_by_variant"],
                      "gate": result["development_gate"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
