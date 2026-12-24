"""Text detection + recognition with RapidOCR (PaddleOCR models in ONNX).

Runs on a CPU in about a second per receipt, needs no API key and no GPU,
so the free Hugging Face Space can host it. Imported lazily so the rest of
the app (and the tests) work without the models installed.
"""
from __future__ import annotations

import io
from functools import lru_cache

import numpy as np
from PIL import Image, ImageOps

from .parser import Box

MAX_SIDE = 1280   # receipts stay legible; OCR time grows with pixels


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def load_image(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")  # phone photos are often rotated
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    return img


def read_boxes(img: Image.Image, min_score: float = 0.5) -> list[Box]:
    result, _ = _engine()(np.asarray(img))
    boxes = []
    for quad, text, score in result or []:
        if float(score) < min_score or not text.strip():
            continue
        xs = [p[0] for p in quad]
        ys = [p[1] for p in quad]
        boxes.append(Box(text.strip(), min(xs), min(ys), max(xs), max(ys)))
    return boxes


def warm_up():
    """Load the models before the first request (they take a while on a small server)."""
    try:
        _engine()
    except Exception:  # OCR not installed (tests, typed-items-only setups)
        pass
