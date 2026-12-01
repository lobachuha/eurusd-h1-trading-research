# EURUSD H1 price + CFTC exploratory benchmark

Run date: 2026-11-09. Machine learning report: [`benchmark.json`](benchmark.json).

## Scope and data status

- Input: 19,135 EURUSD H1 rows from the project's OHLC, tick-volume, and spread archive, joined with a weekly CFTC Euro FX futures-positioning proxy.
- CFTC availability was conservatively delayed and joined with a 240-hour freshness window. Sentiment-group coverage is 98.75%.
- Order-book, macroeconomic, and independent alternative-data coverage is 0%.
- This is explicitly `exploratory_incomplete_factors`; it is not a completed test of the requested multi-factor approach.
- The five families ran on the same 2023–2025 chronological folds and 1/4/12-bar horizons. There were 45 model-fold cells and none failed. Neural models used 3 epochs (the configured default is 12) to keep the CPU pilot bounded. The 2026 holdout was not read.
- No strategy backtest, ablation study, candidate selection, or MT5 model inference was part of this run.

## Forecast scores

The first model below is the best model by mean log loss for that horizon. Scores are averages over the three validation years.

| Horizon | Best model | Log loss | Brier | Macro AP | Accuracy |
|---:|---|---:|---:|---:|---:|
| 1 bar | CatBoost | 0.9773 | 0.6051 | 0.3747 | 0.4425 |
| 4 bars | CatBoost | 0.8980 | 0.5727 | 0.3474 | 0.4842 |
| 12 bars | TFT | 0.8576 | 0.5466 | 0.3439 | 0.4913 |

For context, a simple expanding-training class-prior predictor, calculated on the same folds, scored:

| Horizon | Prior log loss | Prior Brier | Prior macro AP | Prior accuracy |
|---:|---:|---:|---:|---:|
| 1 bar | 0.9876 | 0.6034 | 0.3343 | 0.4386 |
| 4 bars | 0.8756 | 0.5536 | 0.3343 | 0.4824 |
| 12 bars | 0.8117 | 0.5323 | 0.3348 | 0.4938 |

The best model is slightly better than the class-prior reference by log loss only at 1 bar; it is worse on log loss and Brier at 4 and 12 bars. Macro AP is higher than the prior reference, but this forecast-only pilot does not establish profitable trading value. The flat class share falls from about 12.5% at 1 bar to 3.0% at 12 bars, so accuracy is especially easy to misread at longer horizons.

## Interpretation

This run does not support selecting a trading model. Results are limited by missing factor groups, a slow weekly futures proxy, the conservative proxy timestamp, short neural training, and the lack of a strategy-level evaluation. The apparent best model changes by horizon, so there is no single winner from this smoke run.

## Next research gates

1. Verify the MT5 bar timezone and CFTC publication-time alignment; use versioned point-in-time macro releases.
2. Obtain usable historical EURUSD order-book snapshots and licensed macro, sentiment, and independent alternative-data archives that cover the development years.
3. Prepare the multi-factor dataset and rerun the same walk-forward matrix with tuning confined to 2023–2025, the full neural training configuration, and group-by-group ablations.
4. Freeze at most two candidates before opening the reserved holdout; require ONNX parity and a tester-only MT5 Strategy Tester evaluation against both controls before judging eligibility.
