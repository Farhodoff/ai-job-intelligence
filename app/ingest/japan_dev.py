from urllib.parse import urlparse

from app.extract.htmlutil import find_job_posting, find_nuxt_job, html_to_text
from app.extract.rules import (
    JAPANESE_MAP,
    REMOTE_MAP,
    Extraction,
    add_fact,
    apply_conflict_rules,
    detect_graduate,
    detect_japanese_level,
    detect_stack,
    parse_salary_from_text,
)
from app.ingest.sitemap import japan_dev_job_urls, parse_sitemap_locs

SITEMAP_URL = "https://japan-dev.com/cdn/sitemaps/sitemap.xml"
SOURCE_SLUG = "japan_dev"


def discover_urls(sitemap_xml: str) -> list[str]:
    return japan_dev_job_urls(parse_sitemap_locs(sitemap_xml))


def external_id_from_url(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    return path.split("/")[-1]


def parse_job(html: str, url: str) -> Extraction | None:
    posting = find_job_posting(html) or {}
    nuxt = find_nuxt_job(html) or {}
    text = html_to_text(html)
    title = nuxt.get("title") or posting.get("title")
    company = None
    if isinstance(nuxt.get("company"), dict):
        company = nuxt["company"].get("name")
    if not company and isinstance(posting.get("hiringOrganization"), dict):
        company = posting["hiringOrganization"].get("name")
    if not title or not company:
        return None

    description_html = nuxt.get("raw_content") or posting.get("description") or ""
    description_text = html_to_text(description_html) if description_html else text
    extraction = Extraction(
        title=str(title),
        company=str(company),
        location=nuxt.get("location") or _location_from_posting(posting),
        description_text=description_text,
        labels={
            "remote_level": nuxt.get("remote_level"),
            "candidate_location": nuxt.get("candidate_location"),
            "sponsors_visas": nuxt.get("sponsors_visas"),
            "japanese_level_enum": nuxt.get("japanese_level_enum"),
        },
    )

    salary_min = nuxt.get("salary_min")
    salary_max = nuxt.get("salary_max")
    if salary_min is None and isinstance(posting.get("baseSalary"), dict):
        value = posting["baseSalary"].get("value") or {}
        salary_min = value.get("minValue")
        salary_max = value.get("maxValue")
        extraction.salary_currency = posting["baseSalary"].get("currency") or "JPY"
    salary_quote = None
    if salary_min is None:
        parsed_min, parsed_max, salary_quote = parse_salary_from_text(text)
        salary_min, salary_max = parsed_min, parsed_max
    extraction.salary_min = int(salary_min) if salary_min else None
    extraction.salary_max = int(salary_max) if salary_max else None
    extraction.salary_currency = extraction.salary_currency or ("JPY" if extraction.salary_min else None)
    if extraction.salary_min:
        if not salary_quote:
            salary_quote = parse_salary_from_text(text)[2]
        add_fact(
            extraction,
            "salary",
            f"{extraction.salary_min}-{extraction.salary_max}",
            salary_quote or f"{extraction.salary_min}-{extraction.salary_max} JPY",
            0.95,
        )

    remote_enum = nuxt.get("remote_level")
    if remote_enum in REMOTE_MAP:
        extraction.remote_level = REMOTE_MAP[remote_enum]
        remote_quote = {
            "full": "Full Remote" if "Full Remote" in text or "Fully Remote" in text else str(remote_enum),
            "partial": "Partial Remote" if "Partial Remote" in text else str(remote_enum),
            "none": str(remote_enum),
        }[extraction.remote_level]
        add_fact(extraction, "remote_level", extraction.remote_level, remote_quote, 0.95)
    elif "Full Remote" in text:
        extraction.remote_level = "full"
        add_fact(extraction, "remote_level", "full", "Full Remote", 0.85)
    elif "Partial Remote" in text:
        extraction.remote_level = "partial"
        add_fact(extraction, "remote_level", "partial", "Partial Remote", 0.85)

    jp_enum = nuxt.get("japanese_level_enum")
    if jp_enum in JAPANESE_MAP:
        extraction.japanese_level = JAPANESE_MAP[jp_enum]
        add_fact(extraction, "japanese_level", extraction.japanese_level, str(jp_enum), 0.9)
    else:
        level, quote = detect_japanese_level(f"{text}\n{description_text}")
        extraction.japanese_level = level
        if level and quote:
            add_fact(extraction, "japanese_level", level, quote, 0.8)

    year, is_new_grad, quote = detect_graduate(f"{text}\n{description_text}")
    extraction.graduate_year = year
    extraction.is_new_grad = is_new_grad
    if quote:
        add_fact(extraction, "graduate", year or "new_grad", quote, 0.8)

    skills = []
    for skill in nuxt.get("skills") or []:
        if isinstance(skill, dict) and skill.get("name"):
            skills.append(skill["name"])
    extraction.stack = detect_stack(f"{title}\n{description_text}", skills)
    if extraction.stack:
        add_fact(extraction, "stack", ", ".join(extraction.stack), ", ".join(extraction.stack[:8]), 0.8)

    candidate_location = nuxt.get("candidate_location")
    if candidate_location == "candidate_location_anywhere":
        extraction.overseas_ok = "yes"
        add_fact(
            extraction,
            "overseas_ok",
            "yes",
            "Apply from Anywhere" if "Apply from" in text else "candidate_location_anywhere",
            0.7,
        )
    elif candidate_location == "candidate_location_japan_only":
        extraction.overseas_ok = "no"
        add_fact(
            extraction,
            "overseas_ok",
            "no",
            "Residents Only" if "Residents Only" in text else "candidate_location_japan_only",
            0.9,
        )

    apply_conflict_rules(extraction, description_text)
    return extraction


def _location_from_posting(posting: dict) -> str | None:
    location = posting.get("jobLocation")
    if isinstance(location, dict):
        address = location.get("address") or {}
        if isinstance(address, dict):
            return address.get("addressLocality") or address.get("addressRegion")
    return None
