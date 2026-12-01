# Hybrid MACD EA Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement and historically evaluate a tester-only MT5 Expert Advisor combining trend and range logic with configurable indicators.

**Architecture:** A small pure signal helper owns regime and entry decisions and can be compiled by the existing C++ harness. A separate MQL5 EA reads indicator buffers on closed bars, applies position/risk controls, and sends or closes tester orders. MT5 Strategy Tester reports and a written study record are the authoritative trading evaluation.

**Tech Stack:** MQL5, MetaTrader 5 MetaEditor and Strategy Tester, C++11 test harness.

**Spec:** `docs/superpowers/specs/2026-11-06-hybrid-macd-ea-design.md`

## Global Constraints

- Strategy Tester only; `OnInit` must fail outside the tester, with no live-trading override input.
- Baseline symbol/timeframe: EURUSD H1; evaluate only completed bars (`shift 1` and `shift 2`).
- Default periods and levels: EMA 200; ADX 14 with trend >25 and range <20; MACD 12/26/9; Bollinger 20/2; RSI 14 at 30/70; ATR 14.
- Default risk: 0.5% equity per trade; stop 1.5 ATR; trend target 2R; range exit at middle Bollinger line; round-turn commission input defaults to USD 7 per full lot.
- Do not optimize on 2026 holdout data. Report exact model, delay, spread, costs, trade count, net result, profit factor, expected payoff, and equity drawdown.
- Do not change `HybridExperiment.mq5`, `HybridStudy.mq5`, or `HybridTimeStudy.mq5`; preserve historical baselines.
- No additions outside the writable project workspace unless a required terminal operation receives explicit sandbox authorization.

## Review Focus

- Indicator buffers unavailable or `EMPTY_VALUE`: skip the bar without trading; test helper edge handling and verify MQL log.
- Cross computed on the wrong shifts or current forming bar: use only shifts 1 and 2; tests pin crossover direction and boundaries.
- MACD/ADX/Bollinger period inputs invalid or inconsistent: reject invalid inputs at initialization; test parameter validation.
- Existing foreign position, including netting exposure: block new entries and never manage or close it; verify ticket and Magic Number handling in code review and tester logs.
- Stop/volume rounded such that risk exceeds budget or falls below minimum lot: round down and skip if minimum lot is too risky; test sizing helper or inspect detailed log.

---

### Task 1: Specify and test pure signal decisions

**Files:**
- Create: `tests/macd_signals_test.cpp`
- Create later: `HybridMacdSignals.mqh`

**Interfaces:**
- `enum MarketRegime { REGIME_NONE=0, REGIME_TREND=1, REGIME_RANGE=2 };`
- `MarketRegime ClassifyRegime(double adx, double trend_min, double range_max);`
- `int TrendSignal(double close1, double ema1, double adx, double plus_di, double minus_di, double macd1, double signal1, double macd2, double signal2, double trend_min);`
- `int RangeSignal(double adx, double close2, double lower2, double upper2, double rsi2, double close1, double lower1, double upper1, double macd1, double signal1, double macd2, double signal2, double range_max, double rsi_low, double rsi_high);`
- Direction return values are `1` buy, `-1` sell, `0` none. MACD histogram is main minus signal.

- [x] **Step 1: Write failing C++ assertions** for ADX regime boundaries; mirrored trend MACD crosses with EMA and DI filters; mirrored Bollinger re-entry with RSI and improving histogram; no trades in the ADX dead band; no signal when a required condition is equal to a strict boundary.
- [x] **Step 2: Run** `c++ -std=c++11 -Wall -Wextra -pedantic tests/macd_signals_test.cpp -o /tmp/macd-signals-test && /tmp/macd-signals-test` and confirm failure is from missing interfaces/behavior.
- [x] **Step 3: Implement** the pure helper in `HybridMacdSignals.mqh` with only the predicates in the design spec.
- [x] **Step 4: Run** the new test and both existing C++ tests; all must pass.

### Task 2: Implement the tester-only MQL5 Expert Advisor

**Files:**
- Create: `HybridMACDResearch.mq5`
- Modify: `HybridMacdSignals.mqh` only if Task 1 exposes an interface gap

