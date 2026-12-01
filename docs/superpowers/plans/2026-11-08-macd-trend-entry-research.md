# MACD Trend-Entry Research Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement two fixed trend-entry research variants, test them on EURUSD H1 across 2023–2025, and run at most one untouched 2026 holdout only if a variant passes the development gate.

**Architecture:** Keep the existing EA and signal helper. Add pure C++-testable predicates for H4 trend alignment and H1 pullback/reclaim; integrate each behind a new `ResearchVariant` while preserving baseline defaults and all existing exits/risk. Compile with MetaEditor and run six fixed Strategy Tester tests with complete run-ID and journal validation.

**Tech Stack:** MQL5, MetaTrader 5 MetaEditor and Strategy Tester, C++11 assertion tests.

**Spec:** `docs/superpowers/specs/2026-11-08-macd-trend-entry-research.md`

## Global Constraints

- The EA must fail initialization outside Strategy Tester.
- Baseline HYBRID behavior, current exits, risk, stop, and target stay unchanged.
- Use only completed bars: H1 shift 1 and 2; H4 shift 1 and 2.
- Test only the two specified variants, EURUSD H1, 2023–2025, real ticks, $10,000, leverage 1:100, risk 0.5%, delay 100 ms, without optimization.
- Do not inspect or tune against 2026; only run one frozen 2026 candidate if the written development gate is passed.
- No commission estimation or separate cost sensitivity.
- Preserve exact `.set`, `.ini`, report JSON, run ID, and successful initialization/completion logs per run.

## Review Focus

- H4 values on the forming candle: the new filter must use only H4 shifts 1 and 2; test strict direction/slope boundaries and fail-closed missing values.
- H4 history not ready at initialization or first bars: skip signal until both closed EMA values and H4 close are available; do not trade on default/zero values.
- Pullback condition uses the wrong ordering: test previous close at/beyond the middle line and latest closed close reclaimed across it, with MACD on latest closed bar.
- Existing baseline selection: no new handle or predicate may change the default variant's entry decision or tester-only guard.
- Stale tester reports: accept each run only if report/config run IDs match and the journal records the expected `MACD_STUDY_INIT` plus completion.

---

### Task 1: Add and test pure trend predicates

**Files:**
- Modify: `tests/macd_signals_test.cpp`
- Modify: `HybridMacdSignals.mqh`

**Interfaces:**
- Produce `HigherTimeframeTrendAllows(int direction, double h4_close1, double h4_ema1, double h4_ema2) -> bool`.
- Produce `TrendPullbackSignal(double close1, double close2, double ema1, double middle1, double middle2, double adx, double plus_di, double minus_di, double macd1, double signal1, double trend_min) -> int`.
- Extend `ResearchVariant` with `RESEARCH_TREND_H4_CONFIRM` and `RESEARCH_TREND_PULLBACK`; validate both values.

- [x] Write assertions first for H4-aligned buy/sell, wrong H4 side, wrong EMA slope, equality boundaries, and zero direction.
- [x] Write assertions for pullback/reclaim buys/sells, ADX/EMA/DI filters, MACD direction, and strict middle-line boundaries.
- [x] Run the focused C++ test and observe expected compile failures for the missing interfaces/enums.
- [x] Implement only the predicates and enum validation needed by those assertions.
- [x] Run `g++ -std=c++11 -Wall -Wextra -pedantic tests/macd_signals_test.cpp -o /tmp/macd_signals_test && /tmp/macd_signals_test` and the other two existing C++ test binaries; expect exit 0.

### Task 2: Integrate the variants into the tester-only EA

**Files:**
- Modify: `HybridMACDResearch.mq5`
- Modify: `HybridMacdSignals.mqh` if integration exposes a helper gap
- Test: C++ signal suite and MetaEditor compile

**Consumes:** Task 1 helper interfaces.

- [x] For H4 variant only, create/release an H4 EMA handle. Read H4 close(1) and EMA(1)/EMA(2); return no signal if any requested value is unavailable or invalid.
- [x] For pullback variant, read Bollinger middle(2) in addition to existing closed H1 values.
- [x] Dispatch the new variants only in the trend regime. Keep the baseline `TrendSignal`, prior momentum variant, and both range variants unchanged.
- [x] Add validation for new enum variants while preserving baseline defaults and tester-only initialization guard.
- [x] Run all three C++ tests and compile the MQL5 EA; expect 0 errors and 0 warnings.

### Task 3: Run six predeclared development backtests

**Files:**
- Create: `reports/macd_trend_h4_confirm_<year>.json`
- Create: `reports/macd_trend_pullback_<year>.json`
- Create: `.set` input snapshots and tester `.ini` snapshots under `reports/`
- Modify: `reports/macd_research_cycles_summary.json` with this iteration's decision

**Run matrix:** Each of the two variants in HYBRID mode for 2023, 2024, and 2025. Use the existing fixed parameter values, EURUSD H1 real ticks, $10,000, 1:100, 0.5% risk, 100 ms, and no optimization.

- [x] Run all six tests serially and capture exact inputs/configuration, tester report, branch log, and tick-quality log. A baseline reproducibility control was run as a seventh run.
- [x] Reject a result if report and tester configuration run IDs differ, if `MACD_STUDY_INIT` lacks the expected variant, or if the completion/journal markers are missing. All seven runs were valid and their reports matched run IDs.
- [x] Calculate each candidate's total P/L, pooled PF, yearly equity drawdown, and number of profitable years.
- [x] Apply the existing development gate exactly: total P/L >0, pooled PF >1, yearly relative equity DD <=10% in each year, positive P/L in at least two years. Neither H4 confirmation (-$54.48, PF 0.9913, 1 profitable year) nor pullback (-$61.56, PF 0.9847, 1 profitable year) passed.
- [x] No candidate passed, so 2026 and 1000 ms were not run. Result recorded as “candidate not found”; no retuning on holdout.

### Task 4: Record evidence and limitations

**Files:**
- Modify: `STUDY.md`
- Modify: `README.md`
- Modify: `reports/macd_research_cycles_summary.json`

- [x] Record per-year metrics, validation IDs, branch attribution, tick-generation gaps, and the holdout decision in `STUDY.md`, this specification, and `reports/macd_trend_entry_research_summary.json`.
- [x] State that the tests are historical research, not proof of future profitability; distinguish native account results from branch `DEAL_PROFIT` diagnostics.
- [x] Re-run all three C++ test binaries and validate all 16 research JSON files; all passed. MetaEditor compile after the source edits reported 0 errors and 0 warnings; only documentation changed afterward, and MetaEditor is unavailable in the current desktop session for another compile. Independent final review found no concrete defects.
