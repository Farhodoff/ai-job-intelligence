from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import IngestRun, Job, RawSnapshot, Source
from app.extract.htmlutil import content_hash, html_to_text
from app.extract.pipeline import extract_job
from app.ingest import japan_dev, tokyo_dev
from app.ingest.http import PoliteClient
from app.search.dedup import mark_duplicates
from app.search.embeddings import upsert_embedding

ADAPTERS = {
    japan_dev.SOURCE_SLUG: japan_dev,
    tokyo_dev.SOURCE_SLUG: tokyo_dev,
}


def run_ingest(db: Session, trigger: str = "manual", max_jobs: int | None = None) -> IngestRun:
    settings = get_settings()
    limit = settings.ingest_max_jobs if max_jobs is None else max_jobs
    run = IngestRun(status="running", trigger=trigger, stats={})
    db.add(run)
    db.commit()
    db.refresh(run)

    stats = {
        "sources": {},
        "jobs_upserted": 0,
        "jobs_closed": 0,
        "duplicates_marked": 0,
        "snapshots": 0,
    }
    try:
        with PoliteClient() as client:
            for source in db.query(Source).order_by(Source.id.asc()).all():
                stats["sources"][source.slug] = _ingest_source(db, client, source, run, limit)
        stats["jobs_closed"] = _close_missing_jobs(db)
        db.flush()
        stats["duplicates_marked"] = mark_duplicates(db)
        stats["jobs_upserted"] = sum(item.get("upserted", 0) for item in stats["sources"].values())
        stats["snapshots"] = sum(item.get("snapshots", 0) for item in stats["sources"].values())
        run.status = "completed"
        run.stats = stats
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:
        db.rollback()
        run = db.get(IngestRun, run.id)
        if run:
            run.status = "failed"
            run.error = str(exc)
            run.stats = stats
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(run)
        raise


def _ingest_source(db: Session, client: PoliteClient, source: Source, run: IngestRun, limit: int) -> dict:
    adapter = ADAPTERS[source.slug]
    source_stats = {
        "discovered": 0,
        "fetched": 0,
        "upserted": 0,
        "snapshots": 0,
        "skipped": 0,
        "blocked": False,
        "reason": None,
    }
    sitemap = client.fetch(adapter.SITEMAP_URL)
    if sitemap.blocked or sitemap.status != 200:
        source_stats["blocked"] = sitemap.blocked
        source_stats["reason"] = sitemap.skipped_reason or f"sitemap_status_{sitemap.status}"
        return source_stats

    discovered_urls = adapter.discover_urls(sitemap.text)
    source_stats["discovered"] = len(discovered_urls)
    sitemap_ids = {adapter.external_id_from_url(url) for url in discovered_urls}
    urls = discovered_urls[:limit] if limit > 0 else discovered_urls

    seen_ids: set[str] = set()
    for url in urls:
        result = client.fetch(url)
        if result.blocked:
            source_stats["blocked"] = True
            source_stats["reason"] = result.skipped_reason or "bot_challenge"
            source_stats["skipped"] += 1
            break
        if result.status in {404, 410}:
            _mark_closed_by_url(db, source.id, url)
            continue
        if result.status != 200 or not result.text:
            source_stats["skipped"] += 1
            continue

        source_stats["fetched"] += 1
        external_id = adapter.external_id_from_url(url)
        seen_ids.add(external_id)
        text = html_to_text(result.text)
        snapshot = RawSnapshot(
            source_id=source.id,
            ingest_run_id=run.id,
            url=url,
            external_id=external_id,
            content_hash=content_hash(result.text),
            html=result.text,
            text=text,
            http_status=result.status,
        )
        db.add(snapshot)
        source_stats["snapshots"] += 1

        job = (
            db.query(Job)
            .filter(Job.source_id == source.id, Job.external_id == external_id)
            .one_or_none()
        )
        if job is None:
            job = Job(
                source_id=source.id,
                external_id=external_id,
                url=url,
                title=external_id,
                company="Unknown",
            )
            db.add(job)
            db.flush()

        extraction = extract_job(db, job, result.text, source.slug)
        if extraction is None:
            source_stats["skipped"] += 1
            continue
        job.status = "open"
        job.miss_count = 0
        job.closed_at = None
        job.last_seen_at = datetime.now(timezone.utc)
        job.url = url
        db.flush()
        upsert_embedding(db, job)
        source_stats["upserted"] += 1

    # Closed detection uses the full sitemap, not the optional fetch cap.
    _bump_missing(db, source.id, sitemap_ids if not source_stats["blocked"] else seen_ids)
    db.commit()
    return source_stats


def _mark_closed_by_url(db: Session, source_id: int, url: str) -> None:
    job = db.query(Job).filter(Job.source_id == source_id, Job.url == url).one_or_none()
    if job and job.status != "closed":
        job.status = "closed"
        job.closed_at = datetime.now(timezone.utc)


def _bump_missing(db: Session, source_id: int, seen_ids: set[str]) -> None:
    if not seen_ids:
        return
    jobs = db.query(Job).filter(Job.source_id == source_id, Job.status == "open").all()
    for job in jobs:
        if job.external_id not in seen_ids:
            job.miss_count += 1


def _close_missing_jobs(db: Session) -> int:
    threshold = get_settings().closed_miss_threshold
    closed = 0
    jobs = db.query(Job).filter(Job.status == "open", Job.miss_count >= threshold).all()
    now = datetime.now(timezone.utc)
    for job in jobs:
        job.status = "closed"
        job.closed_at = now
        closed += 1
    return closed
