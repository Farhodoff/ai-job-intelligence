import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.config import get_settings
from app.observability import log_event

CAPTCHA_MARKERS = (
    "Just a moment...",
    "challenges.cloudflare.com",
    "cf-challenge",
    "Enable JavaScript and cookies",
)


@dataclass
class FetchResult:
    url: str
    status: int
    text: str
    blocked: bool = False
    skipped_reason: str | None = None
    error_type: str | None = None
    retry_after: float | None = None
    attempts: int = 1


class PoliteClient:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        settings = get_settings()
        self.delay = settings.ingest_delay_seconds
        self.max_retries = settings.ingest_max_retries
        self.client = httpx.Client(
            timeout=settings.http_timeout_seconds,
            headers={"User-Agent": settings.user_agent, "Accept": "text/html,application/xml,application/json"},
            follow_redirects=True,
            transport=transport,
        )
        self._robots: dict[str, RobotFileParser] = {}
        self._last_request = 0.0

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        parser = self._robots.get(base)
        if parser is None:
            parser = RobotFileParser()
            robots_url = f"{base}/robots.txt"
            try:
                self._sleep()
                response = self.client.get(robots_url)
                parser.parse(response.text.splitlines() if response.status_code == 200 else [])
            except httpx.HTTPError:
                parser.parse([])
            self._robots[base] = parser
        return parser.can_fetch(get_settings().user_agent, url)

    def fetch(self, url: str) -> FetchResult:
        if not self.allowed(url):
            return FetchResult(
                url=url,
                status=0,
                text="",
                blocked=True,
                skipped_reason="robots_disallow",
                error_type="blocked",
            )
        last_result: FetchResult | None = None
        for attempt in range(1, self.max_retries + 1):
            last_result = self._fetch_once(url, attempt)
            if last_result.error_type not in {"timeout", "rate_limited", "server_error"}:
                return last_result
            if attempt >= self.max_retries:
                return last_result
            delay = last_result.retry_after if last_result.retry_after is not None else _backoff(attempt)
            log_event("fetch_retry", url=url, error_type=last_result.error_type, attempt=attempt, delay=delay)
            time.sleep(delay)
        return last_result or FetchResult(url=url, status=0, text="", error_type="timeout", skipped_reason="timeout")

    def _fetch_once(self, url: str, attempt: int) -> FetchResult:
        self._sleep()
        try:
            response = self.client.get(url)
        except httpx.TimeoutException:
            return FetchResult(
                url=url,
                status=0,
                text="",
                skipped_reason="timeout",
                error_type="timeout",
                attempts=attempt,
            )
        except httpx.HTTPError as exc:
            return FetchResult(
                url=url,
                status=0,
                text="",
                skipped_reason=type(exc).__name__,
                error_type="timeout",
                attempts=attempt,
            )
        text = response.text or ""
        retry_after = parse_retry_after(response.headers.get("Retry-After"))
        error_type = classify_response(response.status_code, text)
        blocked = error_type == "blocked"
        return FetchResult(
            url=str(response.url),
            status=response.status_code,
            text=text,
            blocked=blocked,
            skipped_reason=error_type,
            error_type=error_type,
            retry_after=retry_after,
            attempts=attempt,
        )

    def _sleep(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last_request = time.monotonic()


def classify_response(status: int, html: str) -> str | None:
    if is_bot_challenge(status, html):
        return "blocked"
    if status == 429:
        return "rate_limited"
    if status in {404, 410}:
        return "not_found"
    if status >= 500:
        return "server_error"
    if status >= 400:
        return "http_error"
    return None


def is_bot_challenge(status: int, html: str) -> bool:
    if status in {401, 403}:
        return True
    if status == 503 and any(marker in html for marker in CAPTCHA_MARKERS):
        return True
    return any(marker in html for marker in CAPTCHA_MARKERS)


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _backoff(attempt: int) -> float:
    return min(8.0, (2 ** (attempt - 1)) * 0.2) + random.uniform(0, 0.1)
