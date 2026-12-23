"""Create factual short-video scripts from the existing dbt signal models.

This module does not calculate trading signals and never places orders.
It reads analytics.strategy_signals_v2 and analytics.quant_features.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
OUTPUT_ROOT = ROOT / "artifacts" / "signal_videos"

SIGNAL_SQL = """
WITH latest_signal AS (
    SELECT MAX(signal_date) AS signal_date
    FROM analytics.strategy_signals_v2
    WHERE configuration_id = %(configuration_id)s
      AND signal_frequency = %(signal_frequency)s
),
latest_market AS (
    SELECT MAX(trade_date) AS latest_market_data_date
    FROM analytics.quant_features
)
SELECT
    s.signal_date,
    s.execution_date,
    s.security_id,
    s.symbol,
    s.exchange,
    s.configuration_id,
    s.strategy_id,
    s.signal_frequency,
    s.previous_rank,
    s.current_rank,
    s.previous_weight,
    s.current_weight,
    s.current_composite_score,
    s.signal,
    q.trade_date AS market_data_as_of,
    lm.latest_market_data_date,
    q.adjusted_close,
    q.return_20d,
    q.return_60d,
    q.return_252d,
    q.price_vs_ma20,
    q.price_vs_ma60,
    q.price_vs_ma252,
    q.volatility_20d,
    q.volatility_60d,
    q.volatility_252d,
    q.drawdown_252d,
    q.rsi_14d,
    q.atr_percent_14d
FROM analytics.strategy_signals_v2 s
JOIN latest_signal ls ON s.signal_date = ls.signal_date
LEFT JOIN LATERAL (
    SELECT *
    FROM analytics.quant_features qf
    WHERE qf.security_id = s.security_id
    ORDER BY qf.trade_date DESC
    LIMIT 1
) q ON TRUE
CROSS JOIN latest_market lm
WHERE s.configuration_id = %(configuration_id)s
  AND s.signal_frequency = %(signal_frequency)s
  AND s.signal IN ('BUY', 'SELL', 'HOLD')
ORDER BY
    CASE s.signal WHEN 'BUY' THEN 1 WHEN 'SELL' THEN 2 ELSE 3 END,
    s.current_rank NULLS LAST,
    s.symbol
