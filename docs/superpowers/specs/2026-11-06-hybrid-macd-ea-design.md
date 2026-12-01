# Hybrid MACD EA Design

## Intent

Build a MetaTrader 5 Expert Advisor that combines multiple indicators, exposes their key parameters, and can be compiled and evaluated on historical data. The current `HybridExperiment` is tester-only and has not shown a stable edge: the range version lost money in 2024 and the trend and combined versions lost money in 2025. The new EA is a research candidate; passing software and tester checks does not establish future profitability.

## Goals

- Implement mutually exclusive trend and range regimes using closed H1 bars.
- Use EMA, ADX directional lines, MACD, Bollinger Bands, RSI, and ATR in explicit rules.
- Expose indicator periods and thresholds as EA inputs; test a small, predeclared parameter family rather than unconstrained optimization.
- Size positions from an equity risk budget and include a configurable round-turn commission estimate.
- Produce reproducible MT5 backtests, trade reports, and documented tick-data quality.
- Keep the EA Strategy Tester-only by default.

## Non-goals

- No real-account deployment, trade copying, Martingale, grid, or averaging down.
- No claim of profitability or production readiness from historical results.
- No automatic parameter selection from the holdout period.
- No news, session, or multi-symbol filters in the first version.

## Approaches considered

1. **Hybrid regime system (chosen as the working default).** Preserve the project's two-regime idea, use MACD for directional confirmation, and add `+DI`/`-DI` to ADX. This best matches the user's request to combine indicators and the existing code structure; its main cost is more rules to validate.
2. **Trend-only MACD system.** Simpler to reason about, but discards the requested range logic and existing research on Bollinger reversion.
3. **Broad score or parameter optimizer.** Flexible, but it would be especially prone to overfitting because 2023–2025 have already been examined.

The user selected approach 1: a hybrid regime system using MACD with EMA/ADX for trend entries and Bollinger Bands with MACD for range entries.

## Signal rules

Evaluate once per new H1 bar, using only completed bars. Use shift 1 for the latest completed bar and shift 2 for its predecessor.

### Regime

- Trend: ADX(14) on shift 1 is above 25.
- Range: ADX(14) on shift 1 is below 20.
- ADX from 20 through 25: do not open a trade.
- Trend direction requires `+DI > -DI` for buys and `-DI > +DI` for sells.

### Trend entries

- Buy only when close(1) is above EMA(200), `+DI(1) > -DI(1)`, and MACD(12,26,9) main crosses above signal between shifts 2 and 1.
- Sell with the mirrored conditions below EMA(200).

### Range entries

- Buy when ADX(1) is below 20, close(2) is below the lower Bollinger(20,2) band on shift 2, RSI(14,2) is below 30, close(1) returns inside the current bands, and MACD histogram rises from shift 2 to shift 1.
- Sell with the mirrored upper-band, RSI above 70, and falling-histogram conditions.

All thresholds and indicator periods above are inputs with these values as defaults. A trade is considered only when no position for this EA is open on the symbol.

## Risk and exits

- Initial stop: 1.5 ATR(14) from the executable quote at entry, rounded to the symbol tick size.
- Trend target: 2R from entry. Range exit: close after a completed bar reaches or crosses the Bollinger middle line; the protective stop remains active.
- Default risk budget: 0.5% of equity per trade. Lot size is rounded down and calculated from stop loss plus configurable round-turn commission per lot; skip if the minimum lot exceeds budget.
- Allow at most one position on the symbol at a time. Any existing position blocks a new entry; manage or close only positions identified as this EA's by Magic Number and ticket. On netting accounts, if the symbol position belongs to another strategy or manual trade, leave it untouched and block entries. On hedging accounts, scan positions by ticket and apply the same ownership rule.
- No time exit in the first baseline; it can be tested later as a separate hypothesis.
- Enforce tester-only operation with an initialization guard. This version has no input that enables live-chart trading.

## Parameter and evaluation protocol

- Baseline: EURUSD H1, deposit USD 10,000, 1:100 leverage, 100 ms execution delay, risk 0.5%, commission estimate $7 per round-turn lot unless actual broker data is available.
- Compare a small, fixed MACD set: (8,21,5), (12,26,9), (19,39,9). Check ADX thresholds in separate tests (trend 20/25/30, range 15/20) while holding other values fixed. Do not run an unconstrained optimizer.
- Development periods: 2023–2025, already viewed and therefore unsuitable as final holdout. Preserve per-year results and the existing 2024 failure as a known regime-change check.
- Candidate holdout: 2026-01-01 through 2026-11-01, only after one exact parameter set and evaluation criteria are recorded. The project currently has no 2026 `.tkc` files; use real ticks if the tester can obtain them, otherwise report the generated-tick or OHLC model and do not describe it as a real-tick result.
- Evaluate trade count, net profit after modeled commission and swap, profit factor, expected payoff, maximum equity drawdown, and sensitivity to execution delay. Do not select a candidate solely by highest profit.
- If no candidate passes a predeclared gate (positive net result after costs, at least 80 holdout trades, and maximum relative equity drawdown no more than 10%), report that no historically supported candidate was found and keep researching. A technical pass alone is not a performance pass.

## Constraints and risks

- Keep source in the project workspace. Any copy to MetaTrader's external data directory is a separate operation and is not required to compile or test if the compiler can target workspace sources.
- Check MQL5 indicator buffer indexes and only consume completed-bar values; avoid look-ahead.
- The available 2026 bar file does not prove that complete real-tick history is available.
- Commission estimates and tester spread are broker-dependent; stress results and retain the exact tester configuration with each report.

## Implementation calls

- New EA should be separate from `HybridExperiment.mq5`, so prior research remains reproducible.
- Signal rules should live in a small header that can be exercised by the existing C++ test harness; MQL5 integration and tester behavior still require a real MetaTrader compile and Strategy Tester run.
- Parameter defaults are an initial hypothesis, not optimized values.
