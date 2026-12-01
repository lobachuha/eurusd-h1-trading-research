# EURUSD H1 multi-factor ML research

The research package builds point-in-time features and cost-adjusted labels,
keeps the 2026 holdout out of development datasets, and provides fixed-seed
training adapters for XGBoost, CatBoost, LightGBM, LSTM, and Temporal Fusion
Transformer. A model cannot qualify for MT5 until its ONNX graph passes the
tensor contract and Python/runtime parity checks.

## Current state

The project archive `reports/eurusd_h1_2022_2025.json` contains 19,148 EURUSD
H1 bars with OHLC, tick volume, and spread. It has no historical order book,
macro, broker sentiment, or independent alternative-data feeds. A public CFTC
weekly Euro FX positioning proxy has since been added under `data/`; it is
described below and does not qualify as spot order-book or intraday sentiment
history. The default Python environment lacks the optional ML/ONNX packages;
they were installed into a separate temporary environment for smoke checks.
Partial or price-only output therefore remains non-ready and cannot pass
`research_ready`.

The completed price+CFTC pilot is recorded in
[`reports/ml_research_price_cot_exploratory/summary.md`](../reports/ml_research_price_cot_exploratory/summary.md)
with full fold metrics in its companion `benchmark.json`. All 45 model-folds
completed, but the pilot does not qualify a trading candidate: three of four
external factor groups are absent, and top model log loss does not beat a
simple expanding class-prior reference at the 4- and 12-bar horizons.

## Feed contract

Each external feed is a UTF-8 CSV with an `available_at` ISO timestamp and one
or more numeric columns. `available_at` is the first time the value was
available to the strategy. Normalize provider timestamps to the same timezone
as the MetaTrader bar history before ingestion. Rows must be chronological,
finite, and use a stable numeric schema. The as-of join carries the latest
available value. Order book snapshots expire after five minutes to avoid using
stale depth at an H1 decision point; sentiment and alternative values expire
after 24 hours. Macro values carry forward until a new release.

An order book CSV may include paired `bid_volume_N` and `ask_volume_N` columns.
The pipeline derives top-level and aggregate depth imbalance. Other feeds keep
their numeric column names under their source group prefix. Provider identity,
license, native timestamp, and collection method still need to be recorded
alongside each archive before its use is approved.

## Public feed recovered during the initial source check

