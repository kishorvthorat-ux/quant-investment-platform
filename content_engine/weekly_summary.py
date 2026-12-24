"""Build a weekly BUY/HOLD/SELL briefing from the existing model outputs.

This module does not create trading signals. It consumes the configured weekly
signal rows and quant_features, writes a complete stock-level CSV/JSON report,
and stores chart history for the highest-ranked names in each bucket.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from content_engine.signal_video import SIGNAL_SQL, db_connection, metric_summary, as_float

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "artifacts" / "weekly_stock_briefs"
CHART_SQL = """
SELECT trade_date, security_id, symbol, adjusted_close,
       moving_avg_20d, moving_avg_60d
FROM analytics.quant_features
WHERE security_id = ANY(%(security_ids)s)
  AND trade_date >= %(start_date)s
ORDER BY security_id, trade_date
"""


def json_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def is_stock_fresh(row: dict[str, Any], latest_market_date: date | None) -> bool:
    return bool(latest_market_date and row.get("market_data_as_of") == latest_market_date)


def sort_bucket(rows: list[dict[str, Any]], signal: str) -> list[dict[str, Any]]:
    if signal == "SELL":
        return sorted(rows, key=lambda r: (
            r.get("previous_rank") is None,
            r.get("previous_rank") or 10**9,
            r["symbol"],
        ))
    return sorted(rows, key=lambda r: (
        r.get("current_rank") is None,
        r.get("current_rank") or 10**9,
        -(r.get("composite_score") or 0.0),
        r["symbol"],
    ))


def build_narration(report: dict[str, Any]) -> str:
    counts = report["counts"]
    parts = [
        f"Welcome to the weekly Quant Signal Brief for the week ending {report['signal_date']}. "
        f"This model universe contains {report['universe_count']} stocks; {report['fresh_universe_count']} have current technical data and are included in the video highlights. "
        f"The model generated {counts['BUY']} buy signals, {counts['HOLD']} hold signals, "
        f"and {counts['SELL']} sell signals."
    ]
    for signal in ("BUY", "HOLD", "SELL"):
        label = {"BUY": "Buy opportunities", "HOLD": "Hold positions", "SELL": "Sell signals"}[signal]
        rows = report["highlights"][signal]
        if not rows:
            parts.append(f"There are no {label.lower()} in this model run.")
            continue
        parts.append(label + ".")
        for row in rows:
            m = row["metrics"]
            parts.append(
                f"{row['symbol']}, rank {row.get('current_rank') if signal != 'SELL' else row.get('previous_rank')}. "
                f"Twenty day return {fmt_pct(m.get('return_20d'))}; "
                f"sixty day return {fmt_pct(m.get('return_60d'))}; "
                f"price versus sixty day average {fmt_pct(m.get('price_vs_ma60'))}; "
                f"RSI fourteen {fmt_num(m.get('rsi_14d'))}; "
                f"annualised twenty day volatility {fmt_pct(m.get('volatility_20d'))}."
            )
    parts.append(
        f"Technical data is current through {report['market_data_as_of']}. "
        "These classifications are outputs of the stated quantitative strategy, not personalised advice. "
        "A model signal is not a guarantee of performance. Review the underlying data and your own risk limits."
    )
    return " ".join(parts)


def fmt_pct(value: Any) -> str:
    return "not available" if value is None else f"{float(value):+.1%}"


def fmt_num(value: Any) -> str:
    return "not available" if value is None else f"{float(value):.1f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configuration-id", type=int, default=2)
    parser.add_argument("--frequency", choices=("WEEKLY",), default="WEEKLY")
    parser.add_argument("--highlights-per-bucket", type=int, default=2)
    parser.add_argument("--chart-lookback-days", type=int, default=180)
    parser.add_argument("--max-data-age-days", type=int, default=7)
    args = parser.parse_args()

    with db_connection() as conn:
        rows = conn.execute(SIGNAL_SQL, {
            "configuration_id": args.configuration_id,
            "signal_frequency": args.frequency,
        }).fetchall()

        if not rows:
            raise SystemExit("No BUY/HOLD/SELL rows found for the selected model configuration.")

        signal_date = max(r["signal_date"] for r in rows)
        market_dates = [r.get("latest_market_data_date") for r in rows if r.get("latest_market_data_date")]
        market_date = max(market_dates) if market_dates else None
        signal_age = (date.today() - signal_date).days
        market_age = (date.today() - market_date).days if market_date else None
        freshness = {
            "is_fresh": bool(market_date and signal_age <= args.max_data_age_days
                             and market_age <= args.max_data_age_days),
            "max_data_age_days": args.max_data_age_days,
            "signal_age_days": signal_age,
            "market_data_age_days": market_age,
            "status": "FRESH" if (market_date and signal_age <= args.max_data_age_days
                                  and market_age <= args.max_data_age_days) else "STALE_OR_MISSING",
        }

        buckets: dict[str, list[dict[str, Any]]] = {"BUY": [], "HOLD": [], "SELL": []}
        for source in rows:
            row = dict(source)
            metrics = metric_summary(row)
            item = {
                "symbol": row["symbol"],
                "exchange": row.get("exchange"),
                "security_id": row["security_id"],
                "signal": row["signal"],
                "signal_date": json_value(row["signal_date"]),
                "execution_date": json_value(row.get("execution_date")),
                "market_data_as_of": json_value(row.get("market_data_as_of")),
                "data_fresh": is_stock_fresh(row, market_date),
                "current_rank": row.get("current_rank"),
                "previous_rank": row.get("previous_rank"),
                "composite_score": as_float(row.get("current_composite_score")),
                "current_weight": as_float(row.get("current_weight")),
                "previous_weight": as_float(row.get("previous_weight")),
                "metrics": metrics,
            }
            buckets[row["signal"]].append(item)

        total_buckets = {signal: sort_bucket(bucket, signal) for signal, bucket in buckets.items()}
        # Keep the complete model universe in the CSV, but only surface stocks whose
        # feature row matches the platform's latest market-data date in video highlights.
        buckets = {
            signal: sort_bucket([item for item in total_buckets[signal] if item["data_fresh"]], signal)
            for signal in total_buckets
        }
        highlights = {
            signal: bucket[:args.highlights_per_bucket]
            for signal, bucket in buckets.items()
        }
        selected_ids = list(dict.fromkeys(
            item["security_id"]
            for signal in ("BUY", "HOLD", "SELL")
            for item in highlights[signal]
        ))
        chart_rows = conn.execute(CHART_SQL, {
            "security_ids": selected_ids,
            "start_date": (market_date or date.today()) - timedelta(days=args.chart_lookback_days),
        }).fetchall() if selected_ids else []

    chart_history: dict[str, list[dict[str, Any]]] = {}
    id_to_symbol = {item["security_id"]: item["symbol"] for group in highlights.values() for item in group}
    for r in chart_rows:
        symbol = id_to_symbol.get(r["security_id"])
        if symbol:
            chart_history.setdefault(symbol, []).append({
                "date": json_value(r["trade_date"]),
                "close": as_float(r["adjusted_close"]),
                "ma20": as_float(r["moving_avg_20d"]),
                "ma60": as_float(r["moving_avg_60d"]),
            })

    run_date = date.today().isoformat()
    output_dir = OUTPUT_ROOT / run_date
    output_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "report_type": "WEEKLY_MODEL_STOCK_SUMMARY",
        "generated_at": datetime.now().astimezone().isoformat(),
        "run_date": run_date,
        "configuration_id": args.configuration_id,
        "strategy_id": rows[0].get("strategy_id"),
        "signal_frequency": args.frequency,
        "signal_date": json_value(signal_date),
        "market_data_as_of": json_value(market_date),
        "freshness": freshness,
        "universe_count": sum(len(v) for v in total_buckets.values()),
        "fresh_universe_count": sum(len(v) for v in buckets.values()),
        "counts": {k: len(v) for k, v in buckets.items()},
        "total_counts": {k: len(v) for k, v in total_buckets.items()},
        "stale_stock_count": sum(1 for group in total_buckets.values() for item in group if not item["data_fresh"]),
        "stocks": [item for signal in ("BUY", "HOLD", "SELL") for item in total_buckets[signal]],
        "highlights": highlights,
        "chart_history": chart_history,
        "narration": "",
        "video_status": "NOT_RENDERED",
    }
    report["narration"] = build_narration(report)
    json_path = output_dir / "weekly_summary.json"
    json_path.write_text(json.dumps(report, indent=2, default=json_value), encoding="utf-8")

    csv_path = output_dir / "weekly_stocks.csv"
    columns = ["symbol", "exchange", "signal", "signal_date", "execution_date",
               "current_rank", "previous_rank", "composite_score", "current_weight",
               "return_20d", "return_60d", "return_252d", "price_vs_ma20",
               "price_vs_ma60", "price_vs_ma252", "volatility_20d",
               "drawdown_252d", "rsi_14d", "atr_percent_14d"]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for item in report["stocks"]:
            flat = {k: item.get(k) for k in columns if k != "return_20d"}
            flat.update(item["metrics"])
            writer.writerow({k: flat.get(k) for k in columns})

    print(f"Weekly report: {json_path}")
    print(f"Complete stock list: {csv_path}")
    print(f"Model universe: {report['universe_count']} | Fresh for video: {report['fresh_universe_count']} | "
          f"BUY {report['counts']['BUY']} | HOLD {report['counts']['HOLD']} | SELL {report['counts']['SELL']}")
    print(f"Excluded from video due to stale per-stock features: {report['stale_stock_count']}")
    print(f"Signal date: {report['signal_date']} | Market data: {report['market_data_as_of']} | "
          f"Freshness: {freshness['status']}")
    if not freshness["is_fresh"]:
        print("WARNING: stale/missing data. The renderer will refuse publication unless --allow-stale is supplied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
