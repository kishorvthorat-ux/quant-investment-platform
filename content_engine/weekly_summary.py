"""Build a weekly Top-2 portfolio transition briefing from existing strategy outputs."""
from __future__ import annotations

import argparse
import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from content_engine.signal_video import db_connection, metric_summary, as_float

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "artifacts" / "weekly_stock_briefs"

SNAPSHOT_SQL = """
WITH recent_dates AS (
    SELECT signal_date,
           DENSE_RANK() OVER (ORDER BY signal_date DESC) AS week_no
    FROM (
        SELECT DISTINCT signal_date
        FROM analytics.strategy_signals_v2
        WHERE configuration_id = %(configuration_id)s
          AND signal_frequency = %(signal_frequency)s
    ) d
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
JOIN recent_dates rd ON rd.signal_date = s.signal_date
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
  AND rd.week_no <= 2
  AND s.signal IN ('BUY', 'HOLD', 'SELL')
ORDER BY s.signal_date DESC,
         CASE s.signal WHEN 'BUY' THEN 1 WHEN 'HOLD' THEN 2 ELSE 3 END,
         s.current_rank NULLS LAST,
         s.previous_rank NULLS LAST,
         s.symbol
"""

CHART_SQL = """
WITH daily_prices AS (
    SELECT
        qf.trade_date,
        qf.security_id,
        qf.symbol,
        mp.open,
        mp.high,
        mp.low,
        mp.close,
        mp.volume,
        AVG(mp.close) OVER (
            PARTITION BY qf.security_id
            ORDER BY qf.trade_date
            ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
        ) AS ma20,
        AVG(mp.close) OVER (
            PARTITION BY qf.security_id
            ORDER BY qf.trade_date
            ROWS BETWEEN 59 PRECEDING AND CURRENT ROW
        ) AS ma60
    FROM analytics.quant_features qf
    JOIN raw.market_prices mp
      ON mp.trade_date = qf.trade_date
     AND mp.symbol = qf.symbol
     AND mp.exchange IS NOT DISTINCT FROM qf.exchange
    WHERE qf.security_id = ANY(%(security_ids)s)
      AND qf.trade_date >= %(start_date)s - 120
)
SELECT
    trade_date, security_id, symbol,
    open, high, low, close, volume, ma20, ma60
FROM daily_prices
WHERE trade_date >= %(start_date)s
ORDER BY security_id, trade_date
"""

METRIC_KEYS = (
    "return_20d", "return_60d", "return_252d",
    "price_vs_ma20", "price_vs_ma60", "price_vs_ma252",
    "volatility_20d", "volatility_60d", "volatility_252d",
    "drawdown_252d", "rsi_14d", "atr_percent_14d",
)


def json_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def fmt_pct(value: Any) -> str:
    return "not available" if value is None else f"{float(value):+.1%}"


def fmt_num(value: Any) -> str:
    return "not available" if value is None else f"{float(value):.1f}"


def make_stock(row: dict[str, Any], latest_market_date: date | None) -> dict[str, Any]:
    metrics = metric_summary(row)
    market_as_of = row.get("market_data_as_of")
    return {
        "symbol": row["symbol"],
        "exchange": row.get("exchange"),
        "security_id": row["security_id"],
        "signal": row["signal"],
        "signal_date": json_value(row["signal_date"]),
        "execution_date": json_value(row.get("execution_date")),
        "market_data_as_of": json_value(market_as_of),
        "data_fresh": bool(latest_market_date and market_as_of == latest_market_date),
        "previous_rank": row.get("previous_rank"),
        "current_rank": row.get("current_rank"),
        "previous_weight": as_float(row.get("previous_weight")),
        "current_weight": as_float(row.get("current_weight")),
        "composite_score": as_float(row.get("current_composite_score")),
        "adjusted_close": as_float(row.get("adjusted_close")),
        "metrics": metrics,
    }


