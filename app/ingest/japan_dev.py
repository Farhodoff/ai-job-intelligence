from urllib.parse import urlparse

from app.extract.engine import extract_from_html
from app.extract.rules import Extraction
from app.ingest.sitemap import japan_dev_job_urls, parse_sitemap_locs

SITEMAP_URL = "https://japan-dev.com/cdn/sitemaps/sitemap.xml"
SOURCE_SLUG = "japan_dev"


def discover_urls(sitemap_xml: str) -> list[str]:
    return japan_dev_job_urls(parse_sitemap_locs(sitemap_xml))


def external_id_from_url(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    return path.split("/")[-1]


def parse_job(html: str, url: str) -> Extraction | None:
    return extract_from_html(html, url, SOURCE_SLUG)
