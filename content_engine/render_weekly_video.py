"""Render weekly model stock brief in landscape and portrait with animated price charts."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import shutil
import subprocess
from pathlib import Path
from textwrap import wrap

import edge_tts
from PIL import Image, ImageDraw, ImageFont

BG = (13, 22, 38)
PANEL = (24, 39, 61)
WHITE = (245, 248, 252)
MUTED = (171, 185, 202)
GREEN = (37, 190, 125)
RED = (231, 83, 83)
BLUE = (78, 148, 235)


def font(size: int, bold: bool = False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def pct(v):
    return "N/A" if v is None else f"{float(v):+.1%}"


def num(v):
    return "N/A" if v is None else f"{float(v):.1f}"


def wrap_text(draw, text, x, y, fnt, fill, max_width, line_gap):
    for paragraph in str(text).split("\n"):
        words, line = paragraph.split(), ""
        for word in words:
            candidate = (line + " " + word).strip()
            if draw.textbbox((0, 0), candidate, font=fnt)[2] <= max_width:
                line = candidate
            else:
                draw.text((x, y), line, font=fnt, fill=fill)
                y += fnt.size + line_gap
                line = word
        if line:
            draw.text((x, y), line, font=fnt, fill=fill)
            y += fnt.size + line_gap
    return y


def canvas(size):
    w, h = size
    im = Image.new("RGB", size, BG)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((int(w*.045), int(h*.045), int(w*.955), int(h*.13)),
                        radius=int(w*.025), fill=PANEL)
    d.text((int(w*.075), int(h*.075)), "QUANT SIGNAL BRIEF  |  WEEKLY MODEL REVIEW",
           font=font(int(w*.022), True), fill=MUTED)
    d.text((int(w*.05), int(h*.955)), "MODEL-GENERATED • NOT PERSONALISED INVESTMENT ADVICE",
           font=font(int(w*.012), True), fill=MUTED)
    return im


def render_text_slide(path: Path, size, title, tag, body, accent=BLUE):
    w, h = size
    im = canvas(size)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((int(w*.05), int(h*.18), int(w*.95), int(h*.34)),
                        radius=int(w*.03), fill=accent)
    d.text((int(w*.08), int(h*.225)), tag, font=font(int(w*.045), True), fill="white")
    wrap_text(d, title, int(w*.06), int(h*.40), font(int(w*.045), True),
              WHITE, int(w*.86), int(h*.012))
    wrap_text(d, body, int(w*.06), int(h*.56), font(int(w*.026)),
              MUTED, int(w*.86), int(h*.014))
    im.save(path)


def chart_frame(path: Path, size, symbol, signal, series, progress, metrics):
    w, h = size
    im = canvas(size)
    d = ImageDraw.Draw(im)
    accent = GREEN if signal == "BUY" else RED if signal == "SELL" else BLUE
    d.text((int(w*.06), int(h*.17)), f"{symbol}  |  {signal}",
           font=font(int(w*.04), True), fill=accent)
    chart = (int(w*.09), int(h*.29), int(w*.91), int(h*.69))
    x0, y0, x1, y1 = chart
    d.rounded_rectangle(chart, radius=int(w*.015), fill=(18, 30, 48), outline=(65, 84, 108), width=2)
    valid = [r for r in series if r.get("close") is not None]
    if len(valid) >= 2:
        values = [r["close"] for r in valid]
        for key in ("ma20", "ma60"):
            values.extend([r[key] for r in valid if r.get(key) is not None])
        lo, hi = min(values), max(values)
        pad = (hi - lo) * .10 or max(abs(hi)*.02, 1)
        lo, hi = lo-pad, hi+pad
        shown = valid[:max(2, math.ceil(len(valid)*progress))]
        def coords(key):
            pts = []
            for i, r in enumerate(shown):
                val = r.get(key)
                if val is None:
                    continue
                x = x0 + int((i/max(len(valid)-1, 1))*(x1-x0))
                y = y1 - int(((val-lo)/(hi-lo))*(y1-y0))
                pts.append((x, y))
            return pts
        for key, colour, width in (("ma60", (231, 174, 75), 4), ("ma20", (78, 148, 235), 5), ("close", (245, 248, 252), 7)):
            pts = coords(key)
            if len(pts) > 1:
                d.line(pts, fill=colour, width=width, joint="curve")
        d.text((x0+20, y0+20), "PRICE  •  MA20  •  MA60", font=font(int(w*.015), True), fill=MUTED)
    else:
        d.text((x0+30, y0+40), "Historical chart data unavailable", font=font(int(w*.025)), fill=MUTED)
    details = (
        f"20D {pct(metrics.get('return_20d'))}     60D {pct(metrics.get('return_60d'))}\n"
        f"Price vs MA60 {pct(metrics.get('price_vs_ma60'))}     RSI14 {num(metrics.get('rsi_14d'))}\n"
        f"Volatility20D {pct(metrics.get('volatility_20d'))}     252D drawdown {pct(metrics.get('drawdown_252d'))}"
    )
    wrap_text(d, details, int(w*.08), int(h*.75), font(int(w*.022)), MUTED, int(w*.84), int(h*.018))
    d.text((int(w*.08), int(h*.90)), "Chart shows historical prices and existing model features; not a price forecast.",
           font=font(int(w*.014)), fill=MUTED)
    im.save(path)


async def make_voice(text, path, voice):
    delays = (2, 5, 10)
    last_error = None

    for attempt, delay in enumerate(delays, start=1):
        try:
            await edge_tts.Communicate(text, voice).save(str(path))

            if not path.exists() or path.stat().st_size == 0:
                raise RuntimeError("TTS returned without creating a valid audio file")

            return

        except Exception as exc:
            last_error = exc
            print(
                f"TTS attempt {attempt}/{len(delays)} failed: "
                f"{type(exc).__name__}: {exc}"
            )

            if attempt < len(delays):
                print(f"Retrying in {delay} seconds...")
                await asyncio.sleep(delay)

    raise RuntimeError(
        f"TTS failed after {len(delays)} attempts"
    ) from last_error


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                           "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                          check=True, capture_output=True, text=True)
    return max(float(out.stdout.strip()), 1.0)


def run_ffmpeg(args):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def render_format(report, output, work, size, voice, allow_stale):
    freshness = report.get("freshness", {})
    stale_symbols = report.get("stale_transition_symbols", [])

    if (not freshness.get("is_fresh") or stale_symbols) and not allow_stale:
        details = (
            f"Stale transition stock data: {', '.join(stale_symbols)}"
            if stale_symbols else "Weekly market data is stale or missing."
        )
        raise SystemExit(
            f"Refusing to render. {details} "
            "Refresh the model data or pass --allow-stale for a test render."
        )

    required = (
        "previous_portfolio",
        "transitions",
        "current_portfolio",
        "transition_counts",
        "narration",
        "chart_history",
    )
    missing = [key for key in required if key not in report]
    if missing:
        raise SystemExit(f"Invalid weekly transition report. Missing fields: {missing}")

    w, h = size
    scenes = []
    speech_segments = []

    def portfolio_lines(items):
        return "\n".join(
            f"{item['symbol']}  |  {pct(item.get('current_weight'))} target weight"
            for item in items
        ) or "No portfolio positions found."

    def speech_symbol(symbol):
        pronunciation = {
            "HAL": "H A L",
            "SUNPHARMA": "Sun Pharma",
            "CIPLA": "Cipla",
        }
        return pronunciation.get(str(symbol).upper(), str(symbol))

    def speech_pct(value):
        if value is None:
            return "not available"
        value = float(value)
        direction = "plus" if value >= 0 else "minus"
        return f"{direction} {abs(value) * 100:.1f} percent"

    def speech_num(value):
        return "not available" if value is None else f"{float(value):.1f}"

    def holding_speech(items):
        if not items:
            return "There are no portfolio holdings."
        return "; ".join(
            f"{speech_symbol(item['symbol'])}, "
            f"target weight {speech_pct(item.get('current_weight'))}"
            for item in items
        )

    # Scene 1: previous portfolio.
    previous = report["previous_portfolio"]
    previous_text = portfolio_lines(previous)

    scenes.append((
        "text",
        "Weekly Top Two portfolio review",
        "PREVIOUS PORTFOLIO",
        f"Previous signal date: {report['previous_signal_date']}\n"
        f"Latest rebalance: {report['signal_date']}\n"
        f"Scheduled execution: {report['execution_date']}\n\n"
        f"{previous_text}",
        BLUE,
    ))

    speech_segments.append(
        "Welcome to the weekly Top Two portfolio review. "
        f"The previous signal date was {report['previous_signal_date']}. "
        f"The latest rebalance signal date is {report['signal_date']}, "
        f"with execution scheduled for {report['execution_date']}. "
        f"Last week's portfolio consisted of {holding_speech(previous)}."
    )

    # Scene 2: rebalance overview.
    counts = report["transition_counts"]

    scenes.append((
        "text",
        "This week's portfolio changes",
        "REBALANCE ACTIONS",
        f"SELL: {counts.get('SELL', 0)}   |   "
        f"HOLD: {counts.get('HOLD', 0)}   |   "
        f"BUY: {counts.get('BUY', 0)}\n\n"
        "The following charts explain each action generated by the existing "
        "weekly strategy. The video does not recalculate or alter the signals.",
        BLUE,
    ))

    speech_segments.append(
        "This week's rebalance contains "
        f"{counts.get('SELL', 0)} sell actions, "
        f"{counts.get('HOLD', 0)} hold actions, and "
        f"{counts.get('BUY', 0)} buy actions. "
        "The following slides explain the technical indicators "
        "for each affected stock. These actions come from the existing "
        "weekly quantitative strategy."
    )

    # Stock transition scenes.
    action_order = {"SELL": 0, "HOLD": 1, "BUY": 2}
    transitions = sorted(
        report["transitions"],
        key=lambda item: (
            action_order.get(item.get("signal"), 9),
            item.get("symbol", ""),
        ),
    )

    for item in transitions:
        signal = item["signal"]
        symbol = item["symbol"]
        metrics = item.get("metrics", {})

        accent = (
            GREEN if signal == "BUY"
            else RED if signal == "SELL"
            else BLUE
        )

        scenes.append(("chart", item, signal, accent))

        previous_rank = item.get("previous_rank")
        current_rank = item.get("current_rank")

        rank_text = (
            f"The previous rank was {previous_rank}. "
            if previous_rank is not None
            else "This stock was not held in the previous portfolio. "
        )
        rank_text += (
            f"The current rank is {current_rank}. "
            if current_rank is not None
            else "It is no longer ranked in the current portfolio. "
        )

        speech_segments.append(
            f"{speech_symbol(symbol)}. "
            f"The strategy action is {signal}. "
            f"{rank_text}"
            f"The twenty day return is {speech_pct(metrics.get('return_20d'))}. "
            f"The sixty day return is {speech_pct(metrics.get('return_60d'))}. "
            f"Price versus the M A, sixty moving average is "
            f"{speech_pct(metrics.get('price_vs_ma60'))}. "
            f"R S I, fourteen is {speech_num(metrics.get('rsi_14d'))}. "
            f"Annualised twenty day volatility is "
            f"{speech_pct(metrics.get('volatility_20d'))}. "
            f"The two hundred and fifty-two day drawdown is "
            f"{speech_pct(metrics.get('drawdown_252d'))}."
        )

    # Scene after all transition charts: resulting portfolio.
    current = report["current_portfolio"]
    current_text = portfolio_lines(current)

    scenes.append((
        "text",
        "Resulting Top Two portfolio",
        "CURRENT PORTFOLIO",
        f"Signal date: {report['signal_date']}\n"
        f"Execution date: {report['execution_date']}\n\n"
        f"{current_text}\n\n"
        f"Technical data through: {report['market_data_as_of']}",
        GREEN,
    ))

    speech_segments.append(
        "The resulting portfolio for this rebalance is "
        f"{holding_speech(current)}. "
        f"Technical data is current through {report['market_data_as_of']}."
    )

    # Final scene: risk and methodology.
    closing_body = (
        "Signals are produced by the existing weekly quantitative strategy. "
        "Technical indicators describe historical price behaviour; they are "
        "not forecasts or guarantees. This is not personalised investment advice. "
        "Past performance does not guarantee future results."
    )

    closing_speech = (
        "Signals are produced by the existing weekly quantitative strategy. "
        "Technical indicators describe historical price behaviour. "
        "They are not forecasts or guarantees. "
        "This is not personalised investment advice. "
        "Past performance does not guarantee future results."
    )

    if stale_symbols or not freshness.get("is_fresh"):
        closing_body += (
            "\n\nWARNING: This test render contains stale or incomplete data."
        )
        closing_speech += (
            " Warning. This test render contains stale or incomplete data."
        )

    scenes.append((
        "text",
        "Risk and methodology",
        "IMPORTANT",
        closing_body,
        RED,
    ))
    speech_segments.append(closing_speech)

    if len(scenes) != len(speech_segments):
        raise RuntimeError(
            f"Scene/audio mismatch: {len(scenes)} scenes, "
            f"{len(speech_segments)} narration segments."
        )

    clips = []
    audio_tail_seconds = 0.65

    for idx, (scene, speech) in enumerate(zip(scenes, speech_segments)):
        audio_key = hashlib.sha256(
            f"{voice}::{speech}".encode("utf-8")
        ).hexdigest()[:16]

        # Audio filename is independent of video dimensions, so both
        # landscape and portrait renders share the same narration.
        audio = work / f"voice_{idx:02d}_{audio_key}.mp3"
        video_only = work / f"video_{w}x{h}_{idx:02d}.mp4"
        clip = work / f"clip_{w}x{h}_{idx:02d}.mp4"

        # Reuse valid narration; generate only when the cache is missing
        # or invalid. The voice and narration text determine the cache key.
        voice_seconds = None

        if audio.exists() and audio.stat().st_size > 0:
            try:
                voice_seconds = duration(audio)
                print(f"Reusing cached narration: {audio.name}")
            except Exception:
                print(f"Invalid cached narration; regenerating: {audio.name}")
                audio.unlink(missing_ok=True)

        if voice_seconds is None:
            print(f"Generating narration: scene {idx + 1}/{len(scenes)}")
            asyncio.run(make_voice(speech, audio, voice))
            voice_seconds = duration(audio)

        scene_seconds = voice_seconds + audio_tail_seconds

        print(
            f"Scene {idx + 1}/{len(scenes)}: "
            f"voice {voice_seconds:.1f}s, "
            f"video {scene_seconds:.1f}s"
        )

        # Render the visual scene.
        if scene[0] == "text":
            _, title, tag, body, accent = scene
            image_path = work / f"slide_{w}x{h}_{idx:02d}.png"
            render_text_slide(image_path, size, title, tag, body, accent)

            run_ffmpeg([
                "-loop", "1", "-framerate", "30", "-i", str(image_path),
                "-t", f"{scene_seconds:.3f}",
                "-vf", "format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-r", "30",
                str(video_only),
            ])

        else:
            _, item, signal, accent = scene
            series = report["chart_history"].get(item["symbol"], [])
            frame_dir = work / f"frames_{w}x{h}_{idx:02d}"
            frame_dir.mkdir(parents=True, exist_ok=True)

            frame_count = max(12, math.ceil(scene_seconds * 12))

            for frame in range(frame_count):
                frame_path = frame_dir / f"frame_{frame:04d}.png"
                chart_frame(
                    frame_path,
                    size,
                    item["symbol"],
                    signal,
                    series,
                    (frame + 1) / frame_count,
                    item["metrics"],
                )

            run_ffmpeg([
                "-framerate", "12",
                "-i", str(frame_dir / "frame_%04d.png"),
                "-t", f"{scene_seconds:.3f}",
                "-vf", "fps=30,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-r", "30",
                str(video_only),
            ])

        # Mux this scene's own narration with its video.
        run_ffmpeg([
            "-i", str(video_only),
            "-i", str(audio),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-af", f"apad=pad_dur={audio_tail_seconds}",
            "-t", f"{scene_seconds:.3f}",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "128k",
            "-ar", "48000",
            "-ac", "2",
            "-movflags", "+faststart",
            str(clip),
        ])

        clips.append(clip)

    # Concatenate complete audio/video scenes.
    concat = work / f"concat_{w}x{h}.txt"
    concat.write_text(
        "".join(f"file '{p.name}'\n" for p in clips),
        encoding="utf-8",
    )

    run_ffmpeg([
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat),
        "-c", "copy",
        "-movflags", "+faststart",
        str(output),
    ])

    print(f"Rendered: {output}")
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary_json", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--voice", default="en-IN-PrabhatNeural")
    parser.add_argument("--allow-stale", action="store_true",
                        help="Only for visual testing; output still carries the stale-data warning.")
    args = parser.parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("ffmpeg and ffprobe are required on PATH.")
    report = json.loads(args.summary_json.read_text(encoding="utf-8"))
    output_dir = args.output_dir or args.summary_json.parent / "rendered"
    output_dir.mkdir(parents=True, exist_ok=True)
    work = output_dir / "weekly_render"
    work.mkdir(parents=True, exist_ok=True)
    render_format(report, output_dir / "weekly_summary_16x9.mp4", work, (1920, 1080), args.voice, args.allow_stale)
    render_format(report, output_dir / "weekly_summary_9x16.mp4", work, (1080, 1920), args.voice, args.allow_stale)


if __name__ == "__main__":
    main()
