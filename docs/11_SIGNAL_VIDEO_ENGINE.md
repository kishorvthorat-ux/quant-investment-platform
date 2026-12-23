# Signal-to-Video Engine — MVP

## Objective

Generate one short, faceless English video for each eligible symbol in the latest signal batch from the existing quantitative strategy. The content layer consumes the current signal outputs; it does not calculate a second strategy or submit broker orders.

## Existing model integration

The current dbt model `analytics.strategy_signals_v2` is the source of truth. It exposes:

- signal date and next eligible execution date
- security, symbol and exchange
- strategy and immutable configuration ID
- signal frequency
- previous/current rank and portfolio weight
- current composite score
- BUY / SELL / HOLD classification

The explanation layer joins the latest available row per stock from `analytics.quant_features` for momentum returns, price-vs-moving-average, volatility, RSI and 252-day drawdown. The script keeps the original signal date separate from the latest technical-data date. It skips a stock if its latest feature date does not match the platform's latest feature date. The V2 factor model is a cross-sectional relative scoring model; its composite score is not a probability or price target.

## Important signal semantics

- BUY: the security entered the strategy's selected portfolio at the latest scheduled rebalance.
- HOLD: it remains selected at that rebalance.
- SELL: it was selected previously and is no longer selected.
- These are model portfolio transitions, not broker orders.
- The existing V2 baseline is weekly. A daily content run may report the latest weekly signal, but must show its actual signal date and must not call it a new daily signal.
- Do not publish when there is no valid signal row or required market data is stale/missing.
- The next execution date is the model's planned next eligible trading date, not proof that an order was executed.

## Components

- `content_engine/signal_video.py`: queries the latest signal batch, builds deterministic scripts, persists job metadata and writes JSON manifests.
- `content_engine/render_video.py`: creates a 9:16 MP4 with English neural voiceover and evidence/disclaimer slides.
- `sql/11_create_signal_video_engine.sql`: additive content job ledger.
- `content_engine/requirements-video.txt`: optional video-only Python dependencies.

## Setup

1. Apply `sql/11_create_signal_video_engine.sql` once to the existing `quant_platform` database.
2. Install video dependencies in the project virtual environment:
   `pip install -r content_engine/requirements-video.txt`
3. Install FFmpeg and FFprobe using the operating system package manager; confirm `ffmpeg -version` and `ffprobe -version`. The Edge TTS voice generation step requires internet access.
4. Ensure the existing daily market-data + dbt build has completed successfully.
5. Set `SIGNAL_VIDEO_CONFIGURATION_ID=2` and `SIGNAL_VIDEO_FREQUENCY=WEEKLY` in `.env` (or pass CLI arguments). The default configuration ID reflects the repository's documented V2 baseline; verify it against your local database before the first run. Override it if your current validated configuration differs.

## Run

Generate scripts and persist jobs:

```bash
python content_engine/signal_video.py --configuration-id 2 --frequency WEEKLY
```

Generate scripts without database writes:

```bash
python content_engine/signal_video.py --configuration-id 2 --frequency WEEKLY --no-db-write
```

Render one JSON script:

```bash
python content_engine/render_video.py artifacts/signal_videos/YYYY-MM-DD/YYYY-MM-DD_SYMBOL_buy.json
```

The renderer writes an MP4 beside the JSON file unless `--output` is supplied. Narration duration is used to time the slides so the voiceover is not cut short.

## Human approval and publishing

MVP stops at local MP4 creation. YouTube upload is intentionally not automated yet. Review the signal date, execution date, market-data date, script accuracy, audio, chart/metrics and disclaimer before publishing. Do not describe a backtest as live performance.

## Current limitations / next integration steps

- The job currently reads the latest available signal date for the selected configuration and frequency. It does not create a new daily signal.
- Dagster now includes a `signal_video_scripts` asset dependent on the dbt signal build. It generates scripts and a manifest daily under the existing `daily_quant_pipeline` schedule after the dbt asset. Rendering remains a manual CLI step until the local smoke test confirms FFmpeg/FFprobe and TTS dependencies are available.
- The Streamlit approval queue and YouTube API publishing are later phases.
- A later enhancement should include factor-group score contributions and an explicit market-calendar-based stale-data threshold. The current freshness guard requires each selected stock's latest feature date to equal the platform's latest feature date.
- No broker API or order execution is part of this MVP.
