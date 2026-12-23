"""Render one generated signal script JSON as a vertical MP4 short.

Requires: pip install -r content_engine/requirements-video.txt
          ffmpeg and ffprobe available on PATH.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from textwrap import wrap

import edge_tts
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
BG = (13, 22, 38)
WHITE = (245, 248, 252)
MUTED = (171, 185, 202)
GREEN = (37, 190, 125)
RED = (231, 83, 83)
BLUE = (78, 148, 235)


def font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_wrapped(draw, text, xy, font_obj, fill, width_chars=28, line_gap=20):
    x, y = xy
    for line in wrap(str(text), width=width_chars):
        draw.text((x, y), line, font=font_obj, fill=fill)
        y += font_obj.size + line_gap
    return y


def make_slide(path: Path, title: str, body: str, tag: str, accent):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((64, 90, W-64, 230), radius=36, fill=(24, 39, 61))
    d.text((100, 132), "QUANT SIGNAL BRIEF", font=font(42, True), fill=MUTED)
    d.rounded_rectangle((64, 320, W-64, 620), radius=40, fill=accent)
    d.text((110, 390), tag, font=font(54, True), fill=(255, 255, 255))
    draw_wrapped(d, title, (100, 720), font(70, True), WHITE, 23, 28)
    draw_wrapped(d, body, (100, 1050), font(43), MUTED, 32, 24)
    d.text((100, 1770), "MODEL-GENERATED • NOT PERSONALIZED ADVICE", font=font(24, True), fill=MUTED)
    img.save(path)


def format_pct(value):
    if value is None:
        return "N/A"
    return f"{float(value):+.1%}"


async def make_voice(text: str, output: Path, voice: str):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(output))


def audio_duration(audio: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(audio),
        ],
        check=True, capture_output=True, text=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("script_json", type=Path)
    parser.add_argument("--voice", default="en-US-AriaNeural")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("ffmpeg and ffprobe are required and must be available on PATH.")

    payload = json.loads(args.script_json.read_text(encoding="utf-8"))
    output = args.output or args.script_json.with_suffix(".mp4")
    output.parent.mkdir(parents=True, exist_ok=True)
    work = output.parent / (output.stem + "_render")
    work.mkdir(parents=True, exist_ok=True)

    symbol = payload["symbol"]
    signal = payload["signal"]
    accent = GREEN if signal == "BUY" else RED if signal == "SELL" else BLUE
    metrics = payload.get("metrics", {})
    script = payload["script"]

    slides = [
        ("Today's model signal", symbol, signal, accent),
        ("What the model decided", script.split(". ")[0] + ".", signal, accent),
        (
            "Momentum and trend",
            f"20-day return: {format_pct(metrics.get('return_20d'))}\n"
            f"60-day return: {format_pct(metrics.get('return_60d'))}\n"
            f"Price vs 60-day average: {format_pct(metrics.get('price_vs_ma60'))}",
            "MODEL EVIDENCE", BLUE,
        ),
        (
            "Risk context",
            f"20-day annualised volatility: {format_pct(metrics.get('volatility_20d'))}\n"
            f"252-day drawdown: {format_pct(metrics.get('drawdown_252d'))}\n"
            f"RSI (14): {metrics.get('rsi_14d') if metrics.get('rsi_14d') is not None else 'N/A'}",
            "RISK CHECK", BLUE,
        ),
        (
            "Signal timing",
            f"Signal date: {payload.get('signal_date')}\n"
            f"Latest market data: {payload.get('market_data_as_of')}\n"
            f"Next model execution date: {payload.get('execution_date') or 'Not available'}",
            "CHECK THE DATES", BLUE,
        ),
        (
            "Important note",
            "A model signal is not a guaranteed outcome or personal recommendation. "
            "Backtests do not guarantee future results.",
            "EDUCATIONAL CONTENT", BLUE,
        ),
    ]

    image_paths = []
    for i, (title, body, tag, colour) in enumerate(slides):
        p = work / f"slide_{i:02d}.png"
        make_slide(p, title, body, tag, colour)
        image_paths.append(p)

    audio = work / "voice.mp3"
    asyncio.run(make_voice(script, audio, args.voice))

    # Divide the full narration duration across slides to prevent voice truncation.
    seconds_per_slide = max(audio_duration(audio) / len(image_paths), 4.0)
    concat = work / "slides.txt"
    concat.write_text(
        "".join(f"file '{p.as_posix()}'\nduration {seconds_per_slide:.3f}\n" for p in image_paths)
        + f"file '{image_paths[-1].as_posix()}'\n",
        encoding="utf-8",
    )

    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
            "-i", str(audio), "-vf", "fps=30,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
            str(output),
        ],
        check=True,
    )
    print(f"Rendered: {output}")


if __name__ == "__main__":
    main()
