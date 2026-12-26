import json
from urllib.parse import urlparse

from app.extract.engine import extract_from_html
from app.extract.rules import Extraction
from app.ingest.http import PoliteClient
from app.ingest.posting_html import html_fragment_to_text, posting_html
from app.ingest.target import is_target_vacancy

SOURCE_SLUG = "lever"
DISCOVERY = "feed"
LIVE_CRAWL = True
PAGE_SIZE = 100
BOARDS = (
    ("woven-by-toyota", "Woven by Toyota"),
    ("mujininc", "Mujin"),
    ("ion", "Ion"),
)


def discover_feed(client: PoliteClient) -> dict:
    items: list[dict] = []
    published_ids: set[str] = set()
    blocked = 0
    failed = 0
    reason = None
    complete = True
    discovered = 0
    for site, company in BOARDS:
        board = _fetch_board(client, site)
        discovered += len(board["jobs"])
        for job in board["jobs"]:
            external_id = f"{site}:{job['id']}"
            published_ids.add(external_id)
            parsed = _to_item(job, site, company)
            if parsed is None:
                continue
            items.append(parsed)
        if board["blocked"]:
            blocked += 1
            complete = False
            reason = "blocked"
            break
        if not board["complete"]:
            failed += board["failed"] or 1
            complete = False
            reason = board["reason"]
            break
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
    path = urlparse(url).path.rstrip("/")
    parts = [part for part in path.split("/") if part]
    if len(parts) >= 2:
        return f"{parts[0]}:{parts[1]}"
    return parts[-1] if parts else url


def _fetch_board(client: PoliteClient, site: str) -> dict:
    jobs: list[dict] = []
    skip = 0
    while True:
        url = f"https://api.lever.co/v0/postings/{site}?mode=json&skip={skip}&limit={PAGE_SIZE}"
        result = client.fetch(url)
        if result.error_type == "blocked":
            return {"jobs": [], "complete": False, "blocked": 1, "failed": 0, "reason": "blocked"}
        if result.error_type in {"timeout", "rate_limited", "server_error"}:
            return {"jobs": jobs, "complete": False, "blocked": 0, "failed": 1, "reason": result.error_type}
        if result.status in {404, 410} and skip == 0:
            return {"jobs": [], "complete": True, "blocked": 0, "failed": 0, "reason": None}
        if result.status != 200:
            return {"jobs": jobs, "complete": False, "blocked": 0, "failed": 1, "reason": f"http_{result.status}"}
        try:
            page = json.loads(result.text)
        except json.JSONDecodeError:
            return {"jobs": jobs, "complete": False, "blocked": 0, "failed": 1, "reason": "invalid_json"}
        if not isinstance(page, list):
            return {"jobs": jobs, "complete": False, "blocked": 0, "failed": 1, "reason": "invalid_json"}
        jobs.extend(item for item in page if isinstance(item, dict) and item.get("id"))
        if len(page) < PAGE_SIZE:
            return {"jobs": jobs, "complete": True, "blocked": 0, "failed": 0, "reason": None}
        skip += PAGE_SIZE


def _to_item(job: dict, site: str, company: str) -> dict | None:
    title = str(job.get("text") or "").strip()
    hosted = str(job.get("hostedUrl") or "").strip()
    posting_id = str(job.get("id") or "").strip()
    if not title or not hosted or not posting_id:
        return None
    categories = job.get("categories") if isinstance(job.get("categories"), dict) else {}
    location = str(categories.get("location") or job.get("country") or "")
    commitment = str(categories.get("commitment") or "")
    department = str(categories.get("department") or categories.get("team") or "")
    extra = f"{commitment} {job.get('workplaceType') or ''}"
    if not is_target_vacancy(title, location, extra, str(job.get("country") or "")):
        return None
    description = _description(job)
    html = posting_html(
        title=title,
        company=company,
        description=description,
        url=hosted,
        location=location or None,
        employment_type=commitment or None,
    )
    return {
        "url": hosted,
        "external_id": f"{site}:{posting_id}",
        "html": html,
        "payload": json.dumps(job, ensure_ascii=False),
    }


def _description(job: dict) -> str:
    parts: list[str] = []
    for key in ("description", "descriptionPlain", "additional", "additionalPlain"):
        value = job.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value)
    lists = job.get("lists")
    if isinstance(lists, list):
        for block in lists:
            if not isinstance(block, dict):
                continue
            heading = block.get("text")
            content = block.get("content")
            if heading:
                parts.append(str(heading))
            if isinstance(content, str):
                parts.append(content)
    salary = job.get("salaryRange")
    if isinstance(salary, dict):
        parts.append(json.dumps(salary, ensure_ascii=False))
    text = "\n".join(parts)
    if "<" in text:
        plain = html_fragment_to_text(text)
        return text + "\n" + plain
    return text
