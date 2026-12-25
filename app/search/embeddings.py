import hashlib
import logging
import math
import re

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Job, JobEmbedding

logger = logging.getLogger(__name__)


def embed_text(text: str) -> list[float]:
    settings = get_settings()
    if settings.openai_api_key:
        vector = _openai_embed(text)
        if vector:
            return vector
    return hash_embed(text, settings.embedding_dim)


def hash_embed(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    tokens = re.findall(r"[A-Za-z0-9+#.]{2,}|[\u3040-\u30ff\u4e00-\u9fff]{1,}", text.lower())
    if not tokens:
        tokens = ["empty"]
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(value * value for value in vec)) or 1.0
    return [value / norm for value in vec]


def _openai_embed(text: str) -> list[float] | None:
    settings = get_settings()
    try:
        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            response = client.post(
                f"{settings.openai_base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={"model": settings.openai_embedding_model, "input": text[:8000]},
            )
            response.raise_for_status()
            return response.json()["data"][0]["embedding"]
    except Exception:
        logger.exception("Embedding request failed; falling back to hash embedding")
        return None


def upsert_embedding(db: Session, job: Job) -> None:
    payload = " ".join(
        [
            job.title,
            job.company,
            job.location or "",
            " ".join(job.stack or []),
            job.description_text[:4000],
        ]
    )
    vector = embed_text(payload)
    if job.embedding is None:
        db.add(JobEmbedding(job_id=job.id, embedding=vector))
    else:
        job.embedding.embedding = vector
