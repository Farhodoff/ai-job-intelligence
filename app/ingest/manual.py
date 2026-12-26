from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import IngestRun, Job, RawSnapshot, Source
from app.extract.htmlutil import content_hash, html_to_text
from app.extract.pipeline import extract_job
from app.extract.version import EXTRACTION_VERSION
from app.ingest.canonical import canonical_url
from app.ingest.lifecycle import mark_seen
from app.ingest.posting_html import posting_html
from app.ingest.queue import utcnow
from app.search.dedup import mark_duplicates
from app.search.embeddings import upsert_embedding
from app.security.urls import is_safe_http_url

SOURCE_SLUG = "manual"
LIVE_CRAWL = False


def import_records(db: Session, records: list[dict], trigger: str = "manual_import") -> IngestRun:
    source = db.query(Source).filter(Source.slug == SOURCE_SLUG).one()
    run = IngestRun(
        status="running",
        trigger=trigger,
        source_slug=SOURCE_SLUG,
        stats={},
        started_at=utcnow(),
        queued_at=utcnow(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    stats = {
        "discovered": len(records),
        "fetched": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "skipped": 0,
        "blocked": 0,
        "failed": 0,
        "snapshots": 0,
        "extraction_skipped": 0,
        "complete": True,
        "live_crawl": False,
        "sources": {SOURCE_SLUG: {"result": "completed", "complete": True, "live_crawl": False}},
    }
    try:
        for record in records:
            outcome = _import_one(db, source, run, record, stats)
            if outcome == "failed":
                stats["failed"] += 1
        db.flush()
        stats["duplicates_marked"] = mark_duplicates(db)
        run.stats = stats
        run.finished_at = utcnow()
        run.status = "completed" if stats["failed"] == 0 else ("partial" if stats["created"] or stats["updated"] else "failed")
        db.commit()
        db.refresh(run)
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
        raise


def parse_import_payload(payload: str, fmt: str) -> list[dict]:
    kind = fmt.strip().lower()
    if kind == "json":
        data = json.loads(payload)
        if isinstance(data, dict):
            data = data.get("jobs") or data.get("items") or [data]
        if not isinstance(data, list):
            raise ValueError("JSON import must be an object or list")
        return [_normalize_record(item, "json") for item in data]
    if kind == "csv":
        reader = csv.DictReader(io.StringIO(payload))
        return [_normalize_record(row, "csv") for row in reader]
    raise ValueError("format must be csv or json")


def _normalize_record(item: dict, fmt: str) -> dict:
    if not isinstance(item, dict):
        raise ValueError("Each import record must be an object")
    url = str(item.get("url") or item.get("source_url") or "").strip()
    text = str(item.get("text") or item.get("description") or item.get("html") or "").strip()
    return {
        "url": url,
        "title": str(item.get("title") or "").strip(),
        "company": str(item.get("company") or "").strip(),
        "text": text,
        "location": str(item.get("location") or "").strip() or None,
        "format": fmt,
    }


def _import_one(db: Session, source: Source, run: IngestRun, record: dict, stats: dict) -> str:
    url = str(record.get("url") or "").strip()
    text = str(record.get("text") or "").strip()
    if not is_safe_http_url(url) or not text:
        stats["skipped"] += 1
        return "failed"
    title = str(record.get("title") or "").strip() or url
    company = str(record.get("company") or "").strip() or "Unknown"
    html = text if "<html" in text.lower() or "<script" in text.lower() else posting_html(
        title=title,
        company=company,
        description=text,
        url=url,
        location=record.get("location"),
    )
    external_id = _external_id(url)
    digest = content_hash(html)
    job = (
        db.query(Job)
        .filter(Job.source_id == source.id, Job.external_id == external_id)
        .one_or_none()
    )
    created = job is None
    if job is None:
        job = Job(
            source_id=source.id,
            external_id=external_id,
            url=url,
            canonical_url=canonical_url(url),
            title=title,
            company=company,
            status="unknown",
        )
        db.add(job)
        db.flush()
    unchanged = not created and job.content_hash == digest and job.extraction_version == EXTRACTION_VERSION
    stats["fetched"] += 1
    if unchanged:
        mark_seen(job)
        _stamp_provenance(job, record, live_crawl=False)
        stats["unchanged"] += 1
        stats["extraction_skipped"] += 1
        return "unchanged"
    snapshot = RawSnapshot(
        source_id=source.id,
        ingest_run_id=run.id,
        url=url,
        external_id=external_id,
        content_hash=digest,
        html=html,
        text=html_to_text(html),
        http_status=0,
    )
    db.add(snapshot)
    stats["snapshots"] += 1
    db.flush()
    extraction = extract_job(db, job, html, SOURCE_SLUG)
    if extraction is None:
        stats["skipped"] += 1
        return "failed"
    job.content_hash = digest
    job.extraction_version = EXTRACTION_VERSION
    job.url = url
    job.canonical_url = canonical_url(url)
    job.last_changed_at = datetime.now(timezone.utc)
    mark_seen(job)
    _stamp_provenance(job, record, live_crawl=False)
    db.flush()
    upsert_embedding(db, job)
    if created:
        stats["created"] += 1
        return "created"
    stats["updated"] += 1
    return "updated"


def _stamp_provenance(job: Job, record: dict, live_crawl: bool) -> None:
    observed = datetime.now(timezone.utc).isoformat()
    job.labels = {
        **(job.labels or {}),
        "source": SOURCE_SLUG,
        "ingest_kind": "manual",
        "live_crawl": False,
        "live_verified": False,
        "verification_status": "imported_unverified",
        "provenance": {
            "method": "manual_import",
            "source_url": job.url,
            "original_url": job.url,
            "format": record.get("format") or "text",
            "imported_at": observed,
            "observed_at": observed,
            "live_verified": False,
        },
    }


def _external_id(url: str) -> str:
    digest = hashlib.sha256(canonical_url(url).encode("utf-8")).hexdigest()[:24]
    return f"manual:{digest}"


def main() -> None:
    import argparse
    from pathlib import Path

    from app.db.session import SessionLocal, init_db

    parser = argparse.ArgumentParser(description="Manual vacancy import; not a live crawl")
    parser.add_argument("--file", required=True)
    parser.add_argument("--format", choices=["csv", "json", "text"], default="json")
    parser.add_argument("--url")
    parser.add_argument("--title", default="")
    parser.add_argument("--company", default="")
    args = parser.parse_args()
    init_db()
    raw = Path(args.file).read_text(encoding="utf-8")
    if args.format == "text":
        if not args.url:
            raise SystemExit("--url is required for text import")
        records = [{"url": args.url, "title": args.title, "company": args.company, "text": raw, "format": "text"}]
    else:
        records = parse_import_payload(raw, args.format)
    db = SessionLocal()
    try:
        run = import_records(db, records)
        print(json.dumps({"run_id": run.id, "status": run.status, "stats": run.stats}, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
