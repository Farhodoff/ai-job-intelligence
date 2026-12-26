from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingest.lifecycle import LISTABLE_STATUSES
from app.search.semantic import encode_query, semantic_available

LISTABLE = tuple(sorted(LISTABLE_STATUSES))


@dataclass
class SearchHit:
    job_id: int
    keyword_rank: int | None
    semantic_rank: int | None
    keyword_score: float | None
    semantic_score: float | None
    fused_score: float
    mode: str


@dataclass
class SearchResult:
    query: str
    mode: str
    fallback: str | None
    total: int
    limit: int
    offset: int
    hits: list[SearchHit]


def search_jobs(
    db: Session,
    query: str,
    *,
    mode: str = "hybrid",
    limit: int = 20,
    offset: int = 0,
    threshold: float | None = None,
) -> SearchResult:
    mode = mode if mode in {"hybrid", "keyword", "semantic"} else "hybrid"
    settings = get_settings()
    fallback = None
    effective = mode
    if mode in {"hybrid", "semantic"} and not semantic_available():
        effective = "keyword"
        fallback = "lexical"
    query_vector = None
    if effective in {"hybrid", "semantic"}:
        try:
            query_vector = encode_query(query)
        except Exception:
            effective = "keyword"
            fallback = "lexical"
            query_vector = None

    params = {
        "q": query,
        "like": f"%{query}%",
        "limit": limit,
        "offset": offset,
        "threshold": threshold,
        "rrf_k": settings.search_rrf_k,
        "version": settings.semantic_embedding_version,
        "dimension": settings.semantic_embedding_dim,
        "model_name": settings.semantic_model_name,
        "model_revision": settings.semantic_model_revision,
        "qv": _vector_literal(query_vector) if query_vector is not None else None,
        "listable": list(LISTABLE),
    }
    sql = _sql_for_mode(effective, threshold is not None)
    rows = db.execute(text(sql), params).mappings().all()
    count_sql = _count_sql_for_mode(effective, threshold is not None)
    total = int(db.execute(text(count_sql), params).scalar() or 0)
    hits = [
        SearchHit(
            job_id=int(row["job_id"]),
            keyword_rank=row["keyword_rank"],
            semantic_rank=row["semantic_rank"],
            keyword_score=row["keyword_score"],
            semantic_score=row["semantic_score"],
            fused_score=float(row["fused_score"] or 0.0),
            mode=effective,
        )
        for row in rows
    ]
    return SearchResult(
        query=query,
        mode=effective,
        fallback=fallback,
        total=total,
        limit=limit,
        offset=offset,
        hits=hits,
    )


def _vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def _keyword_cte() -> str:
    return """
    keyword AS (
        SELECT
            j.id AS job_id,
            (
                CASE WHEN j.title ILIKE :like THEN 1.2 ELSE 0 END
                + CASE WHEN j.company ILIKE :like THEN 0.6 ELSE 0 END
                + CASE WHEN j.description_text ILIKE :like THEN 0.4 ELSE 0 END
                + similarity(j.title, :q)
                + 0.5 * similarity(j.company, :q)
                + 0.25 * similarity(left(j.description_text, 2000), :q)
                + CASE WHEN EXISTS (
                    SELECT 1
                    FROM jsonb_array_elements_text(COALESCE(j.stack, '[]'::jsonb)) AS skill(value)
                    WHERE skill.value ILIKE :like OR similarity(skill.value, :q) >= 0.4
                ) THEN 0.8 ELSE 0 END
            ) AS keyword_score
        FROM jobs j
        WHERE j.status IN ('active', 'open', 'suspected_closed')
          AND j.duplicate_of_id IS NULL
    ),
    keyword_ranked AS (
        SELECT
            job_id,
            keyword_score,
            RANK() OVER (ORDER BY keyword_score DESC, job_id ASC) AS keyword_rank
        FROM keyword
        WHERE keyword_score >= 0.12
    )
    """


def _semantic_cte(has_threshold: bool) -> str:
    threshold_clause = (
        "AND (1 - (e.embedding <=> CAST(:qv AS vector))) >= :threshold" if has_threshold else ""
    )
    return f"""
    semantic AS (
        SELECT
            e.job_id,
            (1 - (e.embedding <=> CAST(:qv AS vector))) AS semantic_score
        FROM job_semantic_embeddings e
        JOIN jobs j ON j.id = e.job_id
        WHERE e.status = 'ready'
          AND e.embedding IS NOT NULL
          AND e.embedding_version = :version
          AND e.dimension = :dimension
          AND e.model_name = :model_name
          AND e.model_revision = :model_revision
          AND j.status IN ('active', 'open', 'suspected_closed')
          AND j.duplicate_of_id IS NULL
          {threshold_clause}
    ),
    semantic_ranked AS (
        SELECT
            job_id,
            semantic_score,
            RANK() OVER (ORDER BY semantic_score DESC, job_id ASC) AS semantic_rank
        FROM semantic
    )
    """


def _sql_for_mode(mode: str, has_threshold: bool) -> str:
    if mode == "keyword":
        return f"""
        WITH {_keyword_cte()}
        SELECT
            job_id,
            keyword_rank,
            NULL::int AS semantic_rank,
            keyword_score,
            NULL::float AS semantic_score,
            keyword_score AS fused_score
        FROM keyword_ranked
        ORDER BY keyword_score DESC, job_id ASC
        LIMIT :limit OFFSET :offset
        """
    if mode == "semantic":
        return f"""
        WITH {_semantic_cte(has_threshold)}
        SELECT
            job_id,
            NULL::int AS keyword_rank,
            semantic_rank,
            NULL::float AS keyword_score,
            semantic_score,
            semantic_score AS fused_score
        FROM semantic_ranked
        ORDER BY semantic_score DESC, job_id ASC
        LIMIT :limit OFFSET :offset
        """
    threshold_filter = "WHERE fused_score >= :threshold" if has_threshold else ""
    return f"""
    WITH {_keyword_cte()},
    {_semantic_cte(has_threshold)},
    fused AS (
        SELECT
            COALESCE(k.job_id, s.job_id) AS job_id,
            k.keyword_rank,
            s.semantic_rank,
            k.keyword_score,
            s.semantic_score,
            COALESCE(1.0 / (:rrf_k + k.keyword_rank), 0)
              + COALESCE(1.0 / (:rrf_k + s.semantic_rank), 0) AS fused_score
        FROM keyword_ranked k
        FULL OUTER JOIN semantic_ranked s ON s.job_id = k.job_id
    )
    SELECT *
    FROM fused
    {threshold_filter}
    ORDER BY fused_score DESC, job_id ASC
    LIMIT :limit OFFSET :offset
    """


def _count_sql_for_mode(mode: str, has_threshold: bool) -> str:
    if mode == "keyword":
        return f"WITH {_keyword_cte()} SELECT count(*) FROM keyword_ranked"
    if mode == "semantic":
        return f"WITH {_semantic_cte(has_threshold)} SELECT count(*) FROM semantic_ranked"
    threshold_filter = "WHERE fused_score >= :threshold" if has_threshold else ""
    return f"""
    WITH {_keyword_cte()},
    {_semantic_cte(has_threshold)},
    fused AS (
        SELECT
            COALESCE(1.0 / (:rrf_k + k.keyword_rank), 0)
              + COALESCE(1.0 / (:rrf_k + s.semantic_rank), 0) AS fused_score
        FROM keyword_ranked k
        FULL OUTER JOIN semantic_ranked s ON s.job_id = k.job_id
    )
    SELECT count(*) FROM fused
    {threshold_filter}
    """
