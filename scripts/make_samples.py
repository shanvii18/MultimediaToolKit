"""Create the "Try with a sample" files in frontend/public/samples/ (D60).

Every sample is generated here from scratch (Pillow's bundled font, the Kokoro voice model, FFmpeg),
so the project owns them outright and they can be shared publicly. Run from the repository root:

    backend/.venv/Scripts/python.exe scripts/make_samples.py      (Windows)
    backend/.venv/bin/python scripts/make_samples.py              (Linux/macOS)
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
os.chdir(os.path.join(ROOT, "backend"))  # settings read backend/.env (model cache location)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.adapters.ffmpeg_adapter import ffmpeg_adapter  # noqa: E402
from app.adapters.tts_adapter import tts_adapter  # noqa: E402

OUT = os.path.join(ROOT, "frontend", "public", "samples")
SPEECH = "Welcome to MultimediaToolKit. This short sample shows how speech turns into text."
BG, FG, ACCENT = (8, 8, 10), (245, 245, 245), (255, 31, 61)


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def make_image(path: str) -> None:
    img = Image.new("RGB", (960, 540), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([40, 40, 920, 500], outline=ACCENT, width=6)
    d.text((80, 110), "CAMPUS NOTICE", fill=ACCENT, font=font(64))
    d.text((80, 220), "Library opens at 9 AM", fill=FG, font=font(52))
    d.text((80, 300), "Workshop on Friday, Room 204", fill=FG, font=font(52))
    d.text((80, 400), "Sample image made by MultimediaToolKit", fill=(150, 150, 150), font=font(28))
    img.save(path, optimize=True)


def make_gif(path: str) -> None:
    frames = []
    for word in ["CONVERT", "ANY", "MEDIA", "INTO", "ANY", "OTHER"]:
        img = Image.new("RGB", (480, 270), BG)
        d = ImageDraw.Draw(img)
        d.text((240, 135), word, fill=FG if word not in ("MEDIA", "OTHER") else ACCENT, font=font(56), anchor="mm")
        frames.append(img.convert("P", palette=Image.Palette.ADAPTIVE, colors=16))
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=600, loop=0, optimize=True)


def ffmpeg(*args: str) -> None:
    cmd = [ffmpeg_adapter.get_ffmpeg_cmd() or "ffmpeg", "-y", "-loglevel", "error", *args]
    subprocess.run(cmd, check=True)


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    image, gif = os.path.join(OUT, "sample.png"), os.path.join(OUT, "sample.gif")
    audio, video = os.path.join(OUT, "sample.mp3"), os.path.join(OUT, "sample.mp4")
    make_image(image)
    make_gif(gif)
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "speech.wav")
        tts_adapter.synthesize_to_wav(SPEECH, wav, voice="af_heart")
        ffmpeg("-i", wav, "-ac", "1", "-b:a", "64k", audio)
        ffmpeg(
            "-loop", "1", "-i", image, "-i", wav,
            "-vf", "scale=640:360,zoompan=z='min(zoom+0.0008,1.08)':d=1:s=640x360:fps=24,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "64k",
            "-shortest", "-movflags", "+faststart", video,
        )  # fmt: skip
    for name in sorted(os.listdir(OUT)):
        print(f"{name}: {os.path.getsize(os.path.join(OUT, name)) // 1024} KB")


if __name__ == "__main__":
    main()
