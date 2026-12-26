import hashlib
import logging
import math
import re

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Job, JobEmbedding, JobSemanticEmbedding
from app.search.semantic import SemanticModelError, encode_passage, semantic_available

logger = logging.getLogger(__name__)


def embed_text(text: str) -> list[float]:
    """Hash embedding kept only as a lexical fallback. It is not semantic."""
    return hash_embed(text, get_settings().embedding_dim)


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


def job_passage(job: Job) -> str:
    return " ".join(
        [
            job.title or "",
            job.company or "",
            job.location or "",
            " ".join(job.stack or []),
            (job.description_text or "")[:4000],
        ]
    ).strip()


def upsert_embedding(db: Session, job: Job) -> None:
    payload = job_passage(job)
    vector = hash_embed(payload, get_settings().embedding_dim)
    if job.embedding is None:
        db.add(JobEmbedding(job_id=job.id, embedding=vector))
    else:
        job.embedding.embedding = vector
    upsert_semantic_embedding(db, job, payload)


def upsert_semantic_embedding(db: Session, job: Job, payload: str | None = None) -> JobSemanticEmbedding:
    settings = get_settings()
    text = payload if payload is not None else job_passage(job)
    row = job.semantic_embedding
    if row is None:
        row = JobSemanticEmbedding(
            job_id=job.id,
            model_name=settings.semantic_model_name,
            model_revision=settings.semantic_model_revision,
            embedding_version=settings.semantic_embedding_version,
            dimension=settings.semantic_embedding_dim,
            status="unknown",
        )
        db.add(row)
        job.semantic_embedding = row
    row.model_name = settings.semantic_model_name
    row.model_revision = settings.semantic_model_revision
    row.embedding_version = settings.semantic_embedding_version
    row.dimension = settings.semantic_embedding_dim
    if not semantic_available():
        row.embedding = None
        row.status = "unknown"
        row.error = "semantic_model_unavailable"
        return row
    try:
        row.embedding = encode_passage(text)
        row.status = "ready"
        row.error = None
    except (SemanticModelError, Exception) as exc:
        logger.exception("Semantic embedding failed for job %s", job.id)
        row.embedding = None
        row.status = "error"
        row.error = type(exc).__name__
    return row


def semantic_row_is_current(row: JobSemanticEmbedding | None) -> bool:
    if row is None or row.status != "ready" or row.embedding is None:
        return False
    settings = get_settings()
    return (
        row.embedding_version == settings.semantic_embedding_version
        and row.dimension == settings.semantic_embedding_dim
        and row.model_name == settings.semantic_model_name
        and row.model_revision == settings.semantic_model_revision
        and len(row.embedding) == settings.semantic_embedding_dim
    )