def build_narration(report: dict[str, Any]) -> str:
    previous = report["previous_portfolio"]
    transitions = report["transitions"]
    current = report["current_portfolio"]

    parts = [
        f"Welcome to the weekly Top Two portfolio review. "
        f"We are comparing the portfolio from {report['previous_signal_date']} "
        f"with the latest rebalance dated {report['signal_date']}, "
        f"scheduled for execution on {report['execution_date']}."
    ]

    parts.append("Last week's portfolio consisted of " + " and ".join(
        f"{r['symbol']} at {fmt_pct(r['current_weight'])} target weight"
        for r in previous
    ) + ".")

    for item in transitions:
        symbol = item["symbol"]
        signal = item["signal"]
        metrics = item["metrics"]
        rank = item.get("current_rank") if signal != "SELL" else item.get("previous_rank")

        if signal == "BUY":
            action = f"{symbol} is a new entry"
        elif signal == "SELL":
            action = f"{symbol} is an exit from the portfolio"
        else:
            action = f"{symbol} remains in the portfolio"

        parts.append(
            f"{action}. The current action is {signal}"
            + (f", at rank {rank}" if rank is not None else "")
            + f". Its twenty day return is {fmt_pct(metrics.get('return_20d'))}; "
            f"sixty day return is {fmt_pct(metrics.get('return_60d'))}; "
            f"price versus the sixty day moving average is {fmt_pct(metrics.get('price_vs_ma60'))}; "
            f"RSI fourteen is {fmt_num(metrics.get('rsi_14d'))}; "
            f"annualised twenty day volatility is {fmt_pct(metrics.get('volatility_20d'))}; "
            f"and 252 day drawdown is {fmt_pct(metrics.get('drawdown_252d'))}."
        )

    parts.append("The resulting portfolio for this rebalance is " + " and ".join(
        f"{r['symbol']} at {fmt_pct(r['current_weight'])} target weight"
        for r in current
    ) + ".")

    parts.append(
        f"Technical data is current through {report['market_data_as_of']}. "
        "These are outputs of the existing quantitative strategy, not personalised investment advice. "
        "Model signals are not guarantees of performance."
    )
    return " ".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configuration-id", type=int, default=2)
    parser.add_argument("--frequency", choices=("WEEKLY",), default="WEEKLY")
    parser.add_argument("--chart-lookback-days", type=int, default=180)
    parser.add_argument("--max-data-age-days", type=int, default=7)
    args = parser.parse_args()

    with db_connection() as conn:
        rows = conn.execute(SNAPSHOT_SQL, {
            "configuration_id": args.configuration_id,
            "signal_frequency": args.frequency,
        }).fetchall()

        if not rows:
            raise SystemExit("No weekly BUY/HOLD/SELL records found.")

        dates = sorted({r["signal_date"] for r in rows}, reverse=True)
        if len(dates) < 2:
            raise SystemExit("At least two weekly signal snapshots are required.")

        current_date, previous_date = dates[0], dates[1]
        current_rows = [dict(r) for r in rows if r["signal_date"] == current_date]
        previous_rows = [dict(r) for r in rows if r["signal_date"] == previous_date]

        market_dates = [
            r["latest_market_data_date"]
            for r in rows if r.get("latest_market_data_date")
        ]
        market_date = max(market_dates) if market_dates else None

        previous_actions = {
            r["security_id"]: r["signal"] for r in previous_rows
        }
        previous_portfolio_rows = [
            r for r in previous_rows if r["signal"] in ("BUY", "HOLD")
        ]
        current_portfolio_rows = [
            r for r in current_rows if r["signal"] in ("BUY", "HOLD")
        ]

        if len(previous_portfolio_rows) != 2:
            raise SystemExit(
                f"Previous snapshot {previous_date} has "
                f"{len(previous_portfolio_rows)} BUY/HOLD positions; expected exactly 2."
            )
        if len(current_portfolio_rows) != 2:
            raise SystemExit(
                f"Current snapshot {current_date} has "
                f"{len(current_portfolio_rows)} BUY/HOLD positions; expected exactly 2."
            )

        current_by_id = {r["security_id"]: r for r in current_rows}
        missing_actions = [
            r["symbol"] for r in previous_portfolio_rows
            if r["security_id"] not in current_by_id
        ]
        if missing_actions:
            raise SystemExit(
                "Current snapshot is missing actions for previous holdings: "
                + ", ".join(missing_actions)
            )

        execution_dates = {
            r.get("execution_date") for r in current_rows if r.get("execution_date")
        }
        if len(execution_dates) > 1:
            raise SystemExit("Current snapshot contains inconsistent execution dates.")
        execution_date = next(iter(execution_dates), None)

        previous_portfolio = [
            make_stock(r, market_date) for r in sorted(
                previous_portfolio_rows,
                key=lambda x: (x.get("current_rank") is None, x.get("current_rank") or 999)
            )
        ]
        transitions = [
            make_stock(r, market_date) for r in sorted(
                current_rows,
                key=lambda x: (
                    {"SELL": 0, "HOLD": 1, "BUY": 2}.get(x["signal"], 9),
                    x.get("current_rank") is None,
                    x.get("current_rank") or 999,
                    x["symbol"],
                )
            )
        ]
        current_portfolio = [
            make_stock(r, market_date) for r in sorted(
                current_portfolio_rows,
                key=lambda x: (x.get("current_rank") is None, x.get("current_rank") or 999)
            )
        ]

        # Confirm that every prior holding's current action is represented.
        for old in previous_portfolio:
            action = current_by_id[old["security_id"]]["signal"]
            if action not in ("HOLD", "SELL"):
                raise SystemExit(
                    f"Unexpected action {action} for previous holding {old['symbol']}."
                )

        selected_ids = list(dict.fromkeys(
            item["security_id"] for item in transitions
        ))
        chart_rows = conn.execute(CHART_SQL, {
            "security_ids": selected_ids,
            "start_date": (market_date or date.today()) - timedelta(days=args.chart_lookback_days),
        }).fetchall() if selected_ids else []

    chart_history: dict[str, list[dict[str, Any]]] = {}
    id_to_symbol = {item["security_id"]: item["symbol"] for item in transitions}
    for row in chart_rows:
        symbol = id_to_symbol.get(row["security_id"])
        if symbol:
            chart_history.setdefault(symbol, []).append({
                "date": json_value(row["trade_date"]),
                "open": as_float(row["open"]),
                "high": as_float(row["high"]),
                "low": as_float(row["low"]),
                "close": as_float(row["close"]),
                "volume": int(row["volume"]) if row.get("volume") is not None else None,
                "ma20": as_float(row["ma20"]),
                "ma60": as_float(row["ma60"]),
            })

    today = date.today()
    signal_age = (today - current_date).days
    market_age = (today - market_date).days if market_date else None
    is_fresh = bool(
        market_date
        and 0 <= signal_age <= args.max_data_age_days
        and 0 <= market_age <= args.max_data_age_days
    )
    stale_symbols = [r["symbol"] for r in transitions if not r["data_fresh"]]

    report = {
        "report_type": "WEEKLY_PORTFOLIO_TRANSITION",
        "generated_at": datetime.now().astimezone().isoformat(),
        "run_date": today.isoformat(),
        "configuration_id": args.configuration_id,
        "strategy_id": current_rows[0].get("strategy_id"),
        "signal_frequency": args.frequency,
        "previous_signal_date": json_value(previous_date),
        "signal_date": json_value(current_date),
        "execution_date": json_value(execution_date),
        "market_data_as_of": json_value(market_date),
        "freshness": {
            "is_fresh": is_fresh,
            "max_data_age_days": args.max_data_age_days,
            "signal_age_days": signal_age,
            "market_data_age_days": market_age,
            "status": "FRESH" if is_fresh else "STALE_OR_MISSING",
        },
        "previous_portfolio": previous_portfolio,
        "transitions": transitions,
        "current_portfolio": current_portfolio,
        "transition_counts": {
            signal: sum(1 for item in transitions if item["signal"] == signal)
            for signal in ("BUY", "HOLD", "SELL")
        },
        "stale_transition_symbols": stale_symbols,
        "chart_history": chart_history,
        "narration": "",
        "video_status": "NOT_RENDERED",
    }
    report["narration"] = build_narration(report)

    output_dir = OUTPUT_ROOT / today.isoformat()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "weekly_summary.json"
    json_path.write_text(json.dumps(report, indent=2, default=json_value), encoding="utf-8")

    csv_path = output_dir / "weekly_stocks.csv"
    columns = [
        "symbol", "exchange", "signal", "signal_date", "execution_date",
        "previous_rank", "current_rank", "previous_weight", "current_weight",
        "composite_score", "adjusted_close", *METRIC_KEYS, "market_data_as_of",
        "data_fresh",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for item in transitions:
            flat = {k: item.get(k) for k in columns}
            flat.update(item["metrics"])
            writer.writerow(flat)

    print(f"Weekly transition report: {json_path}")
    print(f"Transition stock list: {csv_path}")
    print(f"Previous portfolio ({previous_date}): "
          + ", ".join(r["symbol"] for r in previous_portfolio))
    print(f"Current actions: BUY {report['transition_counts']['BUY']} | "
          f"HOLD {report['transition_counts']['HOLD']} | "
          f"SELL {report['transition_counts']['SELL']}")
    print(f"Current portfolio ({current_date}): "
          + ", ".join(r["symbol"] for r in current_portfolio))
    print(f"Market data: {market_date} | Freshness: {report['freshness']['status']}")
    if stale_symbols:
        print("Stale transition stock data: " + ", ".join(stale_symbols))
    if not is_fresh:
        print("WARNING: renderer will refuse publication unless --allow-stale is supplied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
