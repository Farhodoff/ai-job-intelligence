from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.db.models import IngestRun, Job, JobEmbedding, JobFact, JobSemanticEmbedding, RawSnapshot, Source, SourceLease
from app.extract.pipeline import extract_job
from app.ingest.http import PoliteClient, classify_response, parse_retry_after
from app.ingest.pipeline import execute_run
from app.ingest.queue import claim_next_run, enqueue_run, recover_stale_runs
from app.worker import process_once
from tests.conftest import source_id

FIXTURES = Path(__file__).parent / "fixtures" / "p12"
SITEMAP = "https://japan-dev.com/cdn/sitemaps/sitemap.xml"
TOKYO_SITEMAP = "https://www.tokyodev.com/sitemap.xml"
URL_A = "https://japan-dev.com/jobs/alpha/alpha-backend-engineer-a"
URL_B = "https://japan-dev.com/jobs/beta/beta-frontend-engineer-b"


class FakeClient:
    def __init__(self, mapping: dict[str, object]):
        self.mapping = mapping
        self.calls: list[str] = []

    def fetch(self, url: str):
        from app.ingest.http import FetchResult

        self.calls.append(url)
        payload = self.mapping.get(url)
        if payload is None:
            return FetchResult(url=url, status=404, text="", error_type="not_found", skipped_reason="not_found")
        if isinstance(payload, FetchResult):
            return payload
        status, text, error_type = payload
        return FetchResult(
            url=url,
            status=status,
            text=text,
            blocked=error_type == "blocked",
            error_type=error_type,
            skipped_reason=error_type,
        )

    def close(self) -> None:
        return None


def _html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _ok_map(job_a: str = "job_a.html", sitemap: str = "sitemap_ab.xml") -> dict:
    return {
        SITEMAP: (200, _html(sitemap), None),
        TOKYO_SITEMAP: (404, "", "not_found"),
        URL_A: (200, _html(job_a), None),
        URL_B: (200, _html("job_b.html"), None),
    }


def _run(db, mapping, max_jobs=0):
    run = enqueue_run(db, trigger="test", source_slug="japan_dev", max_jobs=max_jobs)
    claimed = claim_next_run(db, "test-worker")
    assert claimed is not None
    return execute_run(db, claimed, client=FakeClient(mapping), max_jobs=max_jobs)


@pytest.fixture
def clean_ingest(db, clean_jobs):
    db.rollback()
    db.query(SourceLease).delete()
    db.query(RawSnapshot).delete()
    db.query(IngestRun).delete()
    db.commit()
    yield
    db.rollback()
    db.query(SourceLease).delete()
    db.query(JobSemanticEmbedding).delete()
    db.query(JobEmbedding).delete()
    db.query(JobFact).delete()
    db.query(Job).delete()
    db.query(RawSnapshot).delete()
    db.query(IngestRun).delete()
    db.commit()


def test_identical_crawl_is_idempotent(db, clean_ingest) -> None:
    first = _run(db, _ok_map())
    second = _run(db, _ok_map())
    jobs = db.query(Job).filter(Job.source_id == source_id(db, "japan_dev")).all()
    snapshots = db.query(RawSnapshot).all()
    assert first.status == "completed"
    assert second.status == "completed"
    assert len(jobs) == 2
    assert first.stats["created"] == 2
    assert second.stats["unchanged"] == 2
    assert second.stats["extraction_skipped"] == 2
    assert second.stats["snapshots"] == 0
    assert len(snapshots) == 2
    assert first.stats["duration_ms"] >= 0


def test_changed_vacancy_updates_only_that_job(db, clean_ingest) -> None:
    _run(db, _ok_map())
    job_a = db.query(Job).filter(Job.external_id == "alpha-backend-engineer-a").one()
    job_b = db.query(Job).filter(Job.external_id == "beta-frontend-engineer-b").one()
    facts_b = db.query(JobFact).filter(JobFact.job_id == job_b.id, JobFact.is_current.is_(True)).count()
    changed = _run(db, _ok_map(job_a="job_a_changed.html"))
    db.refresh(job_a)
    db.refresh(job_b)
    assert changed.stats["updated"] == 1
    assert changed.stats["unchanged"] == 1
    assert job_a.jlpt_level == "n2"
    assert db.query(RawSnapshot).filter(RawSnapshot.external_id == "alpha-backend-engineer-a").count() == 2
    assert db.query(RawSnapshot).filter(RawSnapshot.external_id == "beta-frontend-engineer-b").count() == 1
    assert db.query(JobFact).filter(JobFact.job_id == job_a.id, JobFact.is_current.is_(False)).count() >= 1
    assert db.query(JobFact).filter(JobFact.job_id == job_b.id, JobFact.is_current.is_(True)).count() == facts_b


