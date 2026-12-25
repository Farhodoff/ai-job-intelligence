import hashlib
import json
import re
from html import unescape

from bs4 import BeautifulSoup


def content_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    return unescape(re.sub(r"\n{2,}", "\n", text))


def extract_json_ld(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    blocks: list[dict] = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = tag.string or tag.get_text() or ""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            blocks.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            blocks.append(data)
    return blocks


def find_job_posting(html: str) -> dict | None:
    for block in extract_json_ld(html):
        types = block.get("@type")
        if types == "JobPosting" or (isinstance(types, list) and "JobPosting" in types):
            return block
    return None


def decode_nuxt_data(html: str) -> object | None:
    soup = BeautifulSoup(html, "lxml")
    tag = soup.find("script", attrs={"id": "__NUXT_DATA__"})
    if tag is None:
        return None
    raw = tag.string or tag.get_text() or ""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, list):
        return payload
    return _resolve_nuxt(payload, 0, set(), 0)


def _resolve_nuxt(payload: list, idx: object, seen: set[int], depth: int) -> object:
    if not isinstance(idx, int):
        return idx
    if idx in seen or depth > 40 or idx < 0 or idx >= len(payload):
        return None
    seen = seen | {idx}
    val = payload[idx]
    if isinstance(val, list):
        if val and isinstance(val[0], str) and val[0] in {
            "ShallowReactive",
            "Reactive",
            "ShallowRef",
            "Ref",
        }:
            return _resolve_nuxt(payload, val[1], seen, depth + 1)
        return [_resolve_nuxt(payload, item, seen, depth + 1) for item in val]
    if isinstance(val, dict):
        return {key: _resolve_nuxt(payload, item, seen, depth + 1) for key, item in val.items()}
    return val


def find_nuxt_job(html: str) -> dict | None:
    root = decode_nuxt_data(html)
    found: dict | None = None

    def walk(node: object) -> None:
        nonlocal found
        if found is not None:
            return
        if isinstance(node, dict) and "remote_level" in node and "title" in node:
            found = node
            return
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(root)
    return found


def first_quote(text: str, patterns: list[str]) -> str | None:
    lowered = text.lower()
    for pattern in patterns:
        idx = lowered.find(pattern.lower())
        if idx >= 0:
            start = max(0, idx - 40)
            end = min(len(text), idx + len(pattern) + 80)
            return text[start:end].strip()
    return None
