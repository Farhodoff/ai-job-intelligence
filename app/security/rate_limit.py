from collections import defaultdict
from threading import Lock
from time import monotonic

_lock = Lock()
_attempts: dict[str, list[float]] = defaultdict(list)


def reset_rate_limits() -> None:
    with _lock:
        _attempts.clear()


def too_many_attempts(key: str, limit: int, window_seconds: int) -> bool:
    now = monotonic()
    with _lock:
        stamps = [stamp for stamp in _attempts[key] if now - stamp < window_seconds]
        _attempts[key] = stamps
        return len(stamps) >= limit


def record_failed_attempt(key: str) -> None:
    with _lock:
        _attempts[key].append(monotonic())
