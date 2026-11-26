"""中文向量使用 BAAI/bge-small-zh-v1.5，在 CPU 上通过 ONNX 运行。"""

from __future__ import annotations

import os
from pathlib import Path

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
CACHE = Path(__file__).resolve().parents[2] / ".cache" / "fastembed"
_model = None
_last_status = "skip"
_query_cache: tuple[str, list[float]] | None = None


def embedding_status() -> str:
    """ok / skip (GEO_SKIP_EMBED) / fail (load or encode error)."""
    if os.environ.get("GEO_SKIP_EMBED") == "1":
        return "skip"
    return _last_status


def warmup() -> str:
    """Load BGE once. Safe to call from a crawl job start."""
    if os.environ.get("GEO_SKIP_EMBED") == "1":
        return "skip"
    _load()
    return embedding_status()


def embed_passages(texts: list[str]) -> list[list[float] | None]:
    global _last_status
    model = _load()
    if model is None or not texts:
        return [None for _ in texts]
    try:
        vectors = [vector.tolist() for vector in model.embed(texts)]
        _last_status = "ok"
        return vectors
    except Exception:
        _last_status = "fail"
        return [None for _ in texts]


def embed_query(text: str) -> list[float] | None:
    global _last_status, _query_cache
    if os.environ.get("GEO_SKIP_EMBED") == "1":
        _last_status = "skip"
        return None
    key = text.strip()
    if not key:
        return None
    if _query_cache and _query_cache[0] == key:
        _last_status = "ok"
        return _query_cache[1]
    model = _load()
    if model is None:
        return None
    try:
        if hasattr(model, "query_embed"):
            vector = next(iter(model.query_embed([key])))
        else:
            vector = next(iter(model.embed(["为这个句子生成表示以用于检索相关文章：" + key])))
        values = vector.tolist()
        _query_cache = (key, values)
        _last_status = "ok"
        return values
    except Exception:
        _last_status = "fail"
        return None


def _load():
    global _model, _last_status
    if os.environ.get("GEO_SKIP_EMBED") == "1":
        _last_status = "skip"
        return None
    if _model is False:
        _last_status = "fail"
        return None
    if _model is not None:
        return _model
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(CACHE))
    CACHE.mkdir(parents=True, exist_ok=True)
    try:
        from fastembed import TextEmbedding

        _model = TextEmbedding(MODEL_NAME, cache_dir=str(CACHE))
        _last_status = "ok"
    except Exception:
        _model = False
        _last_status = "fail"
        return None
    return _model
