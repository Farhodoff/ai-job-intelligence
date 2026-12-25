from datetime import datetime, timezone

from app.db.models import Job, JobFact
from app.extract.pipeline import parse_source_job
from app.search.dedup import mark_duplicates
from app.search.embeddings import upsert_embedding
from tests.conftest import source_id


def _store_job(db, slug: str, html: str, url: str, external_id: str) -> Job:
    extraction = parse_source_job(slug, html, url)
    assert extraction is not None
    job = Job(
        source_id=source_id(db, slug),
        external_id=external_id,
        url=url,
        title=extraction.title,
        company=extraction.company,
        status="open",
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(job)
    db.flush()
    job.title = extraction.title
    job.company = extraction.company
    job.location = extraction.location
    job.salary_min = extraction.salary_min
    job.salary_max = extraction.salary_max
    job.salary_currency = extraction.salary_currency
    job.remote_level = extraction.remote_level
    job.overseas_ok = extraction.overseas_ok
    job.overseas_conflict = extraction.overseas_conflict
    job.japanese_level = extraction.japanese_level
    job.graduate_year = extraction.graduate_year
    job.is_new_grad = extraction.is_new_grad
    job.stack = extraction.stack
    job.description_text = extraction.description_text
    job.labels = extraction.labels
    for fact in extraction.facts:
        db.add(
            JobFact(
                job_id=job.id,
                field=fact.field,
                value=fact.value,
                confidence=fact.confidence,
                quote=fact.quote,
                source_url=url,
            )
        )
    db.flush()
    upsert_embedding(db, job)
    db.commit()
    db.refresh(job)
    return job


def test_health(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ui_homepage(client) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "AI Job Intelligence" in response.text
    assert "/static/app.js" in response.text
    assert "/static/safe_dom.js" in response.text
    assert "adminToken" in response.text


def test_jobs_filters_detail_search_and_demo(
    client, db, clean_jobs, japan_dev_html, japan_dev_full_remote_html, tokyo_dev_html
) -> None:
    conflict_job = _store_job(
        db,
        "japan_dev",
        japan_dev_html,
        "https://japan-dev.com/jobs/90ds/90ds-ai-engineer-voice-2jzeb6",
        "90ds-ai-engineer-voice-2jzeb6",
    )
    remote_job = _store_job(
        db,
        "japan_dev",
        japan_dev_full_remote_html,
        "https://japan-dev.com/jobs/abbeal/abbeal-founding-senior-firmware-engineer-cc-motor-control-iot-fully-remote-lo1e7j",
        "abbeal-founding-senior-firmware-engineer-cc-motor-control-iot-fully-remote-lo1e7j",
    )
    _store_job(
        db,
        "tokyo_dev",
        tokyo_dev_html,
        "https://www.tokyodev.com/companies/paypay-securities/jobs/backend-engineer",
        "companies/paypay-securities/jobs/backend-engineer",
    )

    listed = client.get("/jobs", params={"source": "japan_dev", "remote": "partial"})
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["total"] >= 1
    assert any(item["id"] == conflict_job.id for item in payload["items"])

    detail = client.get(f"/jobs/{conflict_job.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["facts"]
    assert body["overseas_conflict"] is True

    search = client.get("/jobs/search", params={"q": "voice LLM engineer"})
    assert search.status_code == 200
    assert search.json()["items"]

    demo = client.get("/demo/remote-vs-overseas")
    assert demo.status_code == 200
    demo_ids = {item["job"]["id"] for item in demo.json()["items"]}
    assert conflict_job.id in demo_ids
    assert remote_job.id in demo_ids


def test_duplicates_are_hidden_from_default_list(client, db, clean_jobs, tokyo_dev_html) -> None:
    first = _store_job(
        db,
        "tokyo_dev",
        tokyo_dev_html,
        "https://www.tokyodev.com/companies/paypay-securities/jobs/backend-engineer",
        "backend-1",
    )
    second = _store_job(
        db,
        "japan_dev",
        tokyo_dev_html,
        "https://japan-dev.com/jobs/paypay/backend-engineer-copy",
        "backend-2",
    )
    marked = mark_duplicates(db)
    db.commit()
    assert marked >= 1
    listed = client.get("/jobs")
    ids = {item["id"] for item in listed.json()["items"]}
    assert first.id in ids
    assert second.id not in ids


def test_closed_jobs_filter(client, db, clean_jobs, tokyo_dev_html) -> None:
    job = _store_job(
        db,
        "tokyo_dev",
        tokyo_dev_html,
        "https://www.tokyodev.com/companies/paypay-securities/jobs/backend-engineer",
        "backend-closed",
    )
    job.status = "closed"
    job.closed_at = datetime.now(timezone.utc)
    db.commit()

    open_list = client.get("/jobs", params={"status": "open"})
    closed_list = client.get("/jobs", params={"status": "closed"})
    assert job.id not in {item["id"] for item in open_list.json()["items"]}
    assert job.id in {item["id"] for item in closed_list.json()["items"]}