`data/raw/cftc_tff_eurofx.csv` contains the CFTC Traders in Financial Futures
futures-only rows for Euro FX futures (CFTC market code `099741`), downloaded
from the [CFTC public API](https://publicreporting.cftc.gov/resource/gpe5-46if.csv).
The source report date is the Tuesday position snapshot; the CFTC generally
publishes it Friday at 15:30 Eastern, with holiday delays. The source record
and reuse caveats are in `data/source_metadata/cftc_tff_eurofx.json`.

Run `python3 scripts/prepare_cftc_tff_sentiment.py` to regenerate
`data/derived/cftc_eurofx_sentiment.csv`. The adapter derives leveraged-money,
dealer, and asset-manager net positions as a share of open interest, plus open
interest and its weekly change. It assigns availability at 00:00 on the
following Thursday, nine calendar days after the report date, to remain safely
after the usual release and holiday delays. This deliberately stale timestamp
is a conservative research proxy, not a verified timestamp in the MT5 server
timezone. The archive can be used for a partial exploratory run:

```sh
python -m ml_research.cli prepare --exploratory-price-only \
  --sentiment data/derived/cftc_eurofx_sentiment.csv \
  --sentiment-max-staleness-hours 240 \
  --output-dir reports/ml_research/cftc_partial_smoke
```

This source is weekly futures positioning, not intraday retail sentiment and
not EURUSD spot DOM. CFTC rows alone do not make the multi-factor dataset
research-ready. The plan still requires verified macro, sentiment coverage
and a distinct alternative-data archive, as well as historical spot-book data.
The [CFTC release schedule](https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm)
documents the normal release time and holiday delays. Historical corrections
and the conservative lag must be reviewed before the final holdout run.

## Commands

The standard-library preparation path can create a clearly labelled price-only
smoke dataset:

```sh
python3 -m ml_research.cli prepare --exploratory-price-only \
  --output-dir reports/ml_research/price_only_smoke
```

A multi-factor preparation requires all four external archives and at least
90% availability for each group. It also requires `--source-metadata`, a JSON
record with each source's provider, license, explicit research-use authorization,
timezone, timestamp normalization, frequency, instrument, and collection method.
For example:

```json
{
  "orderbook": {"provider": "<provider>", "license": "<research terms>", "research_use_authorized": true, "timezone": "<timezone>", "timestamps_normalized_to_bar_timezone": true, "frequency": "event snapshots", "instrument": "EURUSD", "collection_method": "<archive export>"},
  "macro": {"provider": "...", "license": "...", "research_use_authorized": true, "timezone": "...", "timestamps_normalized_to_bar_timezone": true, "frequency": "release events", "instrument": "EURUSD", "collection_method": "..."},
  "sentiment": {"provider": "...", "license": "...", "research_use_authorized": true, "timezone": "...", "timestamps_normalized_to_bar_timezone": true, "frequency": "hourly", "instrument": "EURUSD", "collection_method": "..."},
  "alternative": {"provider": "...", "license": "...", "research_use_authorized": true, "timezone": "...", "timestamps_normalized_to_bar_timezone": true, "frequency": "hourly", "instrument": "EURUSD", "collection_method": "..."}
}
```

The preparation command is:

```sh
python3 -m ml_research.cli prepare \
  --orderbook data/orderbook.csv \
  --macro data/macro.csv \
  --sentiment data/sentiment.csv \
  --alternative data/alternative.csv \
  --source-metadata data/source_metadata.json \
  --format parquet \
  --output-dir reports/ml_research/development
```

Preparation writes `dataset.csv` (default), `dataset.parquet`, or both, plus
`dataset.manifest.json`. Use `--format parquet` for the research store used with
Pandas/PyArrow; the standard-library CSV path remains available for smoke
checks. By default preparation excludes rows whose decision time or 12-bar
label end reaches 2026-01-01, so development jobs do not read the reserved
holdout. The manifest reports coverage, feature order, class labels, package
availability, provenance, and readiness.

Install the optional model stack in a separate Python 3.10+ environment, then
re-run preparation so the manifest records that the full stack is available.
Run the common walk-forward benchmark:

```sh
python3.12 -m venv .venv-ml
. .venv-ml/bin/activate
python -m pip install -e '.[ml]'
ml-research benchmark --dataset-dir reports/ml_research/development
```

The benchmark fits all five model families on the same expanding chronological
folds for 2023, 2024, and 2025 and horizons of 1, 4, and 12 bars. It reports
accuracy, multiclass log loss, Brier score, and macro one-vs-rest average
precision. Missing dependencies, source metadata, or incomplete feature
coverage prevent the benchmark from starting. Failed folds remain visible in
`benchmark.json`.

For an explicitly labelled partial-data pilot only, prepare a smoke dataset
with the required feed(s), then add `--exploratory` to `benchmark`. This accepts
only manifests marked `price_only_smoke` or `exploratory_smoke`, never reads
2026, labels the report `exploratory_incomplete_factors`, and never selects a
trading candidate. `--neural-epochs` overrides the default 12 epochs for LSTM
and TFT on every fold; it is useful for short CPU pilots, but the override must
be recorded when interpreting model scores. Example:

```sh
ml-research benchmark \
  --dataset-dir /private/tmp/ml-research-cftc-partial-smoke-240h \
  --output reports/ml_research_price_cot_exploratory/benchmark.json \
  --exploratory --neural-epochs 3
```

## MT5 qualification

Export helpers validate ONNX graph structure and compare probabilities with a
maximum absolute difference of `1e-4`. The MQL5 contract requires exactly one
fixed-shape float/double tensor input and a single three-class probability
tensor output. Exported models that use map/sequence outputs or dynamic tensor
dimensions fail qualification. This is especially relevant to CatBoost's
ONNX-ML export. No MQL5 ONNX Expert Advisor is enabled yet: the actual feature
width and candidate model are not known until archived feeds are supplied and
the benchmark produces a candidate.

Once an ONNX-compatible candidate exists, integrate it in a separate
tester-only EA, using a frozen feature manifest and historical joined features.
The existing Hybrid/MACD EA remains the filter-mode control. The independent
signal mode uses one position at a time, 0.5% risk, a 1.5 ATR stop, and a 2R
target. Strategy Tester reports must include real-tick coverage, 100 ms and
1,000 ms delay sensitivity, commission, spread, swaps, and equity drawdown.