def test_rate_limit_timeout_5xx_captcha_and_partial_do_not_close(db, clean_ingest) -> None:
    _run(db, _ok_map())
    job_b = db.query(Job).filter(Job.external_id == "beta-frontend-engineer-b").one()

    rate = dict(_ok_map())
    rate[URL_B] = (429, "", "rate_limited")
    run_429 = _run(db, rate)
    db.refresh(job_b)
    assert run_429.status in {"partial", "failed"}
    assert job_b.status == "active"
    assert job_b.consecutive_misses == 0

    timeout = dict(_ok_map())
    timeout[URL_A] = (0, "", "timeout")
    run_timeout = _run(db, timeout)
    db.refresh(job_b)
    assert run_timeout.stats["sources"]["japan_dev"]["reason"] == "timeout"
    assert job_b.consecutive_misses == 0

    server = dict(_ok_map())
    server[SITEMAP] = (503, "upstream", "server_error")
    run_5xx = _run(db, server)
    db.refresh(job_b)
    assert run_5xx.status in {"failed", "partial"}
    assert job_b.status == "active"

    captcha = dict(_ok_map())
    captcha[URL_A] = (403, _html("challenge.html"), "blocked")
    run_block = _run(db, captcha)
    db.refresh(job_b)
    assert run_block.status in {"blocked", "partial"}
    assert job_b.consecutive_misses == 0

    partial = _run(db, _ok_map(), max_jobs=1)
    db.refresh(job_b)
    assert partial.stats["sources"]["japan_dev"]["complete"] is False
    assert job_b.status == "active"
    assert job_b.consecutive_misses == 0


def test_http_404_two_misses_and_reappearance(db, clean_ingest) -> None:
    _run(db, _ok_map())
    gone = dict(_ok_map())
    gone[URL_B] = (410, "", "not_found")
    closed = _run(db, gone)
    job_b = db.query(Job).filter(Job.external_id == "beta-frontend-engineer-b").one()
    assert job_b.status == "closed"
    assert closed.stats["fetched"] == 1

    _run(db, _ok_map())
    db.refresh(job_b)
    job_a = db.query(Job).filter(Job.external_id == "alpha-backend-engineer-a").one()
    assert job_a.status == "active"

    miss_map = {
        SITEMAP: (200, _html("sitemap_a.xml"), None),
        TOKYO_SITEMAP: (404, "", "not_found"),
        URL_A: (200, _html("job_a.html"), None),
    }
    first_miss = _run(db, miss_map)
    db.refresh(job_b)
    assert first_miss.stats["sources"]["japan_dev"]["complete"] is True
    assert job_b.status == "suspected_closed"
    assert job_b.consecutive_misses == 1

    second_miss = _run(db, miss_map)
    db.refresh(job_b)
    assert second_miss.status == "completed"
    assert job_b.status == "closed"
    assert job_b.consecutive_misses == 2

    revived = _run(db, _ok_map())
    db.refresh(job_b)
    assert revived.stats["updated"] >= 1 or job_b.status == "active"
    assert job_b.status == "active"


def test_parallel_claim_and_crash_recovery(db, clean_ingest) -> None:
    first = enqueue_run(db, trigger="test", source_slug="japan_dev")
    second = enqueue_run(db, trigger="test", source_slug="japan_dev")
    claimed = claim_next_run(db, "worker-a")
    blocked = claim_next_run(db, "worker-b")
    assert claimed.id == first.id
    assert blocked is None
    db.refresh(second)
    assert second.status == "queued"

    claimed.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db.commit()
    recovered = recover_stale_runs(db)
    assert recovered == 1
    reclaimed = claim_next_run(db, "worker-b")
    assert reclaimed is not None
    assert reclaimed.id == first.id


def test_transaction_rollback_on_extract_failure(db, clean_ingest, monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("extract failed")

    monkeypatch.setattr("app.ingest.pipeline.extract_job", boom)
    run = enqueue_run(db, trigger="test", source_slug="japan_dev", max_jobs=0)
    claimed = claim_next_run(db, "test-worker")
    with pytest.raises(RuntimeError):
        execute_run(db, claimed, client=FakeClient(_ok_map()), max_jobs=0)
    db.rollback()
    assert db.query(Job).count() == 0
    failed = db.get(IngestRun, run.id)
    assert failed.status == "failed"


def test_worker_once_processes_queued_run(db, clean_ingest, monkeypatch) -> None:
    enqueue_run(db, trigger="test", source_slug="japan_dev", max_jobs=0)
    monkeypatch.setattr("app.ingest.pipeline.PoliteClient", lambda: FakeClient(_ok_map()))
    run_id = process_once("test-worker")
    assert run_id is not None
    run = db.get(IngestRun, run_id)
    db.refresh(run)
    assert run.status == "completed"
    assert db.query(Job).count() == 2


def test_retry_after_and_classification() -> None:
    assert classify_response(429, "") == "rate_limited"
    assert classify_response(503, "upstream error") == "server_error"
    assert classify_response(403, "nope") == "blocked"
    assert classify_response(200, "Just a moment...") == "blocked"
    assert parse_retry_after("2") == 2.0


def test_polite_client_retries_429(monkeypatch) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="slow down")
        return httpx.Response(200, text="<html>ok</html>")

    monkeypatch.setattr("app.ingest.http.time.sleep", lambda *_: None)
    client = PoliteClient(transport=httpx.MockTransport(handler))
    client.delay = 0
    result = client.fetch("https://japan-dev.com/jobs/alpha/alpha-backend-engineer-a")
    client.close()
    assert result.status == 200
    assert calls["n"] == 2
