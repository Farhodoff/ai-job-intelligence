from datetime import datetime, timezone
from time import monotonic

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import IngestRun, Job, RawSnapshot, Source
from app.extract.htmlutil import content_hash, html_to_text
from app.extract.pipeline import extract_job
from app.extract.version import EXTRACTION_VERSION
from app.ingest import greenhouse, japan_dev, lever, tokyo_dev
from app.ingest.canonical import canonical_url
from app.ingest.http import FetchResult, PoliteClient
from app.ingest.lifecycle import apply_complete_crawl_misses, apply_out_of_scope, mark_checked, mark_closed, mark_seen
from app.ingest.queue import release_run, utcnow
from app.observability import log_event
from app.search.dedup import mark_duplicates
from app.search.embeddings import upsert_embedding

ADAPTERS = {
    japan_dev.SOURCE_SLUG: japan_dev,
    tokyo_dev.SOURCE_SLUG: tokyo_dev,
    lever.SOURCE_SLUG: lever,
    greenhouse.SOURCE_SLUG: greenhouse,
}


def empty_stats() -> dict:
    return {
        "discovered": 0,
        "fetched": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "skipped": 0,
        "blocked": 0,
        "failed": 0,
        "snapshots": 0,
        "extraction_skipped": 0,
        "duration_ms": 0,
        "sources": {},
    }


def run_ingest(
    db: Session,
    trigger: str = "manual",
    max_jobs: int | None = None,
    client: PoliteClient | None = None,
    run: IngestRun | None = None,
) -> IngestRun:
    if run is None:
        run = IngestRun(status="running", trigger=trigger, stats={}, started_at=utcnow(), queued_at=utcnow())
        db.add(run)
        db.commit()
        db.refresh(run)
    return execute_run(db, run, client=client, max_jobs=max_jobs)


def execute_run(
    db: Session,
    run: IngestRun,
    client: PoliteClient | None = None,
    max_jobs: int | None = None,
) -> IngestRun:
    settings = get_settings()
    limit = run.max_jobs if max_jobs is None else max_jobs
    if limit is None:
        limit = settings.ingest_max_jobs
    started = monotonic()
    stats = empty_stats()
    owns_client = client is None
    client = client or PoliteClient()
    source_results: list[str] = []
    try:
        sources = db.query(Source).order_by(Source.id.asc()).all()
        if run.source_slug:
            sources = [source for source in sources if source.slug == run.source_slug]
        for source in sources:
            source_stats = _ingest_source(db, client, source, run, limit)
            stats["sources"][source.slug] = source_stats
            for key in (
                "discovered",
                "fetched",
                "created",
                "updated",
                "unchanged",
                "skipped",
                "blocked",
                "failed",
                "snapshots",
                "extraction_skipped",
            ):
                stats[key] += source_stats.get(key, 0)
            source_results.append(source_stats["result"])
        db.flush()
        stats["duplicates_marked"] = mark_duplicates(db)
        stats["duration_ms"] = int((monotonic() - started) * 1000)
        run.stats = stats
        run.finished_at = utcnow()
        run.status = _final_status(source_results)
        if run.status == "failed":
            run.error_type = run.error_type or "failed"
        db.commit()
        db.refresh(run)
        log_event("run_finished", run_id=run.id, status=run.status, duration_ms=stats["duration_ms"])
        try:
            from app.monitor.engine import evaluate_after_ingest

            evaluate_after_ingest(db, run)
        except Exception:
            log_event("monitor_failed", run_id=run.id)
        return run
    except Exception as exc:
        db.rollback()
        run = db.get(IngestRun, run.id)
        if run:
            run.status = "failed"
            run.error = type(exc).__name__
            run.error_type = "failed"
            run.stats = stats
            run.finished_at = utcnow()
            db.commit()
            db.refresh(run)
        log_event("run_failed", run_id=getattr(run, "id", None), error_type="failed")
        raise
    finally:
        if run is not None:
            release_run(db, run)
        if owns_client:
            client.close()


