import time
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.config import get_settings


@dataclass
class FetchResult:
    url: str
    status: int
    text: str
    blocked: bool = False
    skipped_reason: str | None = None


class PoliteClient:
    def __init__(self) -> None:
        settings = get_settings()
        self.delay = settings.ingest_delay_seconds
        self.client = httpx.Client(
            timeout=settings.http_timeout_seconds,
            headers={"User-Agent": settings.user_agent, "Accept": "text/html,application/xml,application/json"},
            follow_redirects=True,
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
            return FetchResult(url=url, status=0, text="", blocked=True, skipped_reason="robots_disallow")
        self._sleep()
        try:
            response = self.client.get(url)
        except httpx.HTTPError as exc:
            return FetchResult(url=url, status=0, text="", skipped_reason=str(exc))
        text = response.text or ""
        blocked = is_bot_challenge(response.status_code, text)
        return FetchResult(
            url=str(response.url),
            status=response.status_code,
            text=text,
            blocked=blocked,
            skipped_reason="bot_challenge" if blocked else None,
        )

    def _sleep(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last_request = time.monotonic()


def is_bot_challenge(status: int, html: str) -> bool:
    if status in {401, 403, 429, 503}:
        return True
    markers = ("Just a moment...", "challenges.cloudflare.com", "cf-challenge", "Enable JavaScript and cookies")
    return any(marker in html for marker in markers)
