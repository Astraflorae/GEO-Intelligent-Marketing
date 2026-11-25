"""中文向量使用 BAAI/bge-small-zh-v1.5，在 CPU 上通过 ONNX 运行。"""

from __future__ import annotations

import os
from pathlib import Path

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
CACHE = Path(__file__).resolve().parents[2] / ".cache" / "fastembed"
_model = None


def embed_passages(texts: list[str]) -> list[list[float] | None]:
    model = _load()
    if model is None or not texts:
        return [None for _ in texts]
    try:
        return [vector.tolist() for vector in model.embed(texts)]
    except Exception:
        return [None for _ in texts]


def embed_query(text: str) -> list[float] | None:
    model = _load()
    if model is None or not text.strip():
        return None
    try:
        if hasattr(model, "query_embed"):
            vector = next(iter(model.query_embed([text])))
        else:
            vector = next(iter(model.embed(["为这个句子生成表示以用于检索相关文章：" + text])))
        return vector.tolist()
    except Exception:
        return None


def _load():
    global _model
    if os.environ.get("GEO_SKIP_EMBED") == "1":
        return None
    if _model is False:
        return None
    if _model is not None:
        return _model
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(CACHE))
    CACHE.mkdir(parents=True, exist_ok=True)
    try:
        from fastembed import TextEmbedding

        _model = TextEmbedding(MODEL_NAME, cache_dir=str(CACHE))
    except Exception:
        _model = False
        return None
    return _model
