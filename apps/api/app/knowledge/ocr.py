"""Optional Chinese OCR for product images. Does not invent ingredients or prices."""

from __future__ import annotations

import hashlib
import os
import re
import threading
from dataclasses import dataclass

DECORATIVE = re.compile(r"logo|icon|qr|code|avatar|sprite|favicon|footer|nav|share|wechat|weixin", re.I)
SKIP_FACT = re.compile(r"配料|成分|蛋白质|卡路里|kcal|销量|月售|现价|售价|￥|¥")
DATA_URI = re.compile(r"^data:", re.I)
_ENGINE_LOCK = threading.Lock()
_PADDLE = None
_RAPID = None
_CACHE: dict[str, list[tuple[str, float]]] = {}
_CACHE_LIMIT = 256


@dataclass
class OcrLine:
    text: str
    confidence: float
    image_url: str


def ocr_enabled() -> bool:
    return os.environ.get("GEO_SKIP_OCR") != "1"


def decorative_image(src: str, alt: str = "", css: str = "", width: str = "", height: str = "") -> bool:
    blob = f"{src} {alt} {css}"
    if DECORATIVE.search(blob):
        return True
    if DATA_URI.search(src) and len(src) < 4000:
        return True
    try:
        if width and int(re.sub(r"\D", "", width) or "0") < 80:
            return True
        if height and int(re.sub(r"\D", "", height) or "0") < 80:
            return True
    except ValueError:
        return False
    return False


def valuable_image(src: str, alt: str = "", css: str = "", width: str = "", height: str = "") -> bool:
    if decorative_image(src, alt, css, width, height):
        return False
    if DATA_URI.search(src):
        return False
    lowered = f"{src} {alt} {css}".lower()
    if any(token in lowered for token in ("pixel", "spacer", "1x1", "tracking", "beacon", "sprite")):
        return False
    return True


def read_image(data: bytes) -> list[tuple[str, float]]:
    """Return (text, confidence). Empty when OCR is skipped or unavailable."""
    if not ocr_enabled() or not data:
        return []
    digest = hashlib.sha256(data).hexdigest()
    cached = _CACHE.get(digest)
    if cached is not None:
        return list(cached)
    lines = _paddle(data)
    if lines is None:
        lines = _rapid(data)
    if lines is None:
        return []
    kept: list[tuple[str, float]] = []
    for text, confidence in lines:
        compact = " ".join(text.split())
        if len(compact) < 2 or SKIP_FACT.search(compact):
            continue
        kept.append((compact[:120], float(confidence)))
    if len(_CACHE) >= _CACHE_LIMIT:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[digest] = kept
    return kept


def _paddle(data: bytes) -> list[tuple[str, float]] | None:
    global _PADDLE
    try:
        from paddleocr import PaddleOCR
    except Exception:
        return None
    try:
        with _ENGINE_LOCK:
            if _PADDLE is None:
                _PADDLE = PaddleOCR(use_angle_cls=True, lang="ch", use_gpu=False, show_log=False)
            engine = _PADDLE
        rows = engine.ocr(data, cls=True) or []
    except Exception:
        return None
    found: list[tuple[str, float]] = []
    for block in rows:
        for item in block or []:
            if not item or len(item) < 2:
                continue
            payload = item[1]
            text = payload[0] if isinstance(payload, (list, tuple)) else str(payload)
            conf = float(payload[1]) if isinstance(payload, (list, tuple)) and len(payload) > 1 else 0.0
            found.append((text, conf))
    return found


def _rapid(data: bytes) -> list[tuple[str, float]] | None:
    global _RAPID
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception:
        return None
    try:
        with _ENGINE_LOCK:
            if _RAPID is None:
                _RAPID = RapidOCR()
            engine = _RAPID
        result, _elapsed = engine(data)
    except Exception:
        return None
    if not result:
        return []
    found: list[tuple[str, float]] = []
    for row in result:
        if len(row) < 3:
            continue
        found.append((str(row[1]), float(row[2])))
    return found
