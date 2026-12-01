# MACD trend-entry research design

## Intent

The prior fixed study found the existing H1 trend branch lost money in both 2024 and 2025; changing only to a rising MACD histogram increased trade count and worsened results. The Bollinger range branch produced only a few trades. This bounded follow-up tests two structural changes to trend entry timing without retuning indicators, risk, stops, or targets.

The user explicitly authorized autonomous design and implementation without clarification and asked for the changes to be tested. This specification records the chosen experiments before their implementation and results.

## Goals

- Test whether higher-timeframe trend alignment rejects weak H1 MACD crosses.
- Test whether entering after an H1 pullback and reclaim of the Bollinger middle line improves the existing trend entry.
- Keep both hypotheses separate so each result can be attributed to one change.
- Preserve the current baseline as default and keep the Expert Advisor Strategy Tester-only.
- Use the existing 2023–2025 development gate; expose at most one frozen candidate to the untouched 2026 holdout.

## Non-goals

- No parameter optimization, signal combinations, commission study, or tuning using 2026.
- No changes to exits, protective stop, target, position sizing, risk, range branch, or default entry behavior.
- No claim that backtest profitability guarantees future results.

## Approaches considered

1. **Two separate structural trend-entry hypotheses (chosen).** Add H4 direction confirmation to the existing H1 crossover in one variant; add a Bollinger-middle pullback and reclaim in another. This addresses trend-context and entry-timing failure modes while keeping each test interpretable.
2. **Tune MACD/ADX thresholds or stop/target multiples.** Rejected because the same 2023–2025 history has already been inspected and such a search would increase selection bias.
3. **Add an adaptive or learned regime classifier.** Rejected because the available history and independent validation periods do not support estimating and evaluating a larger model.

The user's instruction to proceed without questions is the authorization for the agent to choose approach 1 and the exact fixed conditions below.

## Fixed hypotheses

### Variant A: H4 trend confirmation

In the trend regime, retain all baseline H1 requirements: ADX(14) above 25, price on the correct side of H1 EMA(200), matching +DI/-DI direction, and the existing H1 MACD(12,26,9) crossover between closed H1 bars 2 and 1. Add a higher-timeframe confirmation from closed H4 bars:

- Buy only if H4 close(1) is above H4 EMA(200)(1), and EMA(200)(1) is above EMA(200)(2).
- Sell only if H4 close(1) is below H4 EMA(200)(1), and EMA(200)(1) is below EMA(200)(2).
- Missing H4 bars or indicator values fail closed and produce no entry.

### Variant B: H1 pullback and reclaim

In the trend regime, keep ADX, H1 EMA(200), and DI direction filters. Replace only the MACD crossover trigger:

- Buy when close(2) is at or below the Bollinger middle line(2), close(1) is above the Bollinger middle line(1), and MACD main(1) is above MACD signal(1).
- Sell with mirrored conditions: close(2) is at or above middle(2), close(1) is below middle(1), and MACD main(1) is below signal(1).
- Use only completed H1 bars 1 and 2. Do not use forming H1 or H4 values.

In HYBRID mode these variants affect only the trend branch; range logic stays at baseline. The existing TREND_ONLY mode may be used diagnostically but is not an additional candidate unless explicitly included in this predeclared run matrix.

## Test protocol

- Run both variants separately on EURUSD H1 for each of 2023, 2024, and 2025: six single backtests total.
- Use $10,000 USD, leverage 1:100, risk 0.5%, real-tick mode, 100 ms delay, current stops and targets, and no optimization.
- Keep the 2026 period uninspected. Save `.set`, `.ini`, report JSON, run ID, tester journal, and tick-data quality notes for each run.
- Accept a run only when tester configuration and report run IDs match, the journal confirms successful EA initialization with the expected variant, and the run completed.

## Candidate gate and holdout

A variant must satisfy all existing development criteria over 2023–2025: total P/L above zero, pooled PF above 1, relative equity drawdown no higher than 10% in every year, and positive P/L in at least two years. If one or both pass, select one by highest worst-year PF, then lowest maximum annual drawdown. Test only that frozen candidate once on 2026. Holdout success requires at least 80 completed trades, P/L above zero, PF above 1, and maximum relative equity drawdown no higher than 10%; run one 1,000 ms sensitivity check without changing parameters. If no variant passes development, stop and record that no candidate was found. A failed 2026 holdout cannot be reused for tuning.

The native Strategy Tester report supplies account-level results. No additional commission estimate is applied; the existing `CommissionPerLot` input remains unchanged for risk-based sizing. Report real-tick fallback exactly as the tester journal states.

## Execution outcome

On 2026-11-08, the seven accepted runs (one baseline control plus six variant tests) matched report/configuration run IDs and successful journal initialization markers. The baseline control exactly reproduced the earlier 2023 report: +$899.43, PF 1.3951, 75 trades, relative equity drawdown 4.60%.

| Variant | 2023: P/L / PF / trades / equity DD | 2024: P/L / PF / trades / equity DD | 2025: P/L / PF / trades / equity DD |
|---|---:|---:|---:|
| H4 trend confirmation | +$720.84 / 1.3773 / 65 / 4.76% | −$52.79 / 0.9751 / 65 / 4.69% | −$722.53 / 0.6734 / 63 / 10.19% |
| H1 pullback and reclaim | +$469.72 / 1.4085 / 40 / 2.88% | −$158.87 / 0.8827 / 42 / 6.52% | −$372.41 / 0.7562 / 44 / 6.29% |

Neither variant passed the development gate: their three-year Tester P/L totals were −$54.48 and −$61.56; pooled PFs were 0.9913 and 0.9847; each had only one profitable year. The H4 variant also exceeded the annual drawdown limit in 2025 at 10.19%. The 2026 holdout and 1,000 ms sensitivity run were not started. Detailed run reports, branch statistics, logs, exact input files, and tester configurations are stored under `reports/macd_trend_entry_*`.

For the new runs, the tester reported 599 minutes without real ticks out of 370,639 in 2025 (0.1616% of minute bars); those minutes used generated ticks. Real-tick history begins on 2023-01-02. The tester did not expose a percentage split of real and generated tick events.
