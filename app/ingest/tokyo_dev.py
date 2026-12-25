from urllib.parse import urlparse

from app.extract.htmlutil import find_job_posting, html_to_text
from app.extract.rules import (
    Extraction,
    add_fact,
    apply_conflict_rules,
    detect_graduate,
    detect_japanese_level,
    detect_remote,
    detect_stack,
    parse_salary_from_text,
)
from app.ingest.sitemap import parse_sitemap_locs, tokyo_dev_job_urls

SITEMAP_URL = "https://www.tokyodev.com/sitemap.xml"
SOURCE_SLUG = "tokyo_dev"


def discover_urls(sitemap_xml: str) -> list[str]:
    return tokyo_dev_job_urls(parse_sitemap_locs(sitemap_xml))


def external_id_from_url(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    parts = path.split("/")
    if "jobs" in parts:
        return "/".join(parts[parts.index("companies") :]) if "companies" in parts else parts[-1]
    return parts[-1]


def parse_job(html: str, url: str) -> Extraction | None:
    posting = find_job_posting(html) or {}
    text = html_to_text(html)
    title = posting.get("title")
    company = None
    if isinstance(posting.get("hiringOrganization"), dict):
        company = posting["hiringOrganization"].get("name")
    if not title:
        for line in text.splitlines():
            if line.strip():
                title = line.strip()
                break
    if not company:
        company = "Unknown"
    if not title:
        return None

    description_html = posting.get("description") or ""
    description_text = html_to_text(description_html) if description_html else text
    extraction = Extraction(
        title=str(title),
        company=str(company),
        location=_location_from_posting(posting),
        description_text=description_text,
        labels={},
    )

    salary_min, salary_max, quote = parse_salary_from_text(text)
    extraction.salary_min = salary_min
    extraction.salary_max = salary_max
    extraction.salary_currency = "JPY" if salary_min else None
    if quote:
        add_fact(extraction, "salary", f"{salary_min}-{salary_max}", quote, 0.8)

    remote, remote_quote = detect_remote(text)
    extraction.remote_level = remote
    if remote and remote_quote:
        add_fact(extraction, "remote_level", remote, remote_quote, 0.85)
        extraction.labels["remote_label"] = remote_quote

    level, jp_quote = detect_japanese_level(text)
    extraction.japanese_level = level
    if level and jp_quote:
        add_fact(extraction, "japanese_level", level, jp_quote, 0.85)

    year, is_new_grad, grad_quote = detect_graduate(text)
    extraction.graduate_year = year
    extraction.is_new_grad = is_new_grad
    if grad_quote:
        add_fact(extraction, "graduate", year or "new_grad", grad_quote, 0.8)

    extraction.stack = detect_stack(f"{title}\n{description_text}\n{text}")
    if extraction.stack:
        add_fact(extraction, "stack", ", ".join(extraction.stack), ", ".join(extraction.stack[:8]), 0.75)

    if "Apply from abroad" in text:
        extraction.labels["overseas_label"] = "Apply from abroad"
        extraction.overseas_ok = "yes"
        add_fact(extraction, "overseas_ok", "yes", "Apply from abroad", 0.8)
    if "Residents only" in text:
        extraction.labels["overseas_label"] = "Residents only"
        extraction.overseas_ok = "no"
        add_fact(extraction, "overseas_ok", "no", "Residents only", 0.9)

    apply_conflict_rules(extraction, text)
    return extraction


def _location_from_posting(posting: dict) -> str | None:
    location = posting.get("jobLocation")
    if isinstance(location, dict):
        address = location.get("address") or {}
        if isinstance(address, dict):
            return address.get("addressLocality")
    return None
