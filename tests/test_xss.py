from datetime import datetime, timezone
from pathlib import Path

from app.db.models import Job, JobFact
from app.security.urls import is_safe_http_url, public_http_url
from tests.conftest import source_id

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
MALICIOUS_TITLE = '<img src=x onerror=alert(1)>'
MALICIOUS_QUOTE = '<script>alert("xss")</script>'
MALICIOUS_LINK = "javascript:alert(1)"


def test_url_validator_blocks_unsafe_protocols() -> None:
    assert is_safe_http_url("https://japan-dev.com/jobs/example")
    assert is_safe_http_url("http://example.com/jobs/1")
    assert public_http_url(MALICIOUS_LINK) == ""
    assert public_http_url("data:text/html,<script>alert(1)</script>") == ""
    assert public_http_url("vbscript:msgbox(1)") == ""
    assert public_http_url("https://user:pass@evil.example/jobs") == ""


def test_api_strips_unsafe_job_and_fact_urls(client, db, clean_jobs) -> None:
    job = Job(
        source_id=source_id(db, "japan_dev"),
        external_id="xss-job",
        url=MALICIOUS_LINK,
        title=MALICIOUS_TITLE,
        company='<svg onload=alert(1)>',
        status="active",
        last_seen_at=datetime.now(timezone.utc),
        description_text=MALICIOUS_QUOTE,
        stack=["<img src=x onerror=alert(1)>"],
    )
    db.add(job)
    db.flush()
    db.add(
        JobFact(
            job_id=job.id,
            field="overseas_ok",
            value="no",
            confidence=0.9,
            quote=MALICIOUS_QUOTE,
            source_url=MALICIOUS_LINK,
        )
    )
    db.commit()

    detail = client.get(f"/jobs/{job.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["title"] == MALICIOUS_TITLE
    assert body["url"] == ""
    assert body["facts"][0]["quote"] == MALICIOUS_QUOTE
    assert body["facts"][0]["source_url"] == ""


def test_frontend_uses_safe_dom_apis_for_external_data() -> None:
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    safe_js = (STATIC / "safe_dom.js").read_text(encoding="utf-8")
    index_html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in app_js
    assert "textContent" in app_js
    assert "SafeDom.safeHttpUrl" in app_js
    assert "javascript:" not in app_js
    assert "safeHttpUrl" in safe_js
    assert "/static/safe_dom.js" in index_html
    assert "adminToken" in index_html
    assert "ADMIN_API_TOKEN" not in index_html
    assert "ADMIN_API_TOKEN" not in app_js