**Interfaces:**
- EA inputs expose all periods, thresholds, risk, commission estimate, and Magic Number using the spec defaults.
- Create and release EMA, ADX, MACD, Bollinger, RSI, and ATR handles.
- Read `iADX` buffers 0/1/2 as ADX/+DI/-DI; `iMACD` buffers 0/1 as main/signal; `iBands` buffers 0/1/2 as base/upper/lower.

- [x] **Step 1: Add focused unit tests** for any extracted risk-sizing / parameter-validation helper before implementing that helper; verify zero/negative inputs, min-lot rejection, and volume-step rounding.
- [x] **Step 2: Implement** strict input validation and `OnInit` tester-only guard; `OnDeinit` releases every valid indicator handle.
- [x] **Step 3: Implement** new-bar processing and fail-closed reads of closed-bar data; call pure helpers for regime and direction.
- [x] **Step 4: Implement** position enumeration by symbol and Magic Number; any symbol position blocks new entries; manage/close only this EA's ticket.
- [x] **Step 5: Implement** ATR stop and trend 2R target rounded to tick size; size from OrderCalcProfit loss plus round-turn commission estimate; skip when minimum lot would exceed budget.
- [x] **Step 6: Implement** range exit only after a closed bar reaches/crosses the Bollinger middle line; keep protective stop active.
- [x] **Step 7: Compile** using MetaEditor and require zero errors and zero warnings. Fix compiler diagnostics before testing.

### Task 3: Run reproducible parameter and historical tests

**Files:**
- Create: `reports/macd_hybrid_<variant>_<year>.json` and Strategy Tester reports for each run
- Modify: `STUDY.md`

**Interfaces:**
- Keep exact EA inputs and MT5 tester configuration alongside each report.
- Parameter family: MACD (8,21,5), (12,26,9), (19,39,9); then test ADX thresholds separately (trend 20/25/30; range 15/20), holding other inputs fixed.

- [x] **Step 1: Run baseline** on 2023 and 2025 to confirm results reproduce by configuration and capture any branch-specific counts.
- [x] **Step 2: Run development comparisons** for the predeclared MACD variants on 2023–2025, including 2024 as a known failure/regime-shift check; do not tune based on 2026.
- [ ] **Step 3: Verify tester data quality** for 2026-01-01 through 2026-11-01. Prefer real ticks; record generated-tick gaps or use a clearly labelled OHLC model if real ticks are unavailable.
- [ ] **Step 4: Freeze one exact candidate and criteria** before the 2026 run; at least 80 completed trades, positive net after commission and swap, and max relative equity drawdown <=10% are research gates, not guarantees.
- [ ] **Step 5: Run the frozen candidate** on the holdout and a separate 1000 ms execution-delay sensitivity check. Do not alter rules after seeing holdout results.
- [x] **Step 6: Summarize** per-year results, holdout status, costs, data model, skipped orders, and whether the criteria passed in `STUDY.md`. No candidate passed development review, so the holdout status is “not run”; do not call the bot performance-validated.

### Task 4: Document usage and limitations

**Files:**
- Modify: `README.md`
- Modify: `STUDY.md`

- [x] **Step 1: Document** how to compile and run the EA in Strategy Tester, parameter defaults, report locations, and the tester-only guard.
- [x] **Step 2: Record** exact outcomes and data limitations; keep the existing research reports and code untouched.
- [x] **Step 3: Verify** paths, parameter lists, and output claims against the actual `.mq5`, tester configuration, and generated reports.

### Execution note (2026-11-08)

Baseline and the predeclared MACD variants were tested on all three development years. ADX checks used valid parameter sets `(20,15)`, `(25,15)`, and `(30,20)`. The planned pair `(20,20)` is rejected by `ValidParameters` because `TrendADXMin` must exceed `RangeADXMax`; this means `(20,15)` changes both thresholds and is not an isolated test of the trend threshold. An invalid run caused the MCP report tool to return stale previous statistics while attaching the new run ID. The tester journal must confirm initialization and the run ID must match before a report is accepted. No variant was frozen, so the 2026 holdout and its 1000 ms sensitivity run were deliberately not started. See `STUDY.md` and `reports/macd_hybrid_*.json` for recorded evidence.

