"""
OCR with Tesseract 5 (Apache-2.0) through pytesseract (Apache-2.0).

The `tesseract` binary must be installed on the host (Docker: `apt install tesseract-ocr`;
Windows: UB-Mannheim build). If it is missing, OCR features report themselves as
unavailable instead of failing mysteriously.
"""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from types import ModuleType
from typing import TYPE_CHECKING

from app.core.config import settings

if TYPE_CHECKING:
    from PIL import Image


logger = logging.getLogger(__name__)

# Tesseract page segmentation modes offered to users.
OCR_LAYOUTS = {
    "auto": ("3", "Automatic page layout"),
    "block": ("6", "Single uniform block of text"),
    "sparse": ("11", "Sparse text (signs, memes, UI screenshots)"),
}

OCR_LANGUAGE_NAMES = {
    "eng": "English",
    "hin": "Hindi",
    "spa": "Spanish",
    "fra": "French",
    "deu": "German",
    "ita": "Italian",
    "por": "Portuguese",
    "rus": "Russian",
    "jpn": "Japanese",
    "kor": "Korean",
    "chi_sim": "Chinese (Simplified)",
    "ara": "Arabic",
    "ben": "Bengali",
    "tam": "Tamil",
}

_WINDOWS_CANDIDATES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"D:\Tools\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
)


@dataclass
class OcrResult:
    text: str
    word_count: int
    mean_confidence: float | None
    language: str
    layout: str


def data_to_text(data: dict) -> str:
    """Rebuild plain text from Tesseract's image_to_data output: words joined per line and a blank
    line between paragraphs/blocks (the layout image_to_string prints)."""
    lines: list[str] = []
    words: list[str] = []
    current: tuple | None = None
    paragraph: tuple | None = None
    rows = zip(
        data.get("block_num", []), data.get("par_num", []), data.get("line_num", []), data.get("text", []), strict=False
    )
    for block, par, line, word in rows:
        word = str(word).strip()
        if not word:
            continue
        if (block, par, line) != current:
            if words:
                lines.append(" ".join(words))
            if paragraph is not None and (block, par) != paragraph:
                lines.append("")
            words, current, paragraph = [], (block, par, line), (block, par)
        words.append(word)
    if words:
        lines.append(" ".join(words))
    return "\n".join(lines)


class TesseractAdapter:
    engine_name = "tesseract"

    def __init__(self) -> None:
        self._cmd: str | None = None
        self._langs: list[str] | None = None

    def find_cmd(self) -> str | None:
        if self._cmd and os.path.isfile(self._cmd):
            return self._cmd
        candidates = [settings.TESSERACT_CMD] if settings.TESSERACT_CMD else []
        found = shutil.which("tesseract")
        if found:
            candidates.append(found)
        if os.name == "nt":
            candidates.extend(_WINDOWS_CANDIDATES)
        for cand in candidates:
            if cand and os.path.isfile(cand):
                self._cmd = cand
                return cand
        return None

    def availability(self) -> str | None:
        try:
            import pytesseract  # noqa: F401
        except ImportError:
            return "OCR library (pytesseract) is not installed on this server."
        if not self.find_cmd():
            return "Tesseract OCR is not installed on this server."
        return None

    def _pytesseract(self) -> ModuleType:
        import pytesseract

        cmd = self.find_cmd()
        if not cmd:
            raise RuntimeError("Tesseract OCR is not installed on this server.")
        pytesseract.pytesseract.tesseract_cmd = cmd
        return pytesseract

    def languages(self) -> list[str]:
        if self._langs is None:
            try:
                self._langs = sorted(self._pytesseract().get_languages(config=""))
            except Exception:  # noqa: BLE001
                self._langs = []
        return self._langs

    @staticmethod
    def prepare(image: Image.Image) -> Image.Image:
        """Normalise an image for OCR: orientation, grayscale, upscale small inputs."""
        from PIL import Image, ImageOps

        img = ImageOps.exif_transpose(image)
        if img.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            img = background
        img = img.convert("L")
        if img.width < 1000:
            factor = 2 if img.width >= 500 else 3
            img = img.resize((img.width * factor, img.height * factor), Image.Resampling.LANCZOS)
        return img

    def ocr(self, image: Image.Image, language: str = "eng", layout: str = "auto") -> OcrResult:
        pyt = self._pytesseract()
        psm = OCR_LAYOUTS.get(layout, OCR_LAYOUTS["auto"])[0]
        config = f"--oem 1 --psm {psm}"
        img = self.prepare(image)
        # ONE Tesseract pass (image_to_data) gives words, layout and confidences; the text is rebuilt from it.
        # Calling image_to_string as well ran the OCR twice: half of every OCR job on a 0.1-CPU server.
        data = pyt.image_to_data(
            img, lang=language, config=config, timeout=settings.OCR_TIMEOUT_SECONDS, output_type=pyt.Output.DICT
        )
        return _result_from_data(data, language, layout)

    def ocr_many(self, images: list[Image.Image], language: str = "eng", layout: str = "sparse") -> list[OcrResult]:
        """OCR several images with ONE Tesseract run: they are stacked vertically (white gaps between them)
        and each recognised word is assigned back to its image by its vertical position.

        Each Tesseract run starts a process and loads the language model, which costs seconds on a
        0.1-CPU server; reading 8 animation frames used to pay that 16 times (2 passes per frame).
        """
        from bisect import bisect_right

        from PIL import Image

        if not images:
            return []
        if len(images) == 1:
            return [self.ocr(images[0], language=language, layout=layout)]
        pyt = self._pytesseract()
        psm = OCR_LAYOUTS.get(layout, OCR_LAYOUTS["auto"])[0]
        config = f"--oem 1 --psm {psm}"
        prepared = [self.prepare(im) for im in images]
        gap = 80
        width = max(p.width for p in prepared)
        starts, y = [], 0
        for p in prepared:
            starts.append(y)
            y += p.height + gap
        sheet = Image.new("L", (width, y), 255)
        for p, top in zip(prepared, starts, strict=True):
            sheet.paste(p, (0, top))
        data = pyt.image_to_data(
            sheet, lang=language, config=config, timeout=settings.OCR_TIMEOUT_SECONDS, output_type=pyt.Output.DICT
        )
        fields = ("block_num", "par_num", "line_num", "text", "conf")
        per_image: list[dict[str, list]] = [{f: [] for f in fields} for _ in images]
        for k, top in enumerate(data.get("top", [])):
            index = max(0, bisect_right(starts, int(top)) - 1)
            for f in fields:
                values = data.get(f, [])
                per_image[index][f].append(values[k] if k < len(values) else "")
        return [_result_from_data(d, language, layout) for d in per_image]


def _result_from_data(data: dict, language: str, layout: str) -> OcrResult:
    text = data_to_text(data)
    confs = []
    words = 0
    for word, conf in zip(data.get("text", []), data.get("conf", []), strict=False):
        try:
            c = float(conf)
        except (TypeError, ValueError):
            continue
        if str(word).strip() and c >= 0:
            words += 1
            confs.append(c)
    cleaned = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    while "\n\n\n" in cleaned:  # collapse 3+ blank lines
        cleaned = cleaned.replace("\n\n\n", "\n\n")
    return OcrResult(
        text=cleaned,
        word_count=words,
        mean_confidence=round(sum(confs) / len(confs), 1) if confs else None,
        language=language,
        layout=layout,
    )


ocr_adapter = TesseractAdapter()
