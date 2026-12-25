import re

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Job, JobEmbedding


def normalize_title(title: str) -> str:
    value = title.lower()
    value = re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_company(company: str) -> str:
    value = company.lower()
    value = re.sub(r"\b(inc|kk|k\.k\.|ltd|co|corp|corporation|株式会社)\b", " ", value)
    value = re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def mark_duplicates(db: Session) -> int:
    jobs = db.query(Job).filter(Job.status == "open").order_by(Job.id.asc()).all()
    marked = 0
    seen: dict[tuple[str, str], Job] = {}
    for job in jobs:
        job.duplicate_of_id = None
        key = (normalize_company(job.company), normalize_title(job.title))
        if key in seen:
            job.duplicate_of_id = seen[key].id
            marked += 1
        else:
            seen[key] = job

    threshold = get_settings().duplicate_similarity_threshold
    embeddings = {
        row.job_id: row.embedding
        for row in db.query(JobEmbedding).all()
        if row.embedding is not None
    }
    open_jobs = [job for job in jobs if job.duplicate_of_id is None]
    for i, left in enumerate(open_jobs):
        left_vec = embeddings.get(left.id)
        if left_vec is None:
            continue
        for right in open_jobs[i + 1 :]:
            if right.duplicate_of_id is not None:
                continue
            if normalize_company(left.company) != normalize_company(right.company):
                continue
            if title_overlap(left.title, right.title) < 0.6:
                continue
            right_vec = embeddings.get(right.id)
            if right_vec is None:
                continue
            if cosine(left_vec, right_vec) >= threshold:
                right.duplicate_of_id = left.id
                marked += 1
    return marked


def title_overlap(left: str, right: str) -> float:
    left_tokens = set(normalize_title(left).split())
    right_tokens = set(normalize_title(right).split())
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    return float(dot)
