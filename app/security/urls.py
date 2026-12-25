from urllib.parse import urlparse


def is_safe_http_url(value: str | None) -> bool:
    if not value or not isinstance(value, str):
        return False
    candidate = value.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return False
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        return False
    if not parsed.netloc or parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").strip().lower()
    return bool(host)


def public_http_url(value: str | None) -> str:
    if is_safe_http_url(value):
        return value.strip()
    return ""
