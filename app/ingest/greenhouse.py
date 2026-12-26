import json
from html import unescape
from urllib.parse import parse_qs, urlparse

from app.extract.engine import extract_from_html
from app.extract.rules import Extraction
from app.ingest.http import PoliteClient
from app.ingest.posting_html import posting_html
from app.ingest.target import is_target_vacancy

SOURCE_SLUG = "greenhouse"
DISCOVERY = "feed"
LIVE_CRAWL = True
BOARDS = (
    ("tanium", "Tanium"),
    ("point72", "Point72"),
    ("cloudflare", "Cloudflare"),
    ("paypay", "PayPay"),
)


def discover_feed(client: PoliteClient) -> dict:
    items: list[dict] = []
    published_ids: set[str] = set()
    blocked = 0
    failed = 0
    reason = None
    complete = True
    discovered = 0
    for token, company in BOARDS:
        url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
        result = client.fetch(url)
        if result.error_type == "blocked":
            blocked += 1
            complete = False
            reason = "blocked"
            break
        if result.status in {404, 410}:
            continue
        if result.error_type in {"timeout", "rate_limited", "server_error"} or result.status != 200:
            failed += 1
            complete = False
            reason = result.error_type or f"http_{result.status}"
            break
        try:
            payload = json.loads(result.text)
        except json.JSONDecodeError:
            failed += 1
            complete = False
            reason = "invalid_json"
            break
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            failed += 1
            complete = False
            reason = "invalid_json"
            break
        discovered += len(jobs)
        for job in jobs:
            if not isinstance(job, dict) or job.get("id") is None:
                continue
            external_id = f"{token}:{job['id']}"
            published_ids.add(external_id)
            parsed = _to_item(job, token, company)
            if parsed is not None:
                items.append(parsed)
    return {
        "items": items,
        "published_ids": published_ids,
        "discovered": discovered,
        "complete": complete,
        "blocked": blocked,
        "failed": failed,
        "reason": reason,
    }


def parse_job(html: str, url: str) -> Extraction | None:
    return extract_from_html(html, url, SOURCE_SLUG)


def external_id_from_url(url: str) -> str:
    parsed = urlparse(url)
    query_id = parse_qs(parsed.query).get("gh_jid", [None])[0]
    parts = [part for part in parsed.path.split("/") if part]
    token = parts[0] if parts else "board"
    job_id = query_id or (parts[-1] if parts else url)
    return f"{token}:{job_id}"


def _to_item(job: dict, token: str, company: str) -> dict | None:
    title = str(job.get("title") or "").strip()
    url = str(job.get("absolute_url") or "").strip()
    job_id = job.get("id")
    if not title or not url or job_id is None:
        return None
    location = ""
    if isinstance(job.get("location"), dict):
        location = str(job["location"].get("name") or "")
    departments = []
    for dept in job.get("departments") or []:
        if isinstance(dept, dict) and dept.get("name"):
            departments.append(str(dept["name"]))
    extra = " ".join(departments)
    if not is_target_vacancy(title, location, extra):
        return None
    content = unescape(str(job.get("content") or ""))
    html = posting_html(
        title=title,
        company=company,
        description=content,
        url=url,
        location=location or None,
        employment_type=title,
    )
    return {
        "url": url,
        "external_id": f"{token}:{job_id}",
        "html": html,
        "payload": json.dumps(job, ensure_ascii=False),
    }
