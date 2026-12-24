"""Render weekly model stock brief in landscape and portrait with animated price charts."""
from __future__ import annotations

import argparse
import asyncio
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
    await edge_tts.Communicate(text, voice).save(str(path))


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                           "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                          check=True, capture_output=True, text=True)
    return max(float(out.stdout.strip()), 1.0)


def run_ffmpeg(args):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def render_format(report, output, work, size, voice, allow_stale):
    if not report.get("freshness", {}).get("is_fresh") and not allow_stale:
        raise SystemExit("Refusing to render stale/missing market data. Refresh the model data or pass --allow-stale for a clearly labelled test render.")
    w, h = size
    scenes = []
    counts = report["counts"]
    scenes.append(("text", "Weekly stock summary", "MODEL UNIVERSE",
                   f"Signal date: {report['signal_date']}\nMarket data through: {report['market_data_as_of']}\n"
                   f"Stocks covered: {report['universe_count']}\nBUY {counts['BUY']}  |  HOLD {counts['HOLD']}  |  SELL {counts['SELL']}"))
    for signal, title, accent in (("BUY", "BUY opportunities", GREEN),
                                  ("HOLD", "HOLD positions", BLUE),
                                  ("SELL", "SELL signals", RED)):
        scenes.append(("text", title, f"{counts[signal]} MODEL SIGNALS",
                       "Ranked highlights from the existing weekly model. The classification is not recalculated by this video system."))
        for item in report["highlights"].get(signal, []):
            scenes.append(("chart", item, signal, accent))
    scenes.append(("text", "Risk and methodology", "IMPORTANT",
                   "Signals are produced by the existing weekly strategy. Technical indicators describe historical price behaviour. "
                   "They are not guarantees, forecasts or personalised recommendations. Past performance does not guarantee future results."))
    audio = work / f"voice_{w}x{h}.mp3"
    asyncio.run(make_voice(report["narration"], audio, voice))
    scene_seconds = duration(audio) / len(scenes) + 0.35
    clips = []
    for idx, scene in enumerate(scenes):
        clip = work / f"clip_{w}x{h}_{idx:02d}.mp4"
        if scene[0] == "text":
            image_path = work / f"slide_{w}x{h}_{idx:02d}.png"
            render_text_slide(image_path, size, scene[1], scene[2], scene[3],
                              GREEN if "BUY" in scene[1] else RED if "SELL" in scene[1] else BLUE)
            run_ffmpeg(["-loop", "1", "-framerate", "30", "-i", str(image_path),
                        "-t", f"{scene_seconds:.3f}", "-vf", "format=yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", "-r", "30", str(clip)])
        else:
            item, signal, accent = scene[1], scene[2], scene[3]
            series = report.get("chart_history", {}).get(item["symbol"], [])
            frame_dir = work / f"frames_{w}x{h}_{idx:02d}"
            frame_dir.mkdir(parents=True, exist_ok=True)
            frame_count = max(12, math.ceil(scene_seconds * 12))
            for frame in range(frame_count):
                p = frame_dir / f"frame_{frame:04d}.png"
                chart_frame(p, size, item["symbol"], signal, series,
                            (frame+1)/frame_count, item["metrics"])
            run_ffmpeg(["-framerate", "12", "-i", str(frame_dir / "frame_%04d.png"),
                        "-t", f"{scene_seconds:.3f}", "-vf", "fps=30,format=yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", "-r", "30", str(clip)])
        clips.append(clip)
    concat = work / f"concat_{w}x{h}.txt"
    concat.write_text("".join(f"file '{p.name}'\n" for p in clips), encoding="utf-8")
    silent = work / f"silent_{w}x{h}.mp4"
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat),
                "-c", "copy", str(silent)])
    run_ffmpeg(["-i", str(silent), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                "-movflags", "+faststart", str(output)])
    print(f"Rendered: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary_json", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--voice", default="en-US-AriaNeural")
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
