from bs4 import BeautifulSoup

from app.extract.htmlutil import html_to_text

NOISE_SELECTORS = [
    "nav",
    "footer",
    "header",
    ".main-nav",
    ".main-footer-v2",
    ".skill-links",
    "[class*='related']",
    "[class*='suggest']",
    "[class*='recommend']",
    "[class*='featured-jobs']",
    "[class*='footer']",
    "[id*='related']",
    ".job-card",
    ".related-job-item",
    ".related-job-list",
    ".technology-list",
    ".subscribe-callout-v2",
    ".company-policy-list",
    ".company-eng-value-group-list",
]


def vacancy_description(html: str, posting: dict, nuxt: dict) -> str:
    description_html = ""
    if isinstance(nuxt.get("raw_content"), str) and nuxt.get("raw_content").strip():
        description_html = nuxt["raw_content"]
    elif isinstance(posting.get("description"), str) and posting.get("description").strip():
        description_html = posting["description"]
    if description_html:
        return html_to_text(description_html) if "<" in description_html else description_html.strip()
    return scoped_visible_text(html)


def scoped_visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    for selector in NOISE_SELECTORS:
        for node in soup.select(selector):
            node.decompose()
    text = soup.get_text("\n", strip=True)
    cut_markers = (
        "Search all jobs",
        "Related jobs",
        "Similar jobs",
        "Get Job Alerts",
        "Jobs you may like",
        "Latest Tech Jobs",
        "Suggested:",
        "All rights reserved",
        "Python Jobs",
    )
    lowered = text.lower()
    cut_at = len(text)
    for marker in cut_markers:
        idx = lowered.find(marker.lower())
        if idx >= 0:
            cut_at = min(cut_at, idx)
    return text[:cut_at].strip()


def visible_quote(source: str, needle: str | None) -> str | None:
    if not needle:
        return None
    if needle in source:
        return needle
    lowered = source.lower()
    idx = lowered.find(needle.lower())
    if idx >= 0:
        return source[idx : idx + len(needle)]
    return None
