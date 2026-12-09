"""Speed work for the 0.1-CPU host: FAST_MEDIA sizes, shared-palette GIFs, one-pass OCR, duplicate frames."""

from PIL import Image, ImageDraw

from app.adapters import motion_adapter
from app.adapters.graphics_adapter import save_animation, shared_palette_frames
from app.adapters.ocr_adapter import data_to_text
from app.core.config import settings
from app.engines.pipelines.common import _same_picture, _thumb


def test_fast_size_renders_480p_at_15_fps_and_keeps_small_clips(monkeypatch):
    monkeypatch.setattr(settings, "FAST_MEDIA", True)
    assert motion_adapter.fast_size((1280, 720), 25) == ((852, 480), 15)
    assert motion_adapter.fast_size((480, 480), 25) == ((480, 480), 15)  # GIF-sized: no upscale blur later
    monkeypatch.setattr(settings, "FAST_MEDIA", False)
    assert motion_adapter.fast_size((1280, 720), 25) == ((1280, 720), 25)


def _frames(n=12):
    out = []
    for i in range(n):
        im = Image.new("RGB", (120, 80), (20 * i % 255, 80, 200))
        ImageDraw.Draw(im).rectangle((i * 5, 10, i * 5 + 20, 40), fill=(255, 220, 0))
        out.append(im)
    return out


def test_shared_palette_gif_uses_one_palette_for_every_frame(tmp_path):
    frames = shared_palette_frames(_frames())
    assert {f.mode for f in frames} == {"P"}
    assert len({bytes(f.getpalette() or []) for f in frames}) == 1
    path = tmp_path / "a.gif"
    save_animation(_frames(), str(path), fps=12)
    with Image.open(path) as gif:
        assert gif.n_frames == 12 and gif.info["loop"] == 0


def test_ocr_text_is_rebuilt_from_one_tesseract_pass():
    data = {
        "block_num": [1, 1, 1, 1, 2, 2],
        "par_num": [1, 1, 1, 1, 1, 1],
        "line_num": [1, 1, 2, 2, 1, 1],
        "text": ["Hello", "world", "", "again", "New", "block"],
    }
    assert data_to_text(data) == "Hello world\nagain\n\nNew block"
    assert data_to_text({}) == ""


def test_duplicate_frames_are_detected_so_ocr_runs_once():
    a = Image.new("RGB", (300, 200), "white")
    ImageDraw.Draw(a).text((20, 80), "SALE 50%", fill="black")
    b = a.copy()
    c = Image.new("RGB", (300, 200), "black")
    assert _same_picture(_thumb(a), _thumb(b))
    assert not _same_picture(_thumb(a), _thumb(c))


def test_waves_visualiser_uses_cheap_overlay(monkeypatch):
    seen = {}
    monkeypatch.setattr(motion_adapter.ffmpeg_adapter, "run_ffmpeg", lambda args, *a, **k: seen.update(args=args))
    monkeypatch.setattr(motion_adapter, "media_duration", lambda p: 3.0)
    motion_adapter.visualizer_video("a.wav", "bg.png", "out.mp4", style="waves")
    graph = seen["args"][seen["args"].index("-filter_complex") + 1]
    assert "overlay" in graph and "blend" not in graph
    motion_adapter.visualizer_video("a.wav", "bg.png", "out.mp4", style="spectrum")
    graph = seen["args"][seen["args"].index("-filter_complex") + 1]
    assert "blend=all_mode=screen" in graph  # opaque spectrum keeps the screen blend


def _text_frame(text):
    from app.adapters.graphics_adapter import font

    im = Image.new("RGB", (640, 200), "white")
    ImageDraw.Draw(im).text((30, 60), text, font=font(56), fill="black")
    return im


def test_many_frames_are_read_in_one_tesseract_run_and_mapped_back(monkeypatch):
    import pytest

    from app.adapters.ocr_adapter import ocr_adapter

    if ocr_adapter.availability():
        pytest.skip("Tesseract is not installed")
    pyt = ocr_adapter._pytesseract()
    calls = []
    real = pyt.image_to_data
    monkeypatch.setattr(pyt, "image_to_data", lambda *a, **k: calls.append(1) or real(*a, **k))
    results = ocr_adapter.ocr_many([_text_frame("HELLO"), _text_frame(""), _text_frame("WORLD")])
    assert len(calls) == 1
    assert "HELLO" in results[0].text and results[1].text == "" and "WORLD" in results[2].text


def test_video_frames_are_sampled_in_one_pass(tmp_path):
    """Keyframes-only and evenly spaced sampling each decode the video once and report real timestamps."""
    import subprocess

    import pytest

    from app.adapters.ffmpeg_adapter import ffmpeg_adapter

    if not ffmpeg_adapter.is_available():
        pytest.skip("FFmpeg is not installed")
    video = str(tmp_path / "v.mp4")
    subprocess.run(
        [ffmpeg_adapter.get_ffmpeg_cmd(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=4",
         "-g", "10", "-pix_fmt", "yuv420p", video],
        check=True,
    )  # fmt: skip
    keys = ffmpeg_adapter.keyframes(video, str(tmp_path))
    assert [round(t) for t, _ in keys] == [0, 1, 2, 3]  # one keyframe per second (-g 10 at 10 fps)
    even = ffmpeg_adapter.sample_evenly(video, str(tmp_path), 8, 4.0)
    assert len(even) == 8 and even[0][0] == 0.0 and abs(even[1][0] - 0.5) < 0.11
