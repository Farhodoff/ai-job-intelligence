from urllib.parse import urlparse

from app.extract.engine import extract_from_html
from app.extract.rules import Extraction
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
    extraction = extract_from_html(html, url, SOURCE_SLUG)
    if extraction is None:
        return None
    if extraction.company == "Unknown":
        extraction.company = "Unknown"
    return extraction