def _ingest_source(db: Session, client: PoliteClient, source: Source, run: IngestRun, limit: int) -> dict:
    adapter = ADAPTERS.get(source.slug)
    stats = {
        "discovered": 0,
        "fetched": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "skipped": 0,
        "blocked": 0,
        "failed": 0,
        "snapshots": 0,
        "extraction_skipped": 0,
        "complete": False,
        "result": "completed",
        "reason": None,
        "live_crawl": True,
    }
    if adapter is None or not getattr(adapter, "LIVE_CRAWL", True):
        stats["live_crawl"] = False
        stats["complete"] = True
        stats["reason"] = "manual_source_skipped"
        return stats
    if getattr(adapter, "DISCOVERY", "sitemap") == "feed":
        return _ingest_feed_source(db, client, source, run, adapter, limit, stats)

    sitemap = client.fetch(adapter.SITEMAP_URL)
    if sitemap.error_type in {"blocked", "rate_limited", "timeout", "server_error"} or sitemap.status != 200:
        stats["result"] = "blocked" if sitemap.error_type == "blocked" else "failed"
        stats["blocked"] = 1 if sitemap.error_type == "blocked" else 0
        stats["failed"] = 0 if sitemap.error_type == "blocked" else 1
        stats["reason"] = sitemap.error_type or f"sitemap_status_{sitemap.status}"
        log_event("source_failed", run_id=run.id, source=source.slug, error_type=stats["reason"])
        return stats

    discovered_urls = adapter.discover_urls(sitemap.text)
    stats["discovered"] = len(discovered_urls)
    limited = limit > 0 and len(discovered_urls) > limit
    urls = discovered_urls[:limit] if limit > 0 else discovered_urls
    interrupted = False
    deadline = monotonic() + get_settings().ingest_run_timeout_seconds

    for url in urls:
        if monotonic() > deadline:
            interrupted = True
            stats["failed"] += 1
            stats["reason"] = "timeout"
            log_event("source_timeout", run_id=run.id, source=source.slug, error_type="timeout")
            break
        result = client.fetch(url)
        outcome = _handle_job_fetch(db, source, run, adapter, url, result, stats)
        if outcome == "interrupt":
            interrupted = True
            break

    complete = (not interrupted) and (not limited) and stats["blocked"] == 0
    stats["complete"] = complete
    if complete:
        jobs = db.query(Job).filter(Job.source_id == source.id, Job.status != "closed").all()
        apply_complete_crawl_misses(
            jobs,
            {adapter.external_id_from_url(url) for url in discovered_urls},
        )
    if interrupted and stats["blocked"]:
        stats["result"] = "blocked"
    elif interrupted or stats["failed"]:
        stats["result"] = "partial" if stats["fetched"] else "failed"
    db.commit()
    return stats


def _ingest_feed_source(db, client, source, run, adapter, limit: int, stats: dict) -> dict:
    discovery = adapter.discover_feed(client)
    items = discovery.get("items") or []
    stats["discovered"] = int(discovery.get("discovered") or len(items))
    stats["blocked"] = int(discovery.get("blocked") or 0)
    stats["failed"] = int(discovery.get("failed") or 0)
    stats["reason"] = discovery.get("reason")
    feed_complete = bool(discovery.get("complete"))
    if stats["blocked"] and not items:
        stats["result"] = "blocked"
        stats["complete"] = False
        db.commit()
        return stats
    if not feed_complete and not items:
        stats["result"] = "failed"
        stats["complete"] = False
        db.commit()
        return stats

    limited = limit > 0 and len(items) > limit
    selected = items[:limit] if limit > 0 else items
    interrupted = False
    deadline = monotonic() + get_settings().ingest_run_timeout_seconds
    for item in selected:
        if monotonic() > deadline:
            interrupted = True
            stats["failed"] += 1
            stats["reason"] = "timeout"
            break
        html = item.get("html") or ""
        result = FetchResult(url=item["url"], status=200, text=html)
        outcome = _handle_job_fetch(
            db,
            source,
            run,
            adapter,
            item["url"],
            result,
            stats,
            external_id=item.get("external_id"),
            live_crawl=True,
        )
        if outcome == "interrupt":
            interrupted = True
            break

    complete = feed_complete and (not interrupted) and (not limited) and stats["blocked"] == 0
    stats["complete"] = complete
    target_ids = {str(item.get("external_id")) for item in items if item.get("external_id")}
    published_ids = set(discovery.get("published_ids") or [])
    jobs = db.query(Job).filter(Job.source_id == source.id, Job.status != "closed").all()
    apply_out_of_scope(jobs, published_ids, target_ids)
    if complete:
        apply_complete_crawl_misses(jobs, published_ids)
    if interrupted and stats["blocked"]:
        stats["result"] = "blocked"
    elif interrupted or stats["failed"] or not feed_complete:
        stats["result"] = "partial" if stats["fetched"] else "failed"
    db.commit()
    return stats


