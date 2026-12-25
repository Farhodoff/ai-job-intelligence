from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

SAFE_DB_NAME = re.compile(r"^[A-Za-z0-9_]+$")
BLOCKED_TEST_DB_NAMES = {"", "postgres", "template0", "template1", "aijob"}


class DatabaseSafetyError(RuntimeError):
    """Raised when a database URL is missing or unsafe for the requested use."""


def _parse_url(url: str):
    normalized = url.replace("postgresql+psycopg://", "postgresql://", 1)
    return urlparse(normalized)


def database_name(url: str) -> str:
    parsed = _parse_url(url)
    name = unquote((parsed.path or "").lstrip("/").split("/")[0])
    return name


def database_identity(url: str) -> str:
    parsed = _parse_url(url)
    host = (parsed.hostname or "").lower()
    port = parsed.port or 5432
    return f"{host}:{port}/{database_name(url)}"


def require_database_url(url: str | None, *, label: str = "DATABASE_URL") -> str:
    if url is None or not str(url).strip():
        raise DatabaseSafetyError(f"{label} is required")
    name = database_name(url)
    if not name or not SAFE_DB_NAME.fullmatch(name):
        raise DatabaseSafetyError(f"{label} must include a simple database name")
    return url.strip()


def require_isolated_test_database(test_url: str | None, app_url: str | None) -> str:
    test_url = require_database_url(test_url, label="TEST_DATABASE_URL")
    app_url = require_database_url(app_url, label="DATABASE_URL")
    test_name = database_name(test_url)
    if database_identity(test_url) == database_identity(app_url):
        raise DatabaseSafetyError("TEST_DATABASE_URL must not point at the application database")
    if test_name == database_name(app_url):
        raise DatabaseSafetyError("TEST_DATABASE_URL must not use the application database name")
    if test_name in BLOCKED_TEST_DB_NAMES:
        raise DatabaseSafetyError("TEST_DATABASE_URL must use a dedicated disposable database")
    if "test" not in test_name.lower():
        raise DatabaseSafetyError("TEST_DATABASE_URL database name must include 'test'")
    return test_url


def maintenance_database_url(url: str) -> str:
    parsed = _parse_url(require_database_url(url))
    user = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432
    auth = user
    if password:
        auth = f"{user}:{password}"
    if auth:
        return f"postgresql://{auth}@{host}:{port}/postgres"
    return f"postgresql://{host}:{port}/postgres"
