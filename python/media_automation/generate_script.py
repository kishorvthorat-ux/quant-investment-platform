"""Create a fact-bound English video script from a reviewed JSON research brief.

This utility deliberately does not invent market statistics or call a paid AI API.
The JSON input must contain the figures and caveats that may be stated in the video.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def required(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if value is None or str(value).strip() == "":
        raise ValueError(f"Missing required field: {key}")
    return str(value).strip()


def build_script(data: dict[str, Any]) -> str:
    topic = required(data, "topic")
    as_of = required(data, "as_of_date")
    source = required(data, "data_source")
    summary = required(data, "summary")
    metrics = data.get("metrics", {})
    caveats = data.get("limitations", [])
    if not isinstance(metrics, dict):
        raise ValueError("'metrics' must be a JSON object")
    if not isinstance(caveats, list):
        raise ValueError("'limitations' must be a JSON array")

    metric_lines = "\n".join(
        f"- **{key.replace('_', ' ').title()}:** {value}"
        for key, value in metrics.items()
    ) or "- No performance metrics supplied. This video will remain qualitative."

    caveat_lines = "\n".join(f"- {item}" for item in caveats) or "- Results depend on the supplied data and assumptions."

    return f"""# {topic}

> Research date: {as_of} | Source: {source}
> Editorial status: DRAFT — verify every figure before publishing.

## Opening
Today we're examining {topic.lower()}. This is an educational review of a systematic process, not a promise of future returns or a recommendation to buy or sell a security.

## What the research says
{summary}

## Key figures
{metric_lines}

## What these figures do — and do not — tell us
These figures describe the supplied research period and methodology. Historical or backtested performance is not a forecast. Transaction costs, taxes, liquidity, survivorship bias, look-ahead bias and changing market conditions can materially affect real-world outcomes.

## Limitations and disclosures
{caveat_lines}

## Closing
The useful question is not whether a strategy performed well once, but whether its rules are transparent, its risks are understood and its results can be independently reproduced. Subscribe for more evidence-led quantitative trading research.

---
**Pre-publication checklist**
- [ ] Confirm source data and as-of date.
- [ ] Reconcile every number to the research snapshot.
- [ ] Label backtest, paper-trading and live results correctly.
- [ ] Include costs, benchmark and drawdown where applicable.
- [ ] Human editorial approval completed.
- [ ] Confirm no individualized investment advice or unsupported return claims.
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path, help="Reviewed research brief JSON")
    parser.add_argument("--output", required=True, type=Path, help="Output Markdown script")
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    script = build_script(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(script, encoding="utf-8")
    print(f"Created draft script: {args.output}")


if __name__ == "__main__":
    main()