"""

def db_connection():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5434"),
        dbname=os.getenv("POSTGRES_DB", "quant_platform"),
        user=os.getenv("POSTGRES_USER", "quant_user"),
        password=os.getenv("POSTGRES_PASSWORD"),
        row_factory=dict_row,
    )

def as_float(value: Any) -> float | None:
    return None if value is None else float(value)

def pct(value: Any) -> str:
    number = as_float(value)
    return "not available" if number is None else f"{number:+.1%}"

def metric_summary(row: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "adjusted_close", "return_20d", "return_60d", "return_252d",
        "price_vs_ma20", "price_vs_ma60", "price_vs_ma252",
        "volatility_20d", "volatility_60d", "volatility_252d",
        "drawdown_252d", "rsi_14d", "atr_percent_14d",
    )
    return {key: as_float(row.get(key)) for key in keys}

def build_script(row: dict[str, Any]) -> str:
    symbol = row["symbol"]
    signal = row["signal"]
    signal_date = row["signal_date"]
    execution_date = row.get("execution_date")
    rank = row.get("current_rank")
    previous_rank = row.get("previous_rank")
    score = as_float(row.get("current_composite_score"))
    metrics = metric_summary(row)

    if signal == "BUY":
        opening = f"The model generated a BUY signal for {symbol}."
        action_reason = (
            f"It has entered the strategy's selected portfolio"
            + (f" at rank {rank}" if rank is not None else "")
            + "."
        )
    elif signal == "SELL":
        opening = f"The model generated a SELL signal for {symbol}."
        action_reason = (
            "It is no longer in the strategy's selected portfolio at this rebalance. "
            "This is a model portfolio exit signal, not a claim about the company's fundamentals."
        )
    else:
        opening = f"The model generated a HOLD signal for {symbol}."
        action_reason = (
            f"It remains in the selected portfolio"
            + (f" at rank {rank}" if rank is not None else "")
            + ". A HOLD means it remains selected by this strategy; it is not a guarantee against losses."
        )

    rank_context = ""
    if rank is not None and previous_rank is not None:
        change = previous_rank - rank
        if change > 0:
            rank_context = f"Its rank improved by {change} places from {previous_rank} to {rank}. "
        elif change < 0:
            rank_context = f"Its rank moved down by {abs(change)} places from {previous_rank} to {rank}. "
        else:
            rank_context = f"Its rank remained unchanged at {rank}. "

    score_context = (
        f"The composite relative score is {score:.3f}. "
        if score is not None else ""
    )

    evidence = []
    if metrics["return_20d"] is not None:
        evidence.append(f"the 20-day return is {pct(metrics['return_20d'])}")
    if metrics["return_60d"] is not None:
        evidence.append(f"the 60-day return is {pct(metrics['return_60d'])}")
    if metrics["price_vs_ma60"] is not None:
        relation = "above" if metrics["price_vs_ma60"] >= 0 else "below"
        evidence.append(f"price is {pct(abs(metrics['price_vs_ma60']))} {relation} its 60-day moving average")
    if metrics["volatility_20d"] is not None:
        evidence.append(f"annualised 20-day volatility is {pct(metrics['volatility_20d'])}")
    if metrics["drawdown_252d"] is not None:
        evidence.append(f"the drawdown from its 252-day high is {pct(metrics['drawdown_252d'])}")

    evidence_text = (
        "The supporting data shows " + "; ".join(evidence) + ". "
        if evidence else
        "Supporting price and feature data was unavailable for this signal date. "
    )

    execution_text = (
        f"The model's next eligible execution date is {execution_date}. "
        if execution_date else
        "The model has not supplied a next execution date. "
    )
    market_as_of = row.get("market_data_as_of")
    market_text = (
        f"The latest available technical indicators for this stock are through {market_as_of}. "
        if market_as_of else ""
    )

    return (
        f"{opening} {action_reason} {rank_context}{score_context}"
        f"{evidence_text}{execution_text}"
        f"This signal was generated on {signal_date}. {market_text}"
        "This is an educational summary of a quantitative model, not personalised investment advice. "
        "Past backtests do not guarantee future results."
    )

def persist_job(conn, row: dict[str, Any], script: str, metrics: dict[str, Any]) -> int:
    sql = """
    INSERT INTO content.signal_video_jobs (
        configuration_id, strategy_id, signal_frequency, signal_date,
        execution_date, market_data_as_of, security_id, symbol, exchange,
        signal, current_rank, previous_rank, previous_weight, current_weight,
        composite_score, metrics, script_text, status, updated_at
    ) VALUES (
        %(configuration_id)s, %(strategy_id)s, %(signal_frequency)s, %(signal_date)s,
        %(execution_date)s, %(market_data_as_of)s, %(security_id)s, %(symbol)s, %(exchange)s,
        %(signal)s, %(current_rank)s, %(previous_rank)s, %(previous_weight)s, %(current_weight)s,
        %(current_composite_score)s, %(metrics)s::jsonb, %(script_text)s, 'SCRIPTED', NOW()
    )
    ON CONFLICT (configuration_id, strategy_id, signal_frequency, signal_date, symbol)
    DO UPDATE SET
        execution_date = EXCLUDED.execution_date,
        market_data_as_of = EXCLUDED.market_data_as_of,
        signal = EXCLUDED.signal,
        current_rank = EXCLUDED.current_rank,
        previous_rank = EXCLUDED.previous_rank,
        previous_weight = EXCLUDED.previous_weight,
        current_weight = EXCLUDED.current_weight,
        composite_score = EXCLUDED.composite_score,
        metrics = EXCLUDED.metrics,
        script_text = EXCLUDED.script_text,
        status = CASE
            WHEN content.signal_video_jobs.status IN ('APPROVED', 'PUBLISHED')
            THEN content.signal_video_jobs.status
            ELSE 'SCRIPTED'
        END,
        updated_at = NOW()
    RETURNING job_id
    """
    payload = dict(row)
    payload["metrics"] = json.dumps(metrics, default=str)
    payload["script_text"] = script
    result = conn.execute(sql, payload).fetchone()
    return int(result["job_id"])

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--configuration-id", type=int,
                        default=int(os.getenv("SIGNAL_VIDEO_CONFIGURATION_ID", "2")))
    parser.add_argument("--frequency", choices=("WEEKLY", "MONTHLY", "LONG_TERM"),
                        default=os.getenv("SIGNAL_VIDEO_FREQUENCY", "WEEKLY"))
    parser.add_argument("--no-db-write", action="store_true",
                        help="Write JSON scripts only; do not persist job rows.")
    args = parser.parse_args()

    params = {
        "configuration_id": args.configuration_id,
        "signal_frequency": args.frequency,
    }
    with db_connection() as conn:
        rows = conn.execute(SIGNAL_SQL, params).fetchall()
        if not rows:
            print("No eligible signals found. No video scripts were created.")
            return 0

        run_date = date.today().isoformat()
        output_dir = OUTPUT_ROOT / run_date
        output_dir.mkdir(parents=True, exist_ok=True)

        manifest = []
        skipped_stale = 0
        for row in rows:
            if (
                row.get("market_data_as_of") is None
                or row.get("latest_market_data_date") is None
                or row["market_data_as_of"] != row["latest_market_data_date"]
            ):
                skipped_stale += 1
                print(
                    f"Skipping {row['symbol']}: latest symbol data "
                    f"{row.get('market_data_as_of')} does not match "
                    f"platform data date {row.get('latest_market_data_date')}."
                )
                continue

            script = build_script(row)
            metrics = metric_summary(row)
            slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in row["symbol"]).strip("-")
            filename = f"{row['signal_date']}_{slug}_{row['signal'].lower()}.json"
            payload = {
                "job_id": None,
                "symbol": row["symbol"],
                "exchange": row["exchange"],
                "signal": row["signal"],
                "signal_date": str(row["signal_date"]),
                "execution_date": str(row["execution_date"]) if row.get("execution_date") else None,
                "market_data_as_of": str(row["market_data_as_of"]) if row.get("market_data_as_of") else None,
                "configuration_id": row["configuration_id"],
                "strategy_id": row["strategy_id"],
                "signal_frequency": row["signal_frequency"],
                "current_rank": row["current_rank"],
                "previous_rank": row["previous_rank"],
                "composite_score": as_float(row["current_composite_score"]),
                "metrics": metrics,
                "script": script,
                "generated_at": datetime.now().astimezone().isoformat(),
                "video_status": "SCRIPTED_NOT_RENDERED",
            }
            if not args.no_db_write:
                payload["job_id"] = persist_job(conn, row, script, metrics)
            (output_dir / filename).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
            manifest.append(payload)

        (output_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, default=str), encoding="utf-8"
        )
        print(f"Created {len(manifest)} script(s) in {output_dir}; skipped {skipped_stale} stale/missing-data signal(s).")
        print("These are scripts only; video rendering and publishing require separate approval steps.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
