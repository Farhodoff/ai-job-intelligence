from __future__ import annotations

import logging
from functools import lru_cache

from app.config import get_settings

logger = logging.getLogger(__name__)

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


class SemanticModelError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _load_model():
    settings = get_settings()
    if not settings.semantic_embedding_enabled:
        raise SemanticModelError("semantic embeddings disabled")
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise SemanticModelError("sentence-transformers is not installed") from exc
    try:
        model = SentenceTransformer(
            settings.semantic_model_name,
            device="cpu",
            revision=settings.semantic_model_revision,
        )
    except Exception as exc:
        raise SemanticModelError(f"failed to load {settings.semantic_model_name}") from exc
    dim = int(model.get_embedding_dimension())
    if dim != settings.semantic_embedding_dim:
        raise SemanticModelError(f"model dimension {dim} != {settings.semantic_embedding_dim}")
    return model


def semantic_available() -> bool:
    try:
        _load_model()
        return True
    except SemanticModelError:
        return False
    except Exception:
        logger.exception("Semantic model availability check failed")
        return False


def semantic_status() -> dict:
    settings = get_settings()
    available = semantic_available()
    return {
        "available": available,
        "model_name": settings.semantic_model_name,
        "model_revision": settings.semantic_model_revision,
        "embedding_version": settings.semantic_embedding_version,
        "dimension": settings.semantic_embedding_dim,
        "device": "cpu",
        "fallback": None if available else "lexical",
    }


def encode_query(text: str) -> list[float]:
    return _encode(QUERY_PREFIX + (text or "").strip())


def encode_passage(text: str) -> list[float]:
    return _encode(PASSAGE_PREFIX + (text or "").strip())


def _encode(text: str) -> list[float]:
    model = _load_model()
    vector = model.encode(
        [text or "passage: empty"],
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )[0]
    values = [float(item) for item in vector.tolist()]
    expected = get_settings().semantic_embedding_dim
    if len(values) != expected:
        raise SemanticModelError(f"encoded dimension {len(values)} != {expected}")
    return values


def reset_model_cache() -> None:
    _load_model.cache_clear()
