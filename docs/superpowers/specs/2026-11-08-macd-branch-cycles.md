# Hybrid MACD branch-cycle research specification

## Approved scope

This follow-up specification records the research plan approved by the user on 2026-11-08. It separates the existing hybrid strategy's trend and range branches and tests one fixed hypothesis for each branch. No commission sensitivity or commission estimation is included, as requested. The default EA rules, exits, risk sizing, and Strategy Tester-only guard remain unchanged.

## Fixed test setup

- EURUSD H1, real-tick model, $10,000 USD, leverage 1:100, risk 0.5%, execution delay 100 ms.
- Development dates: 2023-01-01 through 2026-01-01, with one report per calendar year.
- Keep EMA 200, ADX 14 and thresholds 25/20, MACD 12/26/9, Bollinger 20/2, RSI 14 at 30/70, ATR 14, stop 1.5 ATR, trend target 2R, and range exit at the Bollinger middle line.
- Disable optimization. Store exact `.set` inputs, tester `.ini`, report, run ID, and journal evidence for each run.
- Keep the EA restricted to Strategy Tester.

## Three bounded cycles

1. **Branch separation:** run unchanged HYBRID, TREND_ONLY, and RANGE_ONLY for all three development years.
2. **Trend hypothesis:** in the trend branch, replace MACD crossover with positive and rising histogram for buys or negative and falling histogram for sells. Retain EMA and ADX/DI rules. Test the altered rule in HYBRID mode for all years.
3. **Range hypothesis:** remove only the MACD histogram condition. Retain low ADX, Bollinger outside close, RSI extreme, and close back inside. Test the altered rule in HYBRID mode for all years.

No additional variants or parameter optimization are allowed within these cycles. If all cycles fail the candidate gate, record “candidate not found” and stop this search.

## Development candidate gate

A candidate must satisfy all of these on 2023–2025:

- Positive total P/L over the three years.
- Pooled profit factor above 1.
- Relative equity drawdown no higher than 10% in each year.
- Positive P/L in at least two of the three years.

If several candidates pass, select the highest worst-year PF, then the lowest maximum annual drawdown. This is the gate for deciding whether to expose one frozen candidate to holdout; it is separate from the holdout success gate.

## Holdout gate

Only after one candidate passes the development gate, freeze its exact inputs and run 2026 once, plus one 1,000 ms delay sensitivity run. Holdout success requires at least 80 completed trades, P/L above zero, PF above 1, and maximum relative equity drawdown no higher than 10%. Do not tune from 2026. If it fails, a later strategy version needs a new independent holdout period.

The tester's native report is used for annual performance and account-level equity drawdown. No additional $7/lot commission estimate is charged or subtracted. The `CommissionPerLot` input remains part of existing position-size calculation. Per-branch `DEAL_PROFIT` diagnostics are branch attribution values; they exclude commission and swap and can differ from the native account-level report.

## Execution outcome

On 2026-11-08, all 15 fixed development runs completed and were reconciled to matching report/configuration run IDs and successful EA initialization markers. None of the five evaluated candidates passed all four development conditions. The 2026 holdout and 1,000 ms sensitivity test were therefore not run. Detailed results, branch logs, input files, tester configurations, and tick-data notes are in `STUDY.md` and `reports/macd_research_cycles_summary.json`.
