import os
import subprocess
import sys

import pytest

from app.db_safety import DatabaseSafetyError, require_isolated_test_database


APP_URL = "postgresql+psycopg://aijob:secret@localhost:5432/aijob"
TEST_URL = "postgresql+psycopg://aijob:secret@localhost:5432/aijob_test"


def test_missing_test_database_url_fails_closed() -> None:
    with pytest.raises(DatabaseSafetyError, match="TEST_DATABASE_URL is required"):
        require_isolated_test_database("", APP_URL)
    with pytest.raises(DatabaseSafetyError, match="TEST_DATABASE_URL is required"):
        require_isolated_test_database(None, APP_URL)


def test_test_url_pointing_at_application_database_fails_closed() -> None:
    with pytest.raises(DatabaseSafetyError, match="must not point at the application database"):
        require_isolated_test_database(APP_URL, APP_URL)
    with pytest.raises(DatabaseSafetyError, match="must not point at the application database"):
        require_isolated_test_database(
            "postgresql+psycopg://other:secret@localhost:5432/aijob",
            APP_URL,
        )
    with pytest.raises(DatabaseSafetyError, match="must not use the application database name"):
        require_isolated_test_database(
            "postgresql+psycopg://aijob:secret@db.example:5432/aijob",
            APP_URL,
        )


def test_dedicated_test_database_is_accepted() -> None:
    assert require_isolated_test_database(TEST_URL, APP_URL) == TEST_URL


def test_pytest_refuses_to_start_without_isolated_database() -> None:
    env = os.environ.copy()
    env["AI_JOB_LOAD_DOTENV"] = "0"
    env.pop("TEST_DATABASE_URL", None)
    env["DATABASE_URL"] = APP_URL
    result = subprocess.run(
        [sys.executable, "-c", "import runpy; runpy.run_path('tests/conftest.py')"],
        cwd=os.getcwd(),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    combined = f"{result.stdout}\n{result.stderr}"
    assert "TEST_DATABASE_URL is required" in combined
