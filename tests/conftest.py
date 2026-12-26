from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from dotenv import dotenv_values, load_dotenv
from fastapi.testclient import TestClient

from app.db_safety import (
    DatabaseSafetyError,
    database_name,
    maintenance_database_url,
    require_isolated_test_database,
)

FILE_ENV = {}
if os.environ.get("AI_JOB_LOAD_DOTENV", "1") != "0":
    load_dotenv()
    FILE_ENV = dotenv_values(".env")

# Application DB is identified from .env / APP_DATABASE_URL, never from a
# process DATABASE_URL that tests may later overwrite.
APP_DATABASE_URL = (
    os.environ.get("APP_DATABASE_URL")
    or FILE_ENV.get("DATABASE_URL")
    or os.environ.get("DATABASE_URL", "")
)
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or FILE_ENV.get("TEST_DATABASE_URL") or ""

try:
    ISOLATED_TEST_DATABASE_URL = require_isolated_test_database(TEST_DATABASE_URL, APP_DATABASE_URL)
except DatabaseSafetyError as exc:
    raise pytest.UsageError(str(exc)) from exc

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = ISOLATED_TEST_DATABASE_URL
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["ADMIN_API_TOKEN"] = "test-admin-token-not-for-production"

from app.config import get_settings
from app.db.models import (
    AuthSession,
    Job,
    JobEmbedding,
    JobFact,
    JobSemanticEmbedding,
    MatchSnapshot,
    Notification,
    NotificationOutbox,
    RawSnapshot,
    Source,
    User,
    UserApplication,
    UserProfile,
)
from app.security.rate_limit import reset_rate_limits
from app.db.session import SessionLocal, init_db
from app.main import app

get_settings.cache_clear()

FIXTURES = Path(__file__).parent / "fixtures"
TEST_ADMIN_TOKEN = os.environ["ADMIN_API_TOKEN"]


def ensure_test_database(test_url: str) -> None:
    name = database_name(test_url)
    admin_url = maintenance_database_url(test_url)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{name}"')


@pytest.fixture(scope="session", autouse=True)
def prepare_database() -> None:
    current = get_settings().database_url
    require_isolated_test_database(current, APP_DATABASE_URL)
    if database_name(current) == database_name(APP_DATABASE_URL):
        raise pytest.UsageError("Refusing to run tests against the application database")
    ensure_test_database(current)
    init_db()


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"}


def _purge_jobs(db) -> None:
    db.query(NotificationOutbox).delete()
    db.query(Notification).delete()
    db.query(MatchSnapshot).delete()
    db.query(UserApplication).delete()
    db.query(JobSemanticEmbedding).delete()
    db.query(JobEmbedding).delete()
    db.query(JobFact).delete()
    db.query(Job).delete()
    db.query(RawSnapshot).delete()


@pytest.fixture(autouse=True)
def _reset_logins() -> None:
    reset_rate_limits()


@pytest.fixture
def clean_jobs(db):
    db.rollback()
    _purge_jobs(db)
    db.commit()
    yield
    db.rollback()
    _purge_jobs(db)
    db.commit()


@pytest.fixture
def clean_users(db):
    db.rollback()
    db.query(NotificationOutbox).delete()
    db.query(Notification).delete()
    db.query(MatchSnapshot).delete()
    db.query(UserApplication).delete()
    db.query(AuthSession).delete()
    db.query(UserProfile).delete()
    db.query(User).delete()
    db.commit()
    yield
    db.rollback()
    db.query(NotificationOutbox).delete()
    db.query(Notification).delete()
    db.query(MatchSnapshot).delete()
    db.query(UserApplication).delete()
    db.query(AuthSession).delete()
    db.query(UserProfile).delete()
    db.query(User).delete()
    db.commit()


@pytest.fixture
def japan_dev_html() -> str:
    return (FIXTURES / "japan_dev_job.html").read_text(encoding="utf-8")


@pytest.fixture
def japan_dev_full_remote_html() -> str:
    return (FIXTURES / "japan_dev_full_remote.html").read_text(encoding="utf-8")


@pytest.fixture
def tokyo_dev_html() -> str:
    return (FIXTURES / "tokyo_dev_job.html").read_text(encoding="utf-8")


def source_id(db, slug: str) -> int:
    source = db.query(Source).filter(Source.slug == slug).one()
    return source.id
