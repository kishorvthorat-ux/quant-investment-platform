# Trading Signals + YouTube Automation

## Confirmed operating decisions
- Broker: undecided; broker adapter remains unimplemented.
- Trading mode: signals only. No order placement or broker credentials.
- Channel: faceless English.
- Tool budget: INR 0–2,000/month; prefer local/open-source tools.
- Human approval: required for signal publication and every video upload.

## Architecture
The existing quant platform remains the source of truth for market data, strategy configurations, backtests and portfolio analytics. A separate `media` PostgreSQL schema stores research snapshots, topics, scripts, production jobs, YouTube upload metadata and analytics.

Trading and media execution are isolated. Media failures cannot trigger or alter trading logic. This first increment does not modify existing strategy code or Dagster schedules.

## First increment
1. Apply `sql/11_create_media_automation.sql` to the existing database.
2. Produce a reviewed research brief JSON from an approved quant report.
3. Run `python python/media_automation/generate_script.py --input python/media_automation/example_research_brief.json --output output/video_script.md`.
4. Review the draft and reconcile every metric against its source before recording/rendering.

## Next increments
- Add a read-only adapter that exports approved strategy/backtest metrics into `media.research_snapshots`.
- Add a Streamlit Media Studio page for topic/script review and approval.
- Add local chart and video rendering (FFmpeg); optional local TTS can be evaluated after confirming acceptable English voice quality.
- Add YouTube OAuth and uploads only after manual approval. Start with private uploads.
- Add YouTube analytics ingestion.

## Guardrails
- No live trading or order API integration in this phase.
- Never put API keys, OAuth tokens or database passwords in Git.
- Every performance statement must include source, as-of date, evaluation period and whether it is backtest, paper or live.
- Do not present backtest returns as realized returns.
- Keep human review before public publishing.
- Validate rights and licensing for all music, footage, fonts and generated assets.
- Review applicable Indian securities-market, broker and YouTube policies before publishing signals or monetized financial content.

## Low-cost tool choices
- Python + PostgreSQL + existing Dagster/Streamlit.
- FFmpeg for local rendering.
- Locally installed TTS only if quality is adequate; otherwise defer voice generation rather than add recurring cost.
- YouTube Data API for upload/metadata after OAuth setup; quota and API compliance must be checked before automation.
