# Weekly stock summary video

The weekly video is a presentation layer over the existing model outputs. It does not calculate new signals or place orders.

## Inputs

- Weekly BUY/HOLD/SELL classifications: `analytics.strategy_signals_v2`
- Technical indicators and historical chart series: `analytics.quant_features`
- Default model configuration: `2` (`M_RD_504010_V2`)
- Frequency: `WEEKLY`

## Generate the weekly report

Run from the repository root after activating the project's Python environment and confirming the `POSTGRES_*` variables in `.env`:

```bash
python -m content_engine.weekly_summary --configuration-id 2 --frequency WEEKLY
```

Creates:

- `artifacts/weekly_stock_briefs/YYYY-MM-DD/weekly_summary.json`
- `artifacts/weekly_stock_briefs/YYYY-MM-DD/weekly_stocks.csv`

The CSV contains the full model universe. Video highlights are the top two stocks in each BUY/HOLD/SELL bucket, ranked using the model's existing rank fields. Stocks whose latest feature row does not match the platform's latest market-data date are excluded from video highlights and counted in the report.

The report marks data stale when either the signal date or latest market-data date is more than seven calendar days old. This is a conservative calendar-age guard, not an exchange trading-calendar calculation.

## Render both video formats

```bash
python -m content_engine.render_weekly_video artifacts/weekly_stock_briefs/YYYY-MM-DD/weekly_summary.json
```

Creates:

- `rendered/weekly_summary_16x9.mp4` — landscape YouTube briefing
- `rendered/weekly_summary_9x16.mp4` — portrait version

Animated stock charts progressively draw adjusted close, 20-day moving average and 60-day moving average. Technical metrics shown alongside the chart come directly from `analytics.quant_features`.

The renderer refuses stale/missing data by default. `--allow-stale` is only for visual testing; it does not make the report current.

## Important

- Refresh market data and run the existing dbt/model pipeline before generating a production report.
- Review the generated CSV and JSON before publishing.
- Publishing to YouTube is intentionally not automated by this step.
- Model signals are educational model outputs, not personalised investment advice.
