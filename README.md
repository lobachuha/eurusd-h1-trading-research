# EURUSD H1 Trading Research

A research workspace for testing rule-based and machine-learning approaches to EURUSD on hourly candles. It brings together MetaTrader 5 Expert Advisors, historical Strategy Tester reports, an ARMA forecast experiment, and a leakage-aware ML research pipeline.

> **Research status:** No strategy or ML model in this repository has passed all development and independent holdout gates. Results are historical experiments and do not establish profitability or readiness for live trading.

## At a glance

- **Instrument and timeframe:** EURUSD, H1; decisions use closed bars.
- **Rule-based research:** hybrid trend/range strategies with MACD, EMA, ADX, Bollinger Bands, RSI and ATR; a separate ARMA filter experiment.
- **ML research:** XGBoost, CatBoost, LightGBM, LSTM and Temporal Fusion Transformer (TFT), with 1-, 4- and 12-bar prediction horizons.
- **Evaluation:** chronological walk-forward folds, transaction-cost-aware labels and a reserved 2026 holdout.
- **Deployment target:** ONNX inference in a separate, tester-only MT5 Expert Advisor. This integration is not yet complete.

## Research results

### Exploratory ML benchmark

The November 2026 pilot joined 19,135 EURUSD H1 observations with weekly CFTC Euro FX futures positioning. The proxy had 98.75% coverage using a conservative publication delay and a 240-hour freshness window. Historical order book, macroeconomic and independent alternative-data feeds were unavailable. All 45 model/fold combinations completed across the 2023–2025 development folds. LSTM and TFT used three epochs for this CPU pilot; no 2026 holdout was used.

| Horizon | Best model by mean log loss | Model log loss | Class-prior baseline log loss | Model Brier | Baseline Brier |
|---|---|---:|---:|---:|---:|
| 1 bar | CatBoost | 0.9773 | 0.9876 | 0.6051 | 0.6034 |
| 4 bars | CatBoost | 0.8980 | 0.8756 | 0.5727 | 0.5536 |
| 12 bars | TFT | 0.8576 | 0.8117 | 0.5466 | 0.5323 |

Lower log loss and Brier scores are better. The baseline uses class frequencies from each training window. The best model only improves log loss at one bar; none of the listed models improves Brier against that baseline. This is a forecast comparison, not a trading backtest or a completed multi-factor study. The flat class is infrequent, especially at longer horizons, so accuracy alone is misleading. Full per-fold results and additional metrics are in the [pilot summary](reports/ml_research_price_cot_exploratory/summary.md) and [benchmark report](reports/ml_research_price_cot_exploratory/benchmark.json).

### Strategy Tester and ARMA research

The Hybrid/MACD experiments include real-tick development runs for 2023–2025. Multiple branch and entry variants failed their development gates; the 2026 holdout was not run. Tester commission and swap assumptions vary by experiment: consult the associated reports before comparing results. In the ARMA-filter study, the stated estimated $7 per lot produced a combined +$236.23 over 2023–2025, but only 2023 was profitable and the Python/MQL5 forecast parity check failed. It therefore did not pass the development gate. See [STUDY.md](STUDY.md), [ARMA tester results](reports/arima_filter_mt5_results.json), and [MQL5 status](reports/arima_filter_mql5_status.json) for assumptions and diagnostics. The earlier Russian documentation is preserved in [docs/README_RU_ORIGINAL.md](docs/README_RU_ORIGINAL.md).

## Requirements

- Python 3.10 or later; a virtual environment is recommended. The basic data preparation and unit tests use the standard library.
- For all ML models and ONNX tools, install the `ml` extra. This includes PyTorch and can require substantial disk space and CPU time.
- MetaTrader 5 and MetaEditor for compiling and testing MQL5 Expert Advisors. Availability of historical ticks, spread, commission and swap information depends on the broker.
- On macOS, XGBoost/LightGBM may need an OpenMP runtime, for example `brew install libomp`.

## Installation

Download or clone this repository, then from its root:

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e '.[ml]'
```

For data preparation without the optional ML stack, use `python -m pip install -e .` instead. Dependency versions are specified in [pyproject.toml](pyproject.toml).

## Run the exploratory pipeline

Regenerate the weekly CFTC proxy from the included raw archive and prepare the development dataset:

```bash
python scripts/prepare_cftc_tff_sentiment.py
python -m ml_research.cli prepare \
  --input reports/eurusd_h1_2022_2025.json \
  --sentiment data/derived/cftc_eurofx_sentiment.csv \
  --sentiment-max-staleness-hours 240 \
  --exploratory-price-only \
  --output-dir output/cftc_pilot
```

Run the five-model pilot (TFT can take considerable time on CPU):

```bash
python -m ml_research.cli benchmark \
  --dataset-dir output/cftc_pilot \
  --output output/cftc_pilot_benchmark.json \
  --exploratory --neural-epochs 3
```

The manifest and report explicitly mark this dataset as incomplete. The CFTC proxy uses a conservative delay and has not yet been normalized to the MT5 bar timezone; it is weekly futures positioning, not a historical EURUSD spot order book. See [data source metadata](data/source_metadata/cftc_tff_eurofx.json) and the [research guide](docs/ML_RESEARCH.md) for feed formats, full dataset requirements, and point-in-time limitations. Reproduction may differ across library versions and hardware.

To run the Python checks:

```bash
python -m unittest discover -s tests -v
```

## Run an Expert Advisor in MT5

1. In MT5 select **File → Open Data Folder** and open `MQL5/Experts`.
2. Copy the desired `.mq5` file and its required `.mqh` includes from the project into the same Experts directory. Open the source in MetaEditor and compile it.
3. Open **View → Strategy Tester**, select the compiled advisor, EURUSD and H1. Use a demo environment, historical dates and the settings documented for the relevant experiment. Select real ticks when available.
4. Review the tester journal and report, including actual tick coverage, spread, commission, swap and execution delay. `HybridMACDResearch.mq5` and `HybridMACDArimaResearch.mq5` are intended for Strategy Tester research.

The ML benchmark does not yet provide an MT5 trading EA or a qualified model. ONNX runtime parity on synthetic examples is not equivalent to a successful MT5 Strategy Tester run.

## Repository map

| Path | Contents |
|---|---|
| `HybridMACDResearch.mq5`, `HybridMACDArimaResearch.mq5` | Tester research advisors |
| `*.mqh` | Shared signal, ARMA and exit modules |
| `ml_research/` | Data pipeline, model adapters, metrics, benchmark and ONNX helpers |
| `data/` | CFTC source, derived proxy and provenance |
| `reports/` | Historical experiment reports and ML pilot results |
| `tests/` | Python and C++ research checks |
| `docs/ML_RESEARCH.md` | Dataset contracts, commands and MT5 qualification gates |
| `STUDY.md`, `STRATEGY.md` | Strategy design and detailed experiment notes |

## Remaining work

Verify broker timezone and publication timestamps; obtain suitable historical order-book, macro, sentiment and alternative archives with appropriate usage rights; run factor ablations and strategy-level comparisons; then freeze candidates before the independent holdout. Candidate qualification also requires ONNX tensor compatibility, Python/MT5 parity and reproducible Strategy Tester runs. The existing exploratory results do not authorize a live deployment.

Data in this repository may be subject to the original providers' terms. No project license has been specified; verify rights before reuse or redistribution.
