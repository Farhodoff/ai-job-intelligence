from html import escape
from html.parser import HTMLParser


EMPLOYMENT_JSONLD = {
    "intern": "INTERN",
    "internship": "INTERN",
    "インターン": "INTERN",
    "part_time": "PART_TIME",
    "part-time": "PART_TIME",
    "アルバイト": "PART_TIME",
    "contract": "CONTRACTOR",
    "contractor": "CONTRACTOR",
    "業務委託": "CONTRACTOR",
    "full_time": "FULL_TIME",
    "full-time": "FULL_TIME",
    "employee": "FULL_TIME",
    "正社員": "FULL_TIME",
}


def posting_html(
    *,
    title: str,
    company: str,
    description: str,
    url: str,
    location: str | None = None,
    employment_type: str | None = None,
) -> str:
    json_employment = _jsonld_employment(employment_type)
    location_block = ""
    if location:
        location_block = (
            ',"jobLocation":{"@type":"Place","address":{"@type":"PostalAddress","addressLocality":'
            + _json_str(location)
            + "}}"
        )
    employment_block = f',"employmentType":"{json_employment}"' if json_employment else ""
    payload = (
        '{"@type":"JobPosting","title":'
        + _json_str(title)
        + ',"hiringOrganization":{"@type":"Organization","name":'
        + _json_str(company)
        + '},"description":'
        + _json_str(description)
        + ',"url":'
        + _json_str(url)
        + employment_block
        + location_block
        + "}"
    )
    return (
        "<html><head><script type=\"application/ld+json\">"
        + payload
        + "</script></head><body>"
        + f"<h1>{escape(title)}</h1>"
        + f"<p>{escape(company)}</p>"
        + (f"<p>{escape(location)}</p>" if location else "")
        + f"<div class=\"description\">{description}</div>"
        + "</body></html>"
    )


def html_fragment_to_text(value: str) -> str:
    parser = _TextExtractor()
    parser.feed(value or "")
    return parser.text()


def _jsonld_employment(value: str | None) -> str | None:
    if not value:
        return None
    lowered = value.strip().lower()
    for key, mapped in EMPLOYMENT_JSONLD.items():
        if key in lowered:
            return mapped
    return None


def _json_str(value: str) -> str:
    escaped = (
        (value or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("<", "\\u003c")
    )
    return f'"{escaped}"'


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self._parts.append(data.strip())

    def text(self) -> str:
        return "\n".join(self._parts)