def _handle_job_fetch(
    db,
    source,
    run,
    adapter,
    url,
    result: FetchResult,
    stats: dict,
    external_id: str | None = None,
    live_crawl: bool = True,
) -> str:
    external_id = external_id or adapter.external_id_from_url(url)
    job = (
        db.query(Job)
        .filter(Job.source_id == source.id, Job.external_id == external_id)
        .one_or_none()
    )
    if result.error_type == "blocked":
        stats["blocked"] += 1
        stats["skipped"] += 1
        stats["reason"] = "blocked"
        log_event("fetch_blocked", run_id=run.id, source=source.slug, error_type="blocked")
        return "interrupt"
    if result.error_type in {"timeout", "rate_limited", "server_error"}:
        stats["failed"] += 1
        stats["reason"] = result.error_type
        log_event("fetch_failed", run_id=run.id, source=source.slug, error_type=result.error_type)
        return "interrupt"
    if result.error_type == "not_found" or result.status in {404, 410}:
        if job:
            mark_closed(job, f"http_{result.status}")
        stats["skipped"] += 1
        return "missing"
    if result.status != 200 or not result.text:
        stats["skipped"] += 1
        stats["failed"] += 1
        return "skip"

    stats["fetched"] += 1
    digest = content_hash(result.text)
    now = datetime.now(timezone.utc)
    if job is None:
        job = Job(
            source_id=source.id,
            external_id=external_id,
            url=url,
            canonical_url=canonical_url(url),
            title=external_id,
            company="Unknown",
            status="unknown",
        )
        db.add(job)
        db.flush()
        created = True
    else:
        created = False
        job.canonical_url = job.canonical_url or canonical_url(url)

    unchanged = (
        not created
        and job.content_hash == digest
        and job.extraction_version == EXTRACTION_VERSION
    )
    mark_checked(job)
    if unchanged:
        mark_seen(job)
        stats["unchanged"] += 1
        stats["extraction_skipped"] += 1
        db.flush()
        return "seen"

    snapshot = RawSnapshot(
        source_id=source.id,
        ingest_run_id=run.id,
        url=url,
        external_id=external_id,
        content_hash=digest,
        html=result.text,
        text=html_to_text(result.text),
        http_status=result.status,
    )
    db.add(snapshot)
    stats["snapshots"] += 1
    db.flush()

    extraction = extract_job(db, job, result.text, source.slug)
    if extraction is None:
        stats["skipped"] += 1
        stats["failed"] += 1
        log_event("parse_error", run_id=run.id, source=source.slug, error_type="parse_error")
        return "skip"

    job.content_hash = digest
    job.extraction_version = EXTRACTION_VERSION
    job.url = url
    job.canonical_url = canonical_url(url)
    job.last_changed_at = now
    job.labels = {
        **(job.labels or {}),
        "ingest_kind": "live" if live_crawl else "manual",
        "live_crawl": live_crawl,
    }
    mark_seen(job)
    db.flush()
    upsert_embedding(db, job)
    if created:
        stats["created"] += 1
    else:
        stats["updated"] += 1
    return "seen"


def _final_status(results: list[str]) -> str:
    if not results:
        return "failed"
    unique = set(results)
    if unique == {"completed"}:
        return "completed"
    if unique == {"blocked"}:
        return "blocked"
    if unique == {"failed"}:
        return "failed"
    if "completed" in unique or "partial" in unique:
        return "partial"
    if "blocked" in unique:
        return "partial"
    return "failed"
